"""Run a single local llama.cpp server. Never stop a service we did not start."""

import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib import request

from .assets import safe_target, save_json
from .config import FILES, HOST, NAME, check, read


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


LOCAL = request.build_opener(request.ProxyHandler({}), NoRedirect())


def local_request(cfg, route, payload=None, timeout=10, *, auth=True):
    check(route.startswith("/") and not route.startswith("//"), "Invalid local route.")
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + cfg.key.read_text(encoding="ascii").strip()
    data = json.dumps(payload).encode() if payload is not None else None
    req = request.Request(cfg.url + route, data=data, headers=headers)
    with LOCAL.open(req, timeout=timeout) as response:
        return json.load(response)


def ensure_key(cfg):
    safe_target(cfg.key)
    if not cfg.key.exists():
        with cfg.key.open("x", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    check(
        re.fullmatch(r"[A-Za-z0-9_-]{43}", cfg.key.read_text(encoding="ascii").strip()),
        "Invalid local API key file. The file was not changed.",
    )


def available(port):
    with socket.socket() as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            raise RuntimeError(
                f"Port {port} is occupied. Check settings.json or stop the old instance."
            ) from None


def owns_port(pid, port):
    """Only accept the expected IPv4 loopback listener."""
    netstat = Path(os.environ["SystemRoot"]) / "System32/netstat.exe"
    rows = subprocess.check_output(
        [netstat, "-ano", "-p", "tcp"], timeout=12, creationflags=subprocess.CREATE_NO_WINDOW
    ).splitlines()
    listeners = []
    for line in rows:
        row = line.split()
        if (
            len(row) == 5
            and row[0] == b"TCP"
            and row[-1] == str(pid).encode()
            and row[2] == b"0.0.0.0:0"
        ):
            listeners.append(row[1])
    return listeners == [f"{HOST}:{port}".encode()]


def running(cfg):
    check(cfg.state.is_file(), "No managed server. Run Start.cmd or Chat.cmd first.")
    info = read(cfg.state)
    check(
        info["port"] == cfg.model_port and owns_port(info["pid"], cfg.model_port),
        "Cannot confirm the server process. Check the original window.",
    )
    return info


def environment():
    return {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            ("LLAMA_", "GGML_", "HF_", "HUGGING_FACE_", "OPENAI_", "ANTHROPIC_", "DSH_")
        )
    }


def cuda(cfg):
    result = subprocess.run(
        [cfg.binary, "--list-devices"],
        cwd=cfg.binary.parent,
        env=environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    device = f"CUDA{cfg.gpu}"
    found = re.search(rf"\b{device}\s*:[^\r\n]*", result.stdout)
    check(
        result.returncode == 0 and found,
        f"Cannot find {device}. Check the NVIDIA driver and gpu setting.",
    )
    print(found[0], flush=True)


def arguments(cfg):
    return [
        str(cfg.binary),
        "-m",
        str(cfg.model_dir / FILES[0][0]),
        "--alias",
        NAME,
        "--host",
        HOST,
        "--port",
        str(cfg.model_port),
        "--device",
        f"CUDA{cfg.gpu}",
        "--load-mode",
        "mmap",
        "--lazy-mode",
        "auto",
        "--no-agent",
        "--no-mmproj",
        "--no-ui-mcp-proxy",
        "--api-key-file",
        str(cfg.key),
        "--cors-origins",
        "localhost",
        "--offline",
        "--jinja",
        "--chat-template-kwargs",
        '{"enable_thinking":false}',
        "--temp",
        "0.7",
        "--top-p",
        "0.8",
        "--top-k",
        "20",
        "--min-p",
        "0",
        "--presence-penalty",
        "1.5",
        "-np",
        "1",
        "--cache-ram",
        "0",
        "-t",
        str(min(os.cpu_count() or 4, 8)),
        "-c",
        str(cfg.context),
        "-b",
        "512",
        "-ub",
        "128",
        "-fa",
        "on" if cfg.kv_cache == "q8_0" else "auto",
        "--fit",
        "on",
        "--fit-target",
        "1536",
        "-ctk",
        cfg.kv_cache,
        "-ctv",
        cfg.kv_cache,
    ]


def ready(cfg, proc):
    before = time.monotonic()
    while proc.poll() is None:
        check(time.monotonic() - before < 600, "Model load timed out.")
        try:
            if local_request(cfg, "/health", timeout=4, auth=False).get("status") == "ok":
                break
        except (OSError, http.client.HTTPException, ValueError):
            pass
        time.sleep(1)
    check(
        proc.poll() is None and owns_port(proc.pid, cfg.model_port),
        "Cannot confirm llama-server listener.",
    )
    listing = local_request(cfg, "/v1/models")
    check(any(m.get("id") == NAME for m in listing["data"]), "Wrong model alias.")
    props = local_request(cfg, "/props")
    window = props["default_generation_settings"]["n_ctx"]
    check(
        window == cfg.context and props["total_slots"] == 1,
        f"Unexpected context or slot count: {window}",
    )
    print(f"Ready: {cfg.url}/v1 | {NAME} | {window} tokens | KV {cfg.kv_cache}", flush=True)


def terminate_child(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        proc.wait(timeout=30)


@contextmanager
def serve(cfg):
    available(cfg.model_port)
    cuda(cfg)
    ensure_key(cfg)
    logs = cfg.data_dir / "logs"
    safe_target(logs)
    logs.mkdir(exist_ok=True)
    log = logs / f"server-{time.time_ns()}.log"
    print("Loading model. Local log:", log, flush=True)
    with log.open("xb") as out:
        proc = subprocess.Popen(
            arguments(cfg),
            cwd=cfg.binary.parent,
            env=environment(),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    try:
        ready(cfg, proc)
        yield proc
    finally:
        terminate_child(proc)


def signal_path(cfg, info):
    check(re.fullmatch(r"stop-[0-9a-f]{24}", info["signal"]), "Invalid stop signal.")
    return cfg.data_dir / info["signal"]


def idle(cfg):
    slots = local_request(cfg, "/slots")
    return len(slots) == 1 and slots[0].get("is_processing") is False


def stop(cfg):
    info = running(cfg)
    check(idle(cfg), "The model is busy. Wait for the current request to finish.")
    signal_path(cfg, info).touch(exist_ok=False)
    for _ in range(60):
        time.sleep(0.5)
        if not cfg.state.exists() and not owns_port(info["pid"], cfg.model_port):
            print("Stopped.")
            return
    raise RuntimeError("Stop not confirmed. Check the original window.")


def supervise(cfg, proc, web=None):
    import msvcrt

    if web:
        for _ in range(60):
            check(web.poll() is None, "DSH Web exited during startup.")
            if owns_port(web.pid, cfg.web_port):
                break
            time.sleep(1)
        else:
            raise RuntimeError("DSH Web startup timed out.")
        print(f"DSH Web: http://{HOST}:{cfg.web_port}/ | {cfg.workspace}")
        print("新建会话，选择 Qwen4 分段阅读、localqwen 和只读权限。")
    else:
        print("Browser key file (private):", cfg.key)
        os.startfile(cfg.url + "/")
    info = dict(pid=proc.pid, port=cfg.model_port, signal="stop-" + secrets.token_hex(12))
    signal = signal_path(cfg, info)
    save_json(cfg.state, info)
    try:
        print("Keep this window open. Press Q to stop or run Stop.cmd.", flush=True)
        while proc.poll() is None and (not web or web.poll() is None):
            if signal.exists() or (
                sys.stdin.isatty() and msvcrt.kbhit() and msvcrt.getwch().lower() == "q"
            ):
                if idle(cfg):
                    return
                print("Busy. Wait for the current request to finish.")
                signal.unlink(missing_ok=True)
            time.sleep(0.5)
        raise RuntimeError("A server exited unexpectedly. Check the local log.")
    finally:
        signal.unlink(missing_ok=True)
        cfg.state.unlink(missing_ok=True)


def probe(cfg):
    label = secrets.token_hex(4)
    req = dict(
        model=NAME,
        messages=[dict(role="user", content="Reply with only this label: " + label)],
        max_tokens=64,
        temperature=0,
        chat_template_kwargs={"enable_thinking": False},
    )
    data = local_request(cfg, "/v1/chat/completions", req, timeout=300)
    check(label in (data["choices"][0]["message"].get("content") or ""), "Test label not returned.")
    print("Synthetic chat check passed.", flush=True)
