"""Immutable, canonical private artifacts and explicit file capabilities."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from . import AUTHORITY, VERSION


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(canonical(value))


def file_sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def readl(path):
    # JSONL separates records with LF. Unicode U+0085/U+2028/U+2029 may legally
    # occur inside a JSON string and must not be treated as record boundaries.
    return [json.loads(line) for line in Path(path).read_text().split("\n") if line.strip()]


def unique(rows, key):
    out = {}
    for row in rows:
        identity = row[key]
        if identity in out:
            raise ValueError("duplicate " + key)
        out[identity] = row
    return out


def new_dir(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False, mode=0o700)
    return path


def put(path, value, *, lines=False):
    """No overwrite, even for accidentally repeated runs; manifest is written last."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = b"".join(canonical(row) + b"\n" for row in value) if lines else canonical(value) + b"\n"
    fd, tmp = tempfile.mkstemp(prefix=".nac-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Hard-link is an atomic, no-clobber publication; unlink removes only temp.
        os.link(tmp, path)
    finally:
        os.unlink(tmp)


def seal(root, *, metadata=None, audiences=None):
    root = Path(root)
    files = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError("symlink in bundle")
        if p.is_file():
            rel = str(p.relative_to(root))
            files[rel] = dict(sha256=file_sha(p), bytes=p.stat().st_size,
                              rows=len(readl(p)) if p.suffix == ".jsonl" else None,
                              audience=(audiences or {}).get(rel, "A_only"))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    repo = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    code_paths = [repo/"project/src/metacom_pm/need_aware/adaptive_v1_data",
                  repo/"project/scripts/need_aware/adaptive_v1/a", repo/"project/configs/adaptive_v1"]
    code_files = {str(p.relative_to(repo)):file_sha(p) for directory in code_paths
                  for p in sorted(directory.rglob("*")) if p.is_file() and p.suffix in {".py", ".json"}}
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--",
                  *[str(p.relative_to(repo)) for p in code_paths]], text=True))
    obj = dict(schema_version="nac-manifest-v1", producer=VERSION,
               authority_commit=AUTHORITY, code_commit=commit, files=files,
               producer_code_files=code_files, producer_code_dirty=dirty,
               run_mode="cpu_preparation", no_run=True,
               actual_model_status="NOT_RUN", metadata=metadata or {})
    put(root / "manifest.json", obj)
    return obj


def verify(root):
    root = Path(root).resolve()
    obj = json.loads((root / "manifest.json").read_text())
    if obj["schema_version"] != "nac-manifest-v1":
        raise ValueError("unsupported manifest")
    for rel, identity in obj["files"].items():
        path = (root / rel).resolve()
        if not path.is_relative_to(root) or (root / rel).is_symlink():
            raise ValueError("unsafe bundle path")
        if path.stat().st_size != identity["bytes"] or file_sha(path) != identity["sha256"]:
            raise ValueError("artifact hash mismatch: " + rel)
        if identity["rows"] is not None and len(readl(path)) != identity["rows"]:
            raise ValueError("artifact row mismatch")
    return obj
