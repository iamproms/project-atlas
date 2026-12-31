#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
mkdir -p dist
/usr/bin/python3 - <<'PY'
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import tarfile
files = [Path("plasmoid/metadata.json"), Path("plasmoid/contents/ui/main.qml")]
with ZipFile("dist/org.atlas.capture.plasmoid", "w", ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, path.relative_to("plasmoid"))
with tarfile.open("dist/atlas-kde.tar.gz", "w:gz") as package:
    for path in files + sorted(Path("helper").glob("*.py")) + [
        Path("atlas-capture.service"), Path("install.sh"), Path("README.md"),
        Path("dist/org.atlas.capture.plasmoid")
    ]:
        package.add(path, Path("atlas-kde") / path)
PY
