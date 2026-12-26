"""Provision the existing Run API Gateway extension's exported service, never its runtime data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

PIN = "7034eded2ea015ea0278a5605d143d5cc1473a4d9cacbfa74ebaf303f8dd7da2"
FILES = ("bridge.mjs","config.json","AGENT-SKILL.md","AGENT-SETUP.md","README.txt")
NAME = "easyeda-gateway"


def validate(data, pin):
    if hashlib.sha256(data["bridge.mjs"]).hexdigest() != pin:
        raise ValueError("Unexpected bridge build. Inspect the export before pinning its bridge.mjs hash.")
    cfg = json.loads(data["config.json"])
    if cfg.get("host")!="127.0.0.1" or cfg.get("allowRemote") is not False:
        raise ValueError("Only loopback with allowRemote=false is supported")
    if cfg.keys() - {"host","port","portRange","portStrict","allowRemote","autoPair","agentNames","timeouts"}:
        raise ValueError("Do not import runtime secrets or unrecognized settings")
    return cfg


def provision(archive, dest, pin):
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        if any(names.count(k)!=1 or z.getinfo(k).file_size>2_000_000 for k in FILES):
            raise ValueError("Use the ZIP from Run API Gateway > 连接 > 导出服务包")
        data={k:z.read(k) for k in FILES}
    validate(data,pin)
    data["AGENT-SKILL.md"]=data["AGENT-SKILL.md"].replace("<服务目录>".encode(),dest.as_posix().encode())
    if dest.exists():
        if dest.is_symlink() or any(not (dest/k).is_file() or (dest/k).read_bytes()!=v for k,v in data.items()):
            raise ValueError("Service directory already exists with different contents; no overwrite")
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        folder=Path(work)/"service"
        folder.mkdir()
        for name,payload in data.items():
            (folder/name).write_bytes(payload)
        folder.rename(dest)


def register(dest):
    cmd=shutil.which("codex")
    node=shutil.which("node")
    if not cmd or not node:raise ValueError("Codex and Node.js must be on PATH")
    cfg=Path(os.getenv("CODEX_HOME",str(Path.home()/".codex")))/"config.toml"
    def settings():
        return tomllib.loads(cfg.read_text(encoding="utf-8-sig")) if cfg.exists() else {}
    before=settings()
    args=[str(dest/"bridge.mjs"),"--mcp-stdio"]
    original=before.get("mcp_servers",{}).get(NAME)
    if original is None:
        subprocess.run([cmd,"mcp","add",NAME,"--",node,*args],check=True)
    after=settings()
    server=after.get("mcp_servers",{}).get(NAME,{})
    if server.get("command")!=node or server.get("args")!=args or not server.get("enabled",True):
        raise ValueError("Different or disabled easyeda-gateway entry detected, not replacing it")
    for config in (before,after):
        config.setdefault("mcp_servers",{}).pop(NAME,None)
    if before!=after:raise ValueError("Other Codex settings changed during registration; inspect locally")
    print("Registered easyeda-gateway over stdio. Existing MCP settings verified.")


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive",type=Path)
    ap.add_argument("--register",action="store_true",help="add just the easyeda-gateway server to Codex")
    ap.add_argument("--bridge-sha256",default=PIN,help="explicitly reviewed alternate bridge.mjs digest")
    args=ap.parse_args()
    dest=Path.home()/".easyeda-gateway"
    if any(os.getenv(k) for k in ("EASYEDA_GATEWAY_URL","EASYEDA_GATEWAY_HOST","EASYEDA_GATEWAY_TOKEN","EASYEDA_GATEWAY_HOME","EASYEDA_GATEWAY_PORT")):
        raise ValueError("Clear custom endpoint overrides before provisioning this local backend")
    provision(args.archive,dest,args.bridge_sha256.lower())
    print("Verified plugin service files at",dest)
    if args.register:register(dest)


if __name__=="__main__":
    try:main()
    except (ValueError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(error,file=sys.stderr)
        sys.exit(2)
