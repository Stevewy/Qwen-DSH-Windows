"""Compare Windows single-GPU llama.cpp configurations with the same short prompt."""

import argparse
import ctypes as ct
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qwen_dsh import assets, server
from qwen_dsh.config import NAME, Settings, check

WINDOWS = (32, 64, 128, 256)
CACHES = ("f16", "q8_0")
CLOCK = time.perf_counter
MIB = 1024**2


def prompt(trial):
    # Put the trial ID first to defeat any long shared prefix even if a server ignores cache_prompt.
    rows = "\n".join(
        f"North station {i:02d} recorded {i * 7 + 14} packages at noon." for i in range(1, 17)
    )
    return f"Trial {trial}.\n{rows}\nList every station and its count in order, one per line. No introduction."


def stream(cfg, text, cap, timeout=180):
    """TTFT ends at the first non-empty content delta, excluding role/usage frames."""
    payload = {
        "model": NAME,
        "messages": [{"role": "user", "content": text}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": cap,
        "temperature": 0,
        "seed": 42,
        "cache_prompt": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = Request(
        cfg.url + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + cfg.key.read_text("ascii").strip(),
        },
    )
    first = last = None
    usage, timings, finish = {}, {}, None
    start = CLOCK()
    with server.LOCAL.open(req, timeout=timeout) as resp:
        for line in resp:
            now = CLOCK()
            if now - start > timeout:
                raise TimeoutError("generation deadline exceeded")
            if not line.startswith(b"data:"):
                continue
            body = line.split(b":", 1)[1].strip()
            if body == b"[DONE]":
                break
            chunk = json.loads(body)
            check("error" not in chunk, "SSE stream error")
            usage = chunk.get("usage") or usage
            timings = chunk.get("timings") or timings
            for choice in chunk.get("choices", []):
                if choice.get("delta", {}).get("content"):
                    first = first or now
                    last = now
                finish = choice.get("finish_reason") or finish
    end = CLOCK()
    check(
        first and last > first and usage.get("completion_tokens", 0) > 1 and finish,
        "Incomplete streaming response",
    )
    count = usage["completion_tokens"]
    return {
        "input": usage["prompt_tokens"],
        "output": count,
        "ttft_s": round(first - start, 4),
        "elapsed_s": round(end - start, 4),
        "decode_tps": round((count - 1) / (last - first), 3),
        "server_tps": timings.get("predicted_per_second"),
        "finish": finish,
    }


class Resources:
    """Read the model process working set and system/device totals without external packages."""

    def __init__(self, gpu):
        self.k = ct.WinDLL("kernel32")
        self.ps = ct.WinDLL("psapi")
        self.nv = ct.WinDLL(str(Path(os.environ["SystemRoot"]) / "System32/nvml.dll"))
        self.device = ct.c_void_p()
        check(self.nv.nvmlInit_v2() == 0, "NVML unavailable")
        check(self.nv.nvmlDeviceGetHandleByIndex_v2(gpu, ct.byref(self.device)) == 0, "Missing GPU")

    def close(self):
        self.nv.nvmlShutdown()

    def sample(self, proc=None):
        # MEMORYSTATUSEX starts with two DWORDs, followed by total and available physical memory.
        memory = (ct.c_uint64 * 8)()
        memory[0] = ct.sizeof(memory)
        device = (ct.c_uint64 * 3)()
        check(self.k.GlobalMemoryStatusEx(memory), "RAM query failed")
        check(self.nv.nvmlDeviceGetMemoryInfo(self.device, device) == 0, "VRAM query failed")
        row = {"gpu_mib": int(device[2] / MIB), "system_mib": int((memory[1] - memory[2]) / MIB)}
        if proc is not None:
            # PROCESS_MEMORY_COUNTERS on x64 starts with two DWORDs, peak WS and current WS.
            counters = (ct.c_uint64 * 9)()
            counters[0] = ct.sizeof(counters)
            check(
                self.ps.GetProcessMemoryInfo(
                    ct.c_void_p(int(proc._handle)), counters, ct.sizeof(counters)
                ),
                "Cannot read llama-server memory",
            )
            row["working_set_mib"] = int(counters[2] / MIB)
        return row

    @contextmanager
    def watch(self, proc):
        peak = self.sample(proc)
        errors = []
        done = threading.Event()

        def collect():
            try:
                while not done.wait(0.2):
                    for k, v in self.sample(proc).items():
                        peak[k] = max(peak[k], v)
            except Exception as exc:
                errors.append(exc)

        t = threading.Thread(target=collect, daemon=True)
        t.start()
        try:
            yield peak
        finally:
            done.set()
            t.join()
        if errors:
            raise errors[0]


def measure(cfg, resources, trials):
    row = {"context": cfg.context, "kv": cfg.kv_cache, "baseline": resources.sample(), "runs": []}
    print(f"\n{cfg.context // 1024}K / {cfg.kv_cache}", flush=True)
    try:
        start = CLOCK()
        with server.serve(cfg) as proc:
            row["startup_s"] = round(CLOCK() - start, 3)
            row["warmup"] = stream(cfg, "Warm up. List the first ten primes.", 8)
            with resources.watch(proc) as peak:
                for i in range(1, trials + 1):
                    result = stream(cfg, prompt(i), 32)
                    row["runs"].append(result)
                    print(json.dumps(result), flush=True)
            row["peak"] = peak
            print("Peak MiB", peak, flush=True)
    except Exception as exc:
        row["error"] = type(exc).__name__
        print("Failed", row["error"], str(exc)[:150], flush=True)
    return row


def matrix(windows, caches):
    # Alternate the cache order between windows to reduce first-run bias.
    for i, size in enumerate(windows):
        for cache in list(reversed(caches)) if i % 2 else caches:
            yield size * 1024, cache


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--windows", type=int, choices=WINDOWS, nargs="+", default=list(WINDOWS))
    parser.add_argument("--caches", choices=CACHES, nargs="+", default=list(CACHES))
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    check(1 <= args.trials <= 20, "Trials must be 1..20")
    check(not args.out.exists(), "Choose a new result filename")
    cfg = Settings.load(args.settings)
    gpu = subprocess.check_output(
        [
            "nvidia-smi.exe",
            f"--id={cfg.gpu}",
            "--query-gpu=name,driver_version,memory.total",
            "--format=csv,noheader",
        ],
        text=True,
    ).strip()
    results = {"model": NAME, "gpu": gpu, "trials": args.trials, "samples": []}
    with assets.exclusive(cfg.data_dir):
        server.available(cfg.model_port)
        assets.model_files(cfg)
        assets.install(cfg)
        resources = Resources(cfg.gpu)
        try:
            for window, cache in matrix(args.windows, args.caches):
                row = measure(replace(cfg, context=window, kv_cache=cache), resources, args.trials)
                results["samples"].append(row)
                assets.save_json(args.out, results)
        finally:
            resources.close()
    if any("error" in row for row in results["samples"]):
        sys.exit("One or more runs failed. Check the results and local logs.")


if __name__ == "__main__":
    main()
