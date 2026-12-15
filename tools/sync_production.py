#!/usr/bin/env python3
"""Sync Novaris production scenes (650) into this data repository.

Reads the canonical production dataset (scenes_current.json) plus the
560px thumbnails and writes:
  data/production/index.json        totals + per-character/type counters
  data/production/<character>.json  one shard per character (prompts verbatim)
  media/<sha256>.jpg.b64            thumbnails, content-addressed

Thumbnails are stored base64-encoded (single line) because the
repository write tooling used for publishing only transports UTF-8
text. The file name carries the SHA-256 of the original JPEG bytes;
the manifest hash covers the .b64 file bytes. The Android app
decodes .b64 media back to the JPEG when displaying a thumbnail.

Then it bumps manifest.json data_version by one and refreshes the
manifest entries for the production files (existing entries stay
untouched). Run tools/validate_manifest.py afterwards.

Usage:
  python3 tools/sync_production.py <scenes_current.json> <thumbs-dir>

The production prompts are copied byte-identical from the dataset
field "prompt" (JSON string value, no trimming or reformatting).
Only scenes with status "fertig" get a thumbnail (thumb=null otherwise).
"""
import base64
import hashlib
import json
import sys
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHAR_IDS = {
    "Aeon": "aeon", "Liria": "liria", "Althea": "althea", "Elara": "elara",
    "Celeste": "celeste", "Valeria": "valeria", "Nyssa": "nyssa",
    "Melody": "melody", "Artiku": "artiku",
}
MAX_FILE_BYTES = 15_000_000


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_entry(path: str, data: bytes) -> dict:
    digest = sha256_hex(data)
    return {
        "path": path,
        "sha256": digest,
        "size_bytes": len(data),
        "file_version": digest[:12],
    }


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    dataset_path = Path(sys.argv[1])
    thumbs_dir = Path(sys.argv[2])
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    scenes = dataset["scenes"] if isinstance(dataset, dict) else dataset

    by_char = OrderedDict()
    for scene in scenes:
        name = scene["character"]
        by_char.setdefault(name, []).append(scene)

    production_dir = ROOT / "data" / "production"
    media_dir = ROOT / "media"
    production_dir.mkdir(parents=True, exist_ok=True)
    media_dir.mkdir(parents=True, exist_ok=True)

    new_entries = {}
    characters = []
    by_character = OrderedDict()
    by_type = OrderedDict()
    total_done = 0

    for name, char_scenes in by_char.items():
        char_id = CHAR_IDS[name]
        out_scenes = []
        done = 0
        for scene in char_scenes:
            status = scene["status"]
            if status == "fertig":
                done += 1
            thumb = None
            if status == "fertig":
                thumb_file = thumbs_dir / f"{scene['sceneId']}.jpg"
                if not thumb_file.is_file():
                    raise SystemExit(f"Missing thumbnail for fertig scene {scene['sceneId']}")
                thumb_bytes = thumb_file.read_bytes()
                thumb = f"media/{sha256_hex(thumb_bytes)}.jpg.b64"
                encoded = base64.b64encode(thumb_bytes) + b"\n"
                target = ROOT / thumb
                if not target.is_file() or target.read_bytes() != encoded:
                    target.write_bytes(encoded)
                new_entries[thumb] = manifest_entry(thumb, encoded)
            out_scenes.append({
                "id": scene["sceneId"],
                "code": scene["code"],
                "title": scene["title"],
                "type": scene["type"],
                "status": status,
                "description": scene["description"],
                "prompt": scene["prompt"],
                "filename": scene["filename"],
                "drive_link": scene["driveLink"] or None,
                "thumb": thumb,
            })
            type_bucket = by_type.setdefault(scene["type"], {"done": 0, "total": 0})
            type_bucket["total"] += 1
            if status == "fertig":
                type_bucket["done"] += 1
        total_done += done
        characters.append({"id": char_id, "name": name, "done": done, "total": len(char_scenes)})
        by_character[char_id] = {"done": done, "total": len(char_scenes)}
        shard = {"character": char_id, "name": name, "scenes": out_scenes}
        shard_bytes = (json.dumps(shard, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        if len(shard_bytes) > MAX_FILE_BYTES:
            raise SystemExit(f"Shard {char_id} exceeds 15 MB ({len(shard_bytes)} bytes)")
        shard_path = f"data/production/{char_id}.json"
        (ROOT / shard_path).write_bytes(shard_bytes)
        new_entries[shard_path] = manifest_entry(shard_path, shard_bytes)

    index = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totals": {"done": total_done, "total": len(scenes)},
        "by_character": by_character,
        "by_type": by_type,
        "characters": characters,
    }
    index_bytes = (json.dumps(index, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    (production_dir / "index.json").write_bytes(index_bytes)
    new_entries["data/production/index.json"] = manifest_entry("data/production/index.json", index_bytes)

    manifest_path = ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_version = manifest["data_version"]
    files = [entry for entry in manifest["files"]
             if not entry["path"].startswith("data/production/")
             and entry["path"] not in new_entries]
    # Drop media entries that pointed at production thumbs no longer referenced.
    referenced_media = {p for p in new_entries if p.startswith("media/")}
    files = [entry for entry in files
             if not (entry["path"].startswith("media/") and entry["path"].endswith(".jpg.b64")
                     and entry["path"] not in referenced_media)]
    files.extend(new_entries[path] for path in sorted(new_entries))
    files.sort(key=lambda entry: entry["path"])
    manifest["files"] = files
    manifest["data_version"] = old_version + 1
    counts = manifest.get("counts", {})
    counts["production"] = len(scenes)
    counts["media"] = sum(1 for entry in files if entry["path"].startswith("media/"))
    manifest["counts"] = counts
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(manifest_bytes) > 2_000_000:
        raise SystemExit(f"Manifest exceeds 2 MB ({len(manifest_bytes)} bytes)")
    manifest_path.write_bytes(manifest_bytes)

    print(f"Production sync: {total_done}/{len(scenes)} fertig, "
          f"{len(characters)} character shards, {len(referenced_media)} thumbnails")
    print(f"Manifest data_version {old_version} -> {manifest['data_version']}, "
          f"{len(files)} files, manifest {len(manifest_bytes)} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
