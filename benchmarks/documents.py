"""Controlled document QA. No input, prompt or model answer is read from a user's files."""

import argparse
import json
import random
import re
import sys
import time
from dataclasses import replace
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qwen_dsh import assets, reader, server
from qwen_dsh.config import NAME, Settings, check

SITES = ("白桦港", "松露坡", "星砂湾")
CODES = ("RB4827", "QN9016", "TZ5374")
TASK = (
    "只查白桦港、松露坡、星砂湾三个站点的最终验收签收码。忽略已撤销的旧码。"
    "每站一行，按“站名 签收码 [L原始行号]”输出，不要解释。找不到填未知，禁止猜测。"
)
SYSTEM = "你是档案核对员。只使用材料中的证据，原始行号必须从方括号照抄，保留前导零。"


def corpus(n):
    check(60 <= n <= 5000, "Choose 60..5000 lines.")
    rng = random.Random(4070)
    nouns = (
        "风速仪",
        "冷却泵",
        "电源柜",
        "温度计",
        "备用电池",
        "数据总线",
        "流量计",
        "指示灯",
        "采集器",
    )
    actions = (
        "清洁后复查",
        "重新测量",
        "完成标定",
        "更换接头",
        "复测无误",
        "完成巡检",
        "外观完好",
        "例行保养",
    )
    rows = []
    for _i in range(1, n + 1):
        rows.append(
            f"第{rng.randint(1, 28)}日，{rng.randint(1, 90)}号监测站，"
            f"{rng.choice(nouns)}读数{rng.randint(12, 99)}，{rng.choice(actions)}，记录人{rng.randint(11, 87)}号。"
        )
    truth = {}
    for index, site, code in zip((n // 20, n // 2, n * 19 // 20), SITES, CODES, strict=True):
        rows[max(0, index - 11)] = f"{site}现场回执，旧码 WX{index + 1023} 已撤销。"
        rows[index - 1] = f"{site}完成最终验收，签收码为 {code}，已由两人复核。"
        truth[site] = [code, f"[L{index:04d}]"]
    return "\n".join(f"[L{i:04d}] {row}" for i, row in enumerate(rows, 1)), truth


def score(answer, truth):
    marks = {}
    for site, (code, citation) in truth.items():
        lines = [
            s
            for s in answer.splitlines()
            if site in s and not any(x != site and x in s for x in truth)
        ]
        line = lines[0] if len(lines) == 1 else ""
        correct = re.findall(r"(?<![A-Za-z0-9])[A-Z]{2}\d{4}(?![A-Za-z0-9])", line) == [code]
        marks[site] = {
            "answer": correct,
            "cited": correct and re.findall(r"\[L\d+\]", line) == [citation],
        }
    return marks


class Session:
    def __init__(self, cfg):
        self.cfg = cfg
        self.calls = []

    def count(self, s):
        return len(
            server.local_request(
                self.cfg,
                "/tokenize",
                {"content": s, "add_special": False, "parse_special": False},
                timeout=120,
            )["tokens"]
        )

    def ask(self, task, material, limit=128):
        request = {
            "model": NAME,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": task + "\n\n" + material},
            ],
            "temperature": 0,
            "seed": 42,
            "cache_prompt": False,
            "max_tokens": limit,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        before = time.perf_counter()
        result = server.local_request(self.cfg, "/v1/chat/completions", request, timeout=3600)
        choice = result["choices"][0]
        self.calls.append(
            {
                "input": result["usage"]["prompt_tokens"],
                "output": result["usage"]["completion_tokens"],
                "elapsed_s": round(time.perf_counter() - before, 3),
                "finish": choice["finish_reason"],
            }
        )
        return choice["message"]["content"].strip()


def groups(text, width=25):
    rows = text.splitlines()
    return [
        (i // width + 1, i + 1, 0, "\n".join(rows[i : i + width]))
        for i in range(0, len(rows), width)
    ]


def query(srv, mode, text):
    if mode == "full":
        return srv.ask(TASK, text)
    if mode == "search":
        parts = reader.ranked(groups(text), "白桦港 松露坡 星砂湾 最终验收 签收码")
        return srv.ask(TASK, "\n".join(row[3] for row in sorted(parts[:4])))
    if mode == "summary":
        # A task-aware map/reduce. No lookups, no truth values and no answer repair.
        rows = [(i, i, g[3]) for i, g in enumerate(groups(text))]
        notes = []
        for batch in reader.pack(srv, rows, 5200):
            notes.append(
                srv.ask(
                    "为后续档案核查概括这批巡检记录，限80字。保留最终验收的站名、"
                    "签收码和原始[L行号]，不要记录撤销的码。没有最终验收则写无。",
                    "\n".join(row[2] for row in batch),
                    128,
                )
            )
        return srv.ask(TASK, "\n".join(notes))
    raise ValueError("unknown method")


def test_one(cfg, text, truth, mode):
    srv = Session(cfg)
    start = time.perf_counter()
    row = {"context": cfg.context, "kv": cfg.kv_cache, "method": mode, "calls": srv.calls}
    try:
        answer = query(srv, mode, text)
        row.update(answer=answer, marks=score(answer, truth))
    except HTTPError as exc:
        if exc.code != 400:
            raise
        err = json.load(exc).get("error", {})
        if err.get("type") != "exceed_context_size_error":
            raise
        row.update(error="context_overflow", prompt_tokens=err.get("n_prompt_tokens"))
    row["elapsed_s"] = round(time.perf_counter() - start, 3)
    print(json.dumps(row, ensure_ascii=False), flush=True)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--settings", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--lines", type=int, default=1100)
    p.add_argument("--windows", type=int, choices=[32, 64, 128, 256], nargs="+", default=[32, 64])
    p.add_argument("--cache", choices=("f16", "q8_0"), default="f16")
    p.add_argument(
        "--methods",
        nargs="+",
        choices=["full", "search", "summary"],
        default=["full", "search", "summary"],
    )
    a = p.parse_args()
    check(not a.out.exists(), "Choose a new result filename")
    cfg = Settings.load(a.settings)
    text, truth = corpus(a.lines)
    report = {"lines": a.lines, "chars": len(text), "truth": truth, "runs": []}
    with assets.exclusive(cfg.data_dir):
        server.available(cfg.model_port)
        assets.model_files(cfg)
        assets.install(cfg)
        for k in a.windows:
            local = replace(cfg, context=k * 1024, kv_cache=a.cache)
            with server.serve(local):
                server.probe(local)
                report["source_tokens"] = Session(local).count(text)
                print("Document tokens", report["source_tokens"], flush=True)
                for method in a.methods:
                    print("Starting", k, method, flush=True)
                    report["runs"].append(test_one(local, text, truth, method))
                    assets.save_json(a.out, report)


if __name__ == "__main__":
    main()
