"""Read-only acquisition, manifest binding and isolated native capture."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def unique(items):
    d = {}
    for k, v in items:
        require(k not in d, f"重复 JSON 字段 {k}")
        d[k] = v
    return d


def reject_number(s):
    raise Invalid(f"非有限数值 {s}")


def loads(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=reject_number)


def load(p):
    return loads(Path(p).read_text(encoding="utf-8-sig"))


def write(p, obj):
    with Path(p).open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)


def hash_file(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_local(p):
    st = p.lstat()
    require(not p.is_symlink() and not getattr(st, "st_file_attributes", 0) &
            stat.FILE_ATTRIBUTE_REPARSE_POINT, f"快照不跟随链接 {p}")
    require(p.is_file() or p.is_dir(), f"输入不是常规文件 {p}")


def project_path(path):
    p = Path(path).expanduser().absolute()
    check_local(p)
    if p.is_dir():
        options = list(p.glob("*.eprj3"))
        require(len(options) == 1, "请指定单个 .eprj3 索引或 .eprj2/.eprj/.epro2 文件")
        p = options[0]
        check_local(p)
    require(p.is_file() and p.suffix.lower() in {".eprj3", ".eprj2", ".eprj", ".epro2"},
            "不支持的工程格式")
    return p.resolve(strict=True)


def inventory(p):
    home = p.parent
    if p.suffix.lower() == ".eprj3":
        check_local(home)
        require(len(list(home.glob("*.eprj3"))) == 1, "一个工程目录应只有一个索引")
        paths = []
        def visit(folder):
            for f in sorted(folder.iterdir()):
                check_local(f)
                if f.is_dir():
                    if f.name != ".git":
                        visit(f)
                else:
                    paths.append(f)
        visit(home)
        require(any(f.suffix.lower() in (".esch2", ".epcb2") for f in paths),
                "未发现原理图页或 PCB 文档")
    else:
        paths = [p]
        for suffix in ("-wal", "-journal"):
            log = Path(str(p) + suffix)
            require(not log.exists() or not log.stat().st_size, "数据库存在待合并日志，先取得一致快照")
    result = {}
    for f in paths:
        check_local(f)
        st = f.stat()
        result[f.relative_to(home).as_posix()] = (hash_file(f), st.st_size, st.st_mtime_ns)
    return result


def prepare_output(out, source):
    out = Path(out).resolve()
    home = (source if source.is_dir() else source.parent).resolve()
    require(out != home and not out.is_relative_to(home), "输出目录需位于原工程目录之外")
    require(not out.exists(), "输出目录已经存在，请指定新的路径")
    out.mkdir(parents=True, exist_ok=False)
    return out


def snapshot(p, out, original, persist, subset=None):
    src = out / "source"
    src.mkdir()
    for rel, (checksum, _, _) in original.items():
        f, dest = p.parent / rel, src / rel
        check_local(f)
        dest.parent.mkdir(exist_ok=True, parents=True)
        if subset and rel == p.name:
            write(dest,subset[1])
            continue
        with f.open("rb") as a, dest.open("xb") as b:
            shutil.copyfileobj(a, b)
        require(hash_file(dest) == checksum, "快照校验失败 " + rel)
    files = {k: v[0] for k, v in original.items()}
    if subset:
        files[p.name] = hash_file(src/p.name)
    key = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    plan = dict(file=p.name, digest=key, files=files, persist=persist)
    if p.suffix.lower() == ".eprj3":
        profile = load(src / p.name).get("profile") or {}
        names = {"boards": "b", "schematics": "sch", "sheets": "pages", "pcbs": "pcbs"}
        plan["ids"] = {kind: sorted(profile[name]) for name, kind in names.items()
                       if isinstance(profile.get(name), dict)}
    if subset:
        from scope import selected, verify_scope
        plan["scope"] = subset[2]
        uid = subset[2]["pcb"]
        verify_scope(plan,uid)
        require(selected(p,uid)[0]==original,"目标板快照发生变化")
    else:
        require(inventory(p) == original, "采集期间原件发生变化")
    write(out / "snapshot.json", plan)
    return plan


def capture(out):
    node = shutil.which("node")
    cli = os.environ.get("LCEDA_PRO_CLI") or shutil.which("lceda-pro")
    require(node and cli, "未找到 Node.js 或 lceda-pro")
    subprocess.run([node, str(Path(__file__).with_name("capture.cjs").resolve())],
                   env=dict(os.environ, LCEDA_PRO_CLI=cli), cwd=out, check=True)
