"""Resolve a pinned local tool or reference without loading upstream workflows."""
from pathlib import Path
import argparse
import os
import sys
from inputs import load, hash_file, check_local, require

BASE = Path(__file__).resolve().parent.parent
LIBRARIES = {"design":".codex/skills/easyeda-pcb-design","agent":".agents/skills/easyeda-agent",
             "eprj3":".codex/skills/easyeda-eprj3"}


def resolve(key, rel):
    folder=Path.home()/LIBRARIES[key]
    default=Path(os.environ.get("CODEX_HOME",Path.home()/".codex"))/"lceda-libraries"
    cache=Path(os.environ.get("LCEDA_LIBRARY_HOME",default))/key
    if os.environ.get("LCEDA_LIBRARY_HOME") or cache.is_dir():
        folder=cache
    manifest=load(BASE/"assets"/"library-lock.json")[key]
    require(rel in manifest and rel!="SKILL.md" and not rel.startswith("agents/"), "未登记的文件或非工具入口")
    path=folder/rel
    require(path.resolve().is_relative_to(folder.resolve()),"路径不属于工具库")
    check_local(path)
    require(hash_file(path)==manifest[rel],"上游版本已变化，需先检查差异再重建清单")
    return path


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("key",choices=LIBRARIES)
    ap.add_argument("file",nargs="?")
    args=ap.parse_args()
    try:
        if args.file:
            print(resolve(args.key,args.file))
        else:
            print("\n".join(sorted(f for f in load(BASE/"assets"/"library-lock.json")[args.key]
                                    if f.startswith(("scripts/","references/","docs/")))))
    except (KeyError,OSError,ValueError) as exc:
        print(exc,file=sys.stderr)
        sys.exit(2)
