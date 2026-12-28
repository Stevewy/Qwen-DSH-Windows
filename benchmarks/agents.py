"""Compare direct questions with the same questions run through a read-only DSH agent."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from qwen_dsh import assets, harness, server
from qwen_dsh.config import DSH_VERSION, KEY_ENV, NAME, Settings, check


def fixtures():
    rows = [f"工单 A{i:03d} 已归档，站点编号 {i + 60}。" for i in range(100)]
    rows[88] = "工单 A088 已验收，结案编号 ST6792。"
    return [
        {
            "id": "active",
            "files": {"ticket.txt": "旧提货码 WX1234 已撤销。\n当前有效提货码 XK8273。\n"},
            "task": "从 ticket.txt 取出当前有效的提货码。",
            "expected": "XK8273",
            "evidence": ["XK8273"],
        },
        {
            "id": "join",
            "files": {
                "route.txt": "西桥归乙组，东港归甲组。\n",
                "teams.txt": "甲组编号 GT8421，乙组编号 CN7053。\n",
            },
            "task": "根据 route.txt 和 teams.txt 查找西桥所属小组的编号。",
            "expected": "CN7053",
            "evidence": ["西桥", "CN7053"],
        },
        {
            "id": "balance",
            "files": {
                "stock.txt": "青箱原有 38 件，红箱原有 60 件。\n",
                "moves.txt": "青箱取出 16 件，再放入 9 件。红箱取出 10 件。\n",
            },
            "task": "依据 stock.txt 和 moves.txt，计算青箱现在有几件。只回答阿拉伯数字。",
            "expected": "31",
            "evidence": ["38", "16", "9"],
        },
        {
            "id": "beyond-first-read",
            "files": {"archive.txt": "\n".join(rows)},
            "task": "在 archive.txt 中查找工单 A088 的结案编号。",
            "expected": "ST6792",
            "evidence": ["ST6792"],
        },
    ]


def task_text(case):
    return case["task"] + "只输出答案，不要标点、说明或单位。"


def direct(cfg, case):
    context = "\n".join(f"{k}\n{v}" for k, v in case["files"].items())
    body = {
        "model": NAME,
        "messages": [{"role": "user", "content": context + "\n" + task_text(case)}],
        "max_tokens": 96,
        "temperature": 0,
        "seed": 42,
        "cache_prompt": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    before = time.perf_counter()
    result = server.local_request(cfg, "/v1/chat/completions", body, timeout=300)
    elapsed = time.perf_counter() - before
    answer = (result["choices"][0]["message"].get("content") or "").strip()
    return {
        "answer": answer[:200],
        "input": result["usage"]["prompt_tokens"],
        "output": result["usage"]["completion_tokens"],
        "seconds": round(elapsed, 3),
        "pass": answer == case["expected"],
    }


def agent(cfg, case):
    node, entry = harness.find_dsh(cfg)
    with tempfile.TemporaryDirectory(prefix="agent-case-", dir=cfg.data_dir) as tmp:
        work = Path(tmp) / "workspace"
        work.mkdir()
        for filename, contents in case["files"].items():
            (work / filename).write_text(contents, encoding="utf-8")
        env = harness.environment(cfg)
        env.update(DSH_HOME=str(Path(tmp) / "dsh"))
        env[KEY_ENV] = cfg.key.read_text(encoding="ascii").strip()
        cmd = [
            node,
            Path(__file__).with_name("agent.cjs"),
            entry,
            cfg.overlay,
            str(cfg.web_port),
            NAME,
            str(cfg.context),
        ]
        result = subprocess.run(
            cmd,
            input=json.dumps({"task": task_text(case), "evidence": case["evidence"]}).encode(),
            env=env,
            cwd=work,
            capture_output=True,
            timeout=380,
        )
        records = [s for s in result.stdout.splitlines() if s.startswith(b"CASE_RESULT ")]
        if len(records) != 1 or result.returncode:
            return {"pass": False, "error": "agent_setup_or_timeout"}
        row = json.loads(records[0].split(b" ", 1)[1])
        row["pass"] = (
            row["exact_candidate"]
            and row["answer"] == case["expected"]
            and row["evidence_seen"]
            and bool(row["tools"])
        )
        return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--settings", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    check(not args.out.exists(), "Choose a new result filename")
    base = Settings.load(args.settings)
    with assets.exclusive(base.data_dir), tempfile.TemporaryDirectory(dir=base.data_dir) as tmp:
        cfg = replace(base, workspace=Path(tmp) / "example")
        server.available(cfg.model_port)
        server.available(cfg.web_port)
        assets.model_files(cfg)
        assets.install(cfg)
        harness.prepare(cfg)
        results = {"context": cfg.context, "kv": cfg.kv_cache, "dsh": DSH_VERSION, "cases": []}
        with server.serve(cfg):
            server.probe(cfg)
            for i, case in enumerate(fixtures()):
                row = {"id": case["id"], "expected": case["expected"]}
                order = [("chat", direct), ("agent", agent)]
                for key, method in order[::-1] if i % 2 else order:
                    try:
                        row[key] = method(cfg, case)
                    except (OSError, subprocess.SubprocessError) as exc:
                        row[key] = {"pass": False, "error": type(exc).__name__}
                results["cases"].append(row)
                assets.save_json(args.out, results)
                print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
