"""Build a deterministic Home Assistant install ZIP from the tracked release tree."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = "custom_components/tplink_deco_sms/"
BLUEPRINTS = "blueprints/automation/tplink_deco_sms/"


def build():
    """Only distribute integration files, both licenses and the matching templates."""
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "--", COMPONENT, BLUEPRINTS],
        cwd=ROOT,
        text=True,
    ).split("\0")
    files = sorted(name for name in names if name)
    manifest = json.loads((ROOT / COMPONENT / "manifest.json").read_bytes())
    version = manifest["version"]
    if (
        manifest["domain"] != "tplink_deco_sms"
        or manifest["name"] != json.loads((ROOT / "hacs.json").read_bytes())["name"]
    ):
        raise ValueError("Manifest identity mismatch")
    for item in (
        "manifest.json",
        "__init__.py",
        "panel.js",
        "brand/icon.png",
        "brand/icon@2x.png",
        "LICENSE",
        "LICENSE.pydeco",
        "translations/en.json",
        "translations/ro.json",
    ):
        if COMPONENT + item not in files:
            raise ValueError(f"Missing tracked file {item}")
    if sum(name.startswith(BLUEPRINTS) for name in files) != 3:
        raise ValueError("Expected three optional blueprints")
    if (ROOT / "LICENSE").read_bytes() != (ROOT / COMPONENT / "LICENSE").read_bytes():
        raise ValueError("MIT license mismatch")
    dest = ROOT / "dist"
    dest.mkdir(exist_ok=True)
    artifact = dest / f"tplink_deco_sms-v{version}-install.zip"
    with ZipFile(artifact, "w") as archive:
        for name in files:
            path = ROOT / name
            if (
                path.is_symlink()
                or not path.is_file()
                or "__pycache__" in path.parts
                or not (
                    path.suffix in {".py", ".js", ".json", ".yaml", ".md", ".png"}
                    or path.name in {"LICENSE", "LICENSE.pydeco"}
                )
            ):
                raise ValueError(f"Unexpected release file {name}")
            info = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())
    with ZipFile(artifact) as archive:
        if archive.namelist() != files or archive.testzip() is not None:
            raise ValueError("Invalid archive")
        for name in files:
            if archive.read(name) != (ROOT / name).read_bytes():
                raise ValueError(name)
    digest = sha256(artifact.read_bytes()).hexdigest()
    (dest / "SHA256SUMS").write_text(f"{digest}  {artifact.name}\n")
    print(f"{artifact.name} • {len(files)} files • SHA-256 {digest}")


if __name__ == "__main__":
    build()
