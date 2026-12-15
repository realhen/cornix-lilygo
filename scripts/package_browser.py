"""Package the exact reviewed Pages artifacts without rebuilding or accessing any board."""
from pathlib import Path
import base64
import hashlib
import json
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "docs/update"
version = (ROOT / "installer/VERSION").read_text().strip()
if not re.fullmatch(r'\d+\.\d+\.\d+', version):
    raise ValueError("Invalid release version")
files = {name: (source / name).read_bytes() for name in
         ["index.html", "installer.js", "manifest.json", "versions.json", "LICENSES.txt"]}
manifest = json.loads(files["manifest.json"])
versions = json.loads(files["versions.json"])
expected = base64.b64encode(hashlib.sha256(files["installer.js"]).digest())
if files["index.html"].count(b"sha256-" + expected) != 2:
    raise ValueError("Installer integrity mismatch")
if manifest["halfVersion"] != (ROOT / "installer/HALF_VERSION").read_text().strip():
    raise ValueError("Build the half release before packaging")
if manifest["version"] != version or versions[version] != manifest["app"]["sha256"]:
    raise ValueError("Build the release before packaging")
out = ROOT/"dist/browser"
out.mkdir(parents=True, exist_ok=True)
target = out/f"lilygo-updater-v{version}.zip"
with zipfile.ZipFile(target, "w") as archive:
    for name, data in files.items():
        archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
target.with_suffix(".sha256").write_text(hashlib.sha256(target.read_bytes()).hexdigest()+"  "+target.name+"\n")
print(target)
