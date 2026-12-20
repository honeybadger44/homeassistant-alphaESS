"""Build an allowlisted runtime ZIP, excluding local files and secrets."""

import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "alphaess_system"
RUNTIME_FILES = (
    "__init__.py",
    "actions.py",
    "api.py",
    "button.py",
    "config_flow.py",
    "dispatch.py",
    "grid.py",
    "coordinator.py",
    "diagnostics.py",
    "entity.py",
    "model.py",
    "number.py",
    "portal.py",
    "portal_monitor.py",
    "rolling.py",
    "PORTAL_LICENSE",
    "sensor.py",
    "manifest.json",
    "strings.json",
    "services.yaml",
    "translations/en.json",
    "brand/icon.png",
    "brand/icon@2x.png",
)


def build():
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    files = [COMPONENT / name for name in RUNTIME_FILES if (COMPONENT / name).is_file()]
    files += [ROOT / "LICENSE"]
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    target = output / f"alphaess-system-{manifest['version']}-manual-install.zip"
    with ZipFile(target, "w", ZIP_DEFLATED) as archive:
        for path in sorted(files):
            name = (
                "custom_components/alphaess_system/LICENSE"
                if path == ROOT / "LICENSE"
                else path.relative_to(ROOT).as_posix()
            )
            archive.write(path, name)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (output / "SHA256SUMS.json").write_text(json.dumps({target.name: digest}, indent=2) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    print(build())
