"""Build a DSH tarball from Git-tracked files and verify its contents before release."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build(output):
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")
    tracked = set(filter(None, paths))
    if "package.json" not in tracked:
        raise ValueError("Stage the DSH plugin files first")
    if subprocess.run(["git", "diff", "--quiet", "--"], cwd=ROOT).returncode:
        raise ValueError("Unstaged source changes. Review and stage before packaging.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("npm is required")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        work = Path(tmp).resolve()
        stage = work / "source"
        stage.mkdir()
        subprocess.run(["git", "checkout-index", "--all", "--prefix=" + stage.as_posix() + "/"],
                       cwd=ROOT, check=True)
        manifest = json.loads((stage / "package.json").read_text(encoding="utf-8"))
        if manifest["name"] != "dsh-lceda":
            raise ValueError("Unexpected package")
        result = subprocess.check_output([npm, "pack", "--json", "--ignore-scripts",
                                          "--pack-destination", str(work)], cwd=stage, encoding="utf-8")
        name = json.loads(result)[0]["filename"]
        if name != Path(name).name or not name.endswith(".tgz"):
            raise ValueError("Invalid npm output path")
        bundle = work / name
        seen = set()
        with tarfile.open(bundle, "r:gz") as archive:
            for item in archive:
                rel = item.name.removeprefix("package/")
                if not item.isfile() or not item.name.startswith("package/") or rel in seen or rel not in tracked:
                    raise ValueError("Unexpected package entry: " + item.name)
                path = PurePosixPath(rel)
                if path.name.lower() in {"tokens.json", "endpoint.json", "config.toml", "bridge.mjs"} or \
                   path.suffix.lower().startswith((".eprj", ".epcb", ".esch")) or \
                   path.name.startswith(".env") or "node_modules" in path.parts:
                    raise ValueError("Private file in package: " + rel)
                if archive.extractfile(item).read() != (stage / rel).read_bytes():
                    raise ValueError("Packaged content differs from the index: " + rel)
                seen.add(rel)
        required = {p for p in tracked if p.startswith(("lceda-workflow/", "lceda-layout/", "lceda-schematic/"))}
        required.update({"cordis.patch.yml", "icon.svg", "locale/en.json", "locale/zh.json", "docs/dsh.md",
                         "scripts/setup_gateway.py", "scripts/dsh_env.ps1", "scripts/prepare_libraries.py",
                         "runtime/mcp-1.30.0/package.json", "runtime/mcp-1.30.0/package-lock.json",
                         "package.json", "requirements.txt", "THIRD_PARTY.md"})
        if required - seen:
            raise ValueError(f"Missing package files: {sorted(required - seen)}")
        target = output / name
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        bundle.replace(target)
        print(f"Verified {len(seen)} files, SHA-256 {digest}")
        print(target)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "runs" / "dsh")
    build(ap.parse_args().out.resolve())
