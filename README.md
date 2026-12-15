# Novaris-Grundstruktur-Data
## Produktionsdaten aktualisieren

Die 650 Produktionsszenen (Status, Prompts, Drive-Links, Vorschaubilder) liegen unter `data/production/` (ein Shard pro Figur plus `index.json`); die Vorschaubilder liegen content-adressiert als `media/<sha256>.jpg.b64` (Base64-Text, weil die Veröffentlichungs-Werkzeuge nur UTF-8 transportieren; die App dekodiert sie beim Anzeigen). Die Android-App liest diese Daten direkt aus dem aktiven Datenstand (Tab „Produktion“).

Bei einem neuen Produktionsstand (z. B. neu gebuchte Szenen oder korrigierte Prompts):

1. Kanonischen Datensatz (`scenes_current.json`) und die 560-px-Vorschaubilder (`<sceneId>.jpg` je fertiger Szene) bereitstellen.
2. Sync ausführen: `python3 tools/sync_production.py <scenes_current.json> <thumbs-ordner>` — das Skript schreibt die Shards und Thumbs neu, erhöht `data_version` im Manifest um 1 und aktualisiert die Manifest-Einträge der Produktionsdateien.
3. Prüfen: `python3 tools/validate_manifest.py` muss fehlerfrei durchlaufen.
4. Änderungen auf `main` pushen. Die App lädt den neuen Stand über „Daten prüfen“.

Wichtig: Prompts werden unverändert aus dem Datensatz übernommen. Jede Manifest-Änderung braucht eine höhere `data_version`, sonst lehnt die App das Update ab.
