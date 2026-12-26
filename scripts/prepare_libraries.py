"""Fetch optional tool libraries into a private cache outside skill discovery. Never run upstream installers."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

BASE = Path(__file__).resolve().parents[1]
LOCK = BASE / "lceda-workflow/assets/library-lock.json"
SOURCES = {
    "design": ("zsy-smu/easyeda-pcb-design", "3f276f5ccb05e93bd5a7b43992eee3b1186ddd48", ""),
    "eprj3": ("easyeda/easyeda-eprj3-skill", "93c2598e19ca433f833a32ad727aaaf3543c37ac", ""),
    "agent": ("zhoushoujianwork/easyeda-agent", "c9198c037fbbedd26a469f13d4d395d828037ae6",
              ".agents/skills/easyeda-agent/"),
}


def fetch(cache, key, repo=None):
    name, commit, prefix = SOURCES[key]
    manifest = json.loads(LOCK.read_text(encoding="utf-8"))[key]
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / key
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        root = Path(tmp).resolve()
        if not dest.exists():
            if repo is None:
                repo = root / "git"
                subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
                subprocess.run(["git", "-C", str(repo), "fetch", "--quiet", "--depth=1",
                                f"https://github.com/{name}.git", commit], check=True)
            cmd = ["git", "-C", str(repo), "-c", "core.autocrlf=false", "archive", "--format=zip", commit]
            raw = subprocess.check_output(cmd + ([prefix] if prefix else []))
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for rel, expected in manifest.items():
                    p = root / key / rel
                    if not p.resolve().is_relative_to(root / key):
                        raise ValueError("Invalid lock entry")
                    data = b"1.26.0\n" if (key, rel) == ("agent", ".version") else archive.read(prefix + rel)
                    lf = data.replace(b"\r\n", b"\n")
                    for candidate in (data, lf, lf.replace(b"\n", b"\r\n")):
                        if hashlib.sha256(candidate).hexdigest() == expected:
                            p.parent.mkdir(parents=True, exist_ok=True)
                            p.write_bytes(candidate)
                            break
                    else:
                        raise ValueError(f"Unrecognized upstream file {key}/{rel}")
            (root / key).rename(dest)
        for rel, digest in manifest.items():
            p = dest / rel
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
                raise ValueError(f"Existing cache differs at {key}/{rel}")
    print(f"{key} verified {len(manifest)} files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="+", choices=SOURCES)
    args = parser.parse_args()
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    cache = Path(os.environ.get("LCEDA_LIBRARY_HOME", home / "lceda-libraries")).resolve()
    for key in args.keys:
        fetch(cache, key)
