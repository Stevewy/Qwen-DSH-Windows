"""Resumable downloads, archive validation and installation of a pinned CUDA build."""

import hashlib
import http.client
import os
import re
import secrets
import shutil
import time
import urllib.request as urlreq
import zipfile
from contextlib import contextmanager
from pathlib import Path

from .config import FILES, PACKS, REPO, REV, TAG, check, read

GiB = 1024**3
CHUNK = 4 * 1024**2


def safe_target(path):
    for p in (path, *path.parents):
        if os.path.lexists(p):
            st = p.lstat()
            check(
                not p.is_symlink() and not getattr(st, "st_file_attributes", 0) & 0x400,
                f"Please choose a path without symlinks or junctions: {p}",
            )
            check(p.is_dir() or st.st_nlink == 1, f"Refusing a hard-linked file: {p}")


@contextmanager
def exclusive(folder):
    import msvcrt

    path = folder / "operation.lock"
    safe_target(path)
    folder.mkdir(exist_ok=True, parents=True)
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise RuntimeError(
                "A download or server is already running in this data folder."
            ) from None
        yield


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as file:
        while block := file.read(CHUNK):
            h.update(block)
    return h.hexdigest()


class HTTPSOnly(urlreq.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, url):
        check(url.lower().startswith("https://"), "HTTPS redirect required.")
        return super().redirect_request(req, fp, code, msg, headers, url)


def receive(url, part, size, offset, magic):
    check(url.startswith("https://"), "HTTPS required.")
    headers = {"Accept-Encoding": "identity", "User-Agent": "Qwen-DSH-Windows/1"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    req = urlreq.Request(url, headers=headers)
    with urlreq.build_opener(HTTPSOnly()).open(req, timeout=120) as response:
        if response.status == 206:
            expected = f"bytes {offset}-{size - 1}/{size}"
            check(response.headers.get("Content-Range") == expected, "Unexpected resume range.")
        else:
            check(response.status == 200, f"HTTP {response.status}")
            offset = 0
        check(
            response.headers.get("Content-Length") in (None, str(size - offset)), "Unexpected size."
        )
        block = response.read(CHUNK)
        if not block:
            raise ConnectionError("Empty response.")
        check(
            offset or block.startswith(magic), "Unexpected file header. Keeping the partial file."
        )
        start = time.monotonic()
        last = count = offset
        with part.open("ab" if offset else "wb") as f:
            while block:
                count += len(block)
                check(count <= size, "Download exceeds expected size.")
                f.write(block)
                if count - last >= 32 * 1024**2 or count == size:
                    speed = (count - offset) / max(0.001, time.monotonic() - start) / 1024**2
                    print(
                        f"\r{count / size:6.2%}  {count / GiB:.2f} GiB  {speed:.2f} MiB/s   ",
                        end="",
                        flush=True,
                    )
                    last = count
                block = response.read(CHUNK)
        if count != size:
            raise ConnectionError("Download interrupted.")
        print()


def transfer(url, dest, size, digest):
    part = dest.with_name(dest.name + ".part")
    safe_target(dest)
    safe_target(part)
    print(dest.name, flush=True)
    if dest.exists():
        check(
            dest.stat().st_size == size and sha(dest) == digest,
            f"Existing file differs. Preserved {dest}",
        )
        print("SHA-256 OK (local)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(6):
        offset = part.stat().st_size if part.exists() else 0
        check(offset <= size, f"Oversized partial file: {part}")
        if offset == size:
            break
        check(shutil.disk_usage(dest.parent).free >= size - offset, "Insufficient disk space.")
        try:
            receive(url, part, size, offset, b"GGUF" if dest.suffix == ".gguf" else b"PK")
            break
        except (OSError, EOFError, http.client.HTTPException) as exc:
            code = getattr(exc, "code", None)
            if attempt == 5 or code in (401, 403, 404) or getattr(exc, "errno", 0) == 28:
                raise
            print(f"\nRetry {attempt + 1}/5 after {code or type(exc).__name__}")
            time.sleep(min(2 ** (attempt + 1), 30))
    if part.stat().st_size != size or sha(part) != digest:
        bad = part.with_name(part.name + f".bad-{time.time_ns()}")
        part.rename(bad)
        raise RuntimeError(f"SHA-256 mismatch. Quarantined {bad}")
    part.rename(dest)
    print("SHA-256 OK")


def model_files(cfg, *, allow_download=False, full=False):
    stamp = cfg.data_dir / "verified.json"
    safe_target(stamp)
    prev = read(stamp) if stamp.is_file() and not full else {}
    records = {}
    for name, size, digest in FILES:
        dest = cfg.model_dir / name
        safe_target(dest)
        if not dest.exists():
            check(allow_download, f"Missing {dest}. Run Download.cmd or set model_dir.")
            transfer(f"https://huggingface.co/{REPO}/resolve/{REV}/{name}", dest, size, digest)
        else:
            st = dest.stat()
            check(st.st_size == size, f"Incorrect size. Preserved {dest}")
            record = [str(dest), digest, st.st_mtime_ns, st.st_ctime_ns]
            if prev.get(name) != record:
                print("Checking SHA-256", name, flush=True)
                check(sha(dest) == digest, f"Incorrect SHA-256. Preserved {dest}")
        st = dest.stat()
        records[name] = [str(dest), digest, st.st_mtime_ns, st.st_ctime_ns]
    if records != prev:
        save_json(stamp, records)
    print("Both GGUF shards verified.")


def save_json(path, data):
    import json

    safe_target(path)
    tmp = path.with_name(path.name + "." + secrets.token_hex(8) + ".tmp")
    with tmp.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def install(cfg):
    folder = cfg.binary.parent
    manifest = folder / "manifest.json"
    safe_target(manifest)
    folder.mkdir(parents=True, exist_ok=True)
    archives = {name: sha256 for name, _, sha256 in PACKS}
    if manifest.exists():
        meta = read(manifest)
        check(archives == meta["archives"], "Archive set changed. Choose a fresh data directory.")
        hashes = meta["files"]
        for name, digest in hashes.items():
            check(
                Path(name).name == name and re.fullmatch(r"[a-z0-9_+.\-]+", name), "Bad file name."
            )
            safe_target(folder / name)
            check(sha(folder / name) == digest, f"Modified binary: {name}")
    else:
        check(shutil.disk_usage(folder).free >= 3 * GiB, "Reserve 3 GiB for runtime installation.")
        hashes = {}
        for name, size, digest in PACKS:
            archive = cfg.archive_dir / name
            transfer(
                f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/{name}",
                archive,
                size,
                digest,
            )
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    base = Path(info.filename).name.lower()
                    if info.is_dir() or not (base == cfg.binary.name or base.endswith(".dll")):
                        continue
                    check(re.fullmatch(r"[a-z0-9_+.\-]+", base), "Unexpected binary name.")
                    out = folder / base
                    safe_target(out)
                    tmp = folder / (base + "." + secrets.token_hex(8) + ".new")
                    with z.open(info) as src, tmp.open("xb") as dst:
                        shutil.copyfileobj(src, dst, CHUNK)
                    value = sha(tmp)
                    if out.exists():
                        tmp.unlink()
                        check(sha(out) == value, f"Existing binary differs: {base}")
                    else:
                        tmp.rename(out)
                    hashes[base] = value
    check(
        cfg.binary.name in hashes and any("cuda" in f for f in hashes), "Incomplete CUDA runtime."
    )
    check(
        all(p.name.lower() in hashes for p in folder.glob("*.dll")), "Unregistered DLL in runtime."
    )
    if not manifest.exists():
        save_json(manifest, {"archives": archives, "files": hashes})
