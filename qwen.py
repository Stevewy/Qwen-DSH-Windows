"""Command line entry point. Run qwen.cmd --help on Windows."""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# The wrappers use python -I. Only add this trusted project, not the current directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qwen_dsh import assets, harness, server
from qwen_dsh.config import DSH_VERSION, FILES, KEY_ENV, NAME, Settings, check


def doctor(cfg):
    print("Python", sys.version.split()[0], "| 64-bit Windows")
    print("Data:", cfg.data_dir, "\nWorkspace:", cfg.workspace)
    print("Model:", cfg.model_dir, "\nArchives:", cfg.archive_dir)
    print(
        "API:",
        cfg.url + "/v1",
        "| Context:",
        cfg.context,
        "| Output:",
        cfg.max_tokens,
        "| KV:",
        cfg.kv_cache,
    )
    print("NVIDIA driver tool:", shutil.which("nvidia-smi.exe") or "not found")
    for name, size, _ in FILES:
        path = cfg.model_dir / name
        state = "missing"
        if path.is_file():
            state = "correct size" if path.stat().st_size == size else "unexpected size"
        print(name, state)
    try:
        harness.find_dsh(cfg)
        print("DeepSeek Harness", DSH_VERSION)
    except RuntimeError as exc:
        print("For DSH:", exc)
    print("Inspection only. Use verify to hash both model files.")


def smoke_dsh(cfg):
    node, entry = harness.find_dsh(cfg)
    with tempfile.TemporaryDirectory(prefix="smoke-", dir=cfg.data_dir) as folder:
        scratch = Path(folder)
        work = scratch / "workspace"
        work.mkdir()
        env = harness.environment(cfg)
        env.update(DSH_HOME=str(scratch / "dsh"))
        env[KEY_ENV] = cfg.key.read_text(encoding="ascii").strip()
        cmd = [
            node,
            Path(harness.__file__).with_name("smoke.cjs"),
            entry,
            cfg.overlay,
            str(cfg.web_port),
            NAME,
            str(cfg.context),
        ]
        result = subprocess.run(cmd, env=env, cwd=work, capture_output=True, timeout=460)
        marker = b"DSH synthetic file check passed."
        if result.returncode or marker not in result.stdout:
            error = re.search(rb"Failed check: [a-z-]+", result.stderr)
            raise RuntimeError(
                error[0].decode() if error else "DSH smoke test failed during setup."
            )
        print(marker.decode(), flush=True)


def run(cfg, action):
    if action == "doctor":
        return doctor(cfg)
    if action == "stop":
        return server.stop(cfg)
    if action == "read":
        from qwen_dsh.reader import app

        return app(cfg)
    if action == "status":
        info = server.running(cfg)
        print("Managed llama-server PID", info["pid"], "idle", server.idle(cfg))
        return
    with assets.exclusive(cfg.data_dir):
        if action in ("download", "verify"):
            return assets.model_files(cfg, allow_download=action == "download", full=True)
        if action == "check-dsh":
            harness.prepare(cfg)
            return
        use_dsh = action in ("start", "smoke-dsh")
        smoke = action in ("smoke", "smoke-dsh")
        server.available(cfg.model_port)
        if use_dsh:
            server.available(cfg.web_port)
            cmd = harness.prepare(cfg)
        missing = any(not (cfg.model_dir / name).exists() for name, _, _ in FILES)
        if missing and not smoke:
            print(
                "Up to 27.06 GB of GGUF files will be downloaded from Hugging Face to",
                cfg.model_dir,
            )
            check(
                input("Download missing files now? [y/N] ").strip().lower() in ("y", "yes"),
                "Cancelled. Set model_dir to reuse your weights.",
            )
        assets.model_files(cfg, allow_download=not smoke)
        assets.install(cfg)
        with server.serve(cfg) as proc:
            if smoke:
                server.probe(cfg)
                if use_dsh:
                    smoke_dsh(cfg)
                return
            web = harness.start(cfg, cmd) if use_dsh else None
            try:
                server.supervise(cfg, proc, web)
            finally:
                server.terminate_child(web)


def main():
    cli = argparse.ArgumentParser(description="Qwen4 + DeepSeek Harness on Windows")
    cli.add_argument(
        "action",
        choices=(
            "doctor",
            "download",
            "verify",
            "check-dsh",
            "start",
            "chat",
            "read",
            "status",
            "stop",
            "smoke",
            "smoke-dsh",
            "long-check",
        ),
    )
    cli.add_argument("--settings", type=Path, help="JSON file with local overrides")
    cli.add_argument("--tokens", type=int, help="Padding tokens for long-check (default 8192)")
    args = cli.parse_args()
    check(
        os.name == "nt" and sys.maxsize > 2**32 and sys.version_info >= (3, 11),
        "Use 64-bit Python 3.11+ on Windows.",
    )
    cfg = Settings.load(args.settings)
    if args.action == "long-check":
        from qwen_dsh import long_check

        return long_check.run(cfg, 8192 if args.tokens is None else args.tokens)
    if args.tokens is not None:
        cli.error("--tokens is only valid with long-check")
    run(cfg, args.action)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Cancelled.")
    except Exception as exc:
        print(type(exc).__name__, re.sub(r"https?://\S+", "[URL]", str(exc)), file=sys.stderr)
        sys.exit(1)
