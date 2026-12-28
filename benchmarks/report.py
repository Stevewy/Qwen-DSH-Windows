"""Summarize short-prompt performance or DSH task results locally. Writes no files."""

import argparse
import json
from pathlib import Path
from statistics import median


def table(data):
    yield "| Context | KV | Runs | TTFT s | Decode tok/s | Server WS GiB | Device GiB | System GiB |"
    yield "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |"
    for item in sorted(data["samples"], key=lambda x: (x["context"], x["kv"])):
        row = [str(item["context"] // 1024) + "K", item["kv"], str(len(item["runs"]))]
        if item.get("error") or len(item["runs"]) != data["trials"] or not item["runs"]:
            row += [item.get("error", "incomplete"), "—", "—", "—", "—"]
        else:
            row += [
                f"{median(t[metric] for t in item['runs']):.3f}"
                for metric in ("ttft_s", "decode_tps")
            ]
            row += [
                f"{item['peak'][field] / 1024:.2f}"
                for field in ("working_set_mib", "gpu_mib", "system_mib")
            ]
        yield "| " + " | ".join(row) + " |"


def agent_table(data):
    cases = data["cases"]
    completed = {"chat": 0, "agent": 0}
    successful = calls = missing = 0
    yield "| Task | Chat s | DSH s | Chat | DSH | Successful calls / calls |"
    yield "| --- | ---: | ---: | --- | --- | ---: |"
    for case in cases:
        times, status = [], []
        for mode in ("chat", "agent"):
            result = case.get(mode, {})
            seconds = result.get("seconds")
            times.append("—" if seconds is None else f"{seconds:.3f}")
            passed = result.get("pass") is True
            completed[mode] += passed
            status.append("pass" if passed else result.get("error", "fail"))
        agent = case.get("agent", {})
        ratio = "—"
        if "tools" in agent and "successful_tools" in agent:
            count = len(agent["tools"])
            successes = agent["successful_tools"]
            if not 0 <= successes <= count:
                raise ValueError("Inconsistent tool counts")
            successful += successes
            calls += count
            ratio = f"{successes}/{count}" if count else "—"
        else:
            missing += 1
        yield "| " + " | ".join([case["id"], *times, *status, ratio]) + " |"

    def rate(value, total):
        return f"{value}/{total} ({value / total:.1%})" if total else "n/a"

    yield ""
    yield f"Chat {rate(completed['chat'], len(cases))} · DSH {rate(completed['agent'], len(cases))}"
    yield f"Recorded tool calls {rate(successful, calls)} · Missing tool records {missing}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="JSON produced by performance.py or agents.py")
    data = json.loads(parser.parse_args().result.read_text(encoding="utf-8-sig"))
    if "cases" in data:
        print("\n".join(agent_table(data)))
        return
    if "samples" not in data:
        parser.error("Expected a performance matrix or DSH task report")
    print(data["gpu"])
    print("\n".join(table(data)))


if __name__ == "__main__":
    main()
