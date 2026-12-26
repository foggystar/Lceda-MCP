"""Install the three skills as a set and record their SDK/venv root outside skill discovery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

BASE = Path(__file__).resolve().parents[1]
SKILLS = ("lceda-workflow", "lceda-schematic", "lceda-layout")


def inventory(base):
    result = {}
    for name in SKILLS:
        folder = base / name
        if folder.is_symlink():
            raise ValueError(f"Unexpected link {folder}")
        for p in sorted(folder.rglob("*")):
            if p.is_symlink() or not p.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f"Unexpected link {p}")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                result[p.relative_to(base).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def install(home, previous=None):
    skills, state = home / "skills", home / "lceda-mcp.json"
    new = inventory(BASE)
    if any(name + "/SKILL.md" not in new for name in SKILLS):
        raise ValueError("Incomplete source tree")
    old = inventory(skills)
    known = previous or state
    if old and old != new:
        if not known.is_file() or json.loads(known.read_text(encoding="utf-8-sig")).get("skills") != old:
            raise ValueError("Unmanaged or locally edited skills. No existing files changed.")
    if old.keys() - new.keys():
        raise ValueError("Installed files absent from this version. Review before removing them.")
    if skills.resolve() == BASE:
        raise ValueError("Install into a separate Codex home")
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        work = Path(tmp)
        for rel, digest in new.items():
            if digest != old.get(rel):
                (work / rel).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(BASE / rel, work / rel)
        if inventory(skills) != old:
            raise ValueError("Installed skills changed during staging")
        for rel, digest in new.items():
            if digest != old.get(rel):
                (skills / rel).parent.mkdir(exist_ok=True, parents=True)
                (work / rel).replace(skills / rel)
        if inventory(skills) != new:
            raise ValueError("Installation check failed")
        metadata = {"root": str(BASE), "skills": new}
        (work / "install.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        (work / "install.json").replace(state)
    print(f"Verified {len(new)} files across three skills. Keep the repository for its SDK and Python environment.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, help="trusted release manifest when upgrading a pre-installer copy")
    args = parser.parse_args()
    install(Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")), args.previous)
