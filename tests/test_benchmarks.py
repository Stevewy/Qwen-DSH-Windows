import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from unittest.mock import patch

from benchmarks import agents, documents, performance, report


class Benchmarks(unittest.TestCase):
    def test_agent_report_keeps_failures_and_missing_records(self):
        cases = [
            {
                "id": "partial",
                "chat": {"pass": True, "seconds": 1},
                "agent": {"pass": False, "tools": ["read", "read"], "successful_tools": 1},
            },
            {"id": "timeout", "agent": {"pass": False, "error": "timeout"}},
        ]
        lines = list(report.agent_table({"cases": cases}))
        self.assertIn("Chat 1/2 (50.0%) · DSH 0/2 (0.0%)", lines)
        self.assertIn("Recorded tool calls 1/2 (50.0%) · Missing tool records 1", lines)
        self.assertIn("n/a", list(report.agent_table({"cases": []}))[-1])
        cases[0]["agent"]["successful_tools"] = 3
        with self.assertRaises(ValueError):
            list(report.agent_table({"cases": cases}))

    def test_report_preserves_failures_and_uses_median(self):
        row = {
            "context": 32768,
            "kv": "f16",
            "runs": [{"ttft_s": v, "decode_tps": 10 * v} for v in [1, 2, 99]],
            "peak": {"gpu_mib": 12000, "system_mib": 24576, "working_set_mib": 11264},
        }
        failed = {"context": 65536, "kv": "q8_0", "runs": [], "error": "TimeoutError"}
        lines = list(report.table({"samples": [row, failed], "trials": 3}))
        self.assertIn("2.000 | 20.000 | 11.00", lines[2])
        self.assertIn("TimeoutError", lines[3])

    def test_full_matrix_balances_order(self):
        combos = list(performance.matrix(performance.WINDOWS, performance.CACHES))
        self.assertEqual(len(set(combos)), 8)
        self.assertEqual(combos[0], (32768, "f16"))
        self.assertEqual(combos[2], (65536, "q8_0"))
        self.assertEqual(combos[-1], (262144, "f16"))

    def test_ttft_skips_role_frames_and_uses_server_token_counts(self):
        def frame(delta):
            obj = {"choices": [{"delta": delta}]}
            return ("data: " + json.dumps(obj) + "\n").encode()

        stream = (
            frame({"role": "assistant"})
            + frame({"content": "abc"})
            + frame({"content": "cd"})
            + b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
            + b'data: {"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":5}}\n'
            + b"data: [DONE]\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "example"
            key.write_text("offline", encoding="ascii")
            cfg = SimpleNamespace(url="http://127.0.0.1:1", key=key)
            with (
                patch.object(performance.server.LOCAL, "open", return_value=io.BytesIO(stream)),
                patch.object(performance, "CLOCK", side_effect=[0, 1, 2, 4, 5, 6, 7, 8]),
            ):
                result = performance.stream(cfg, "example", 5)
        self.assertEqual(result["ttft_s"], 2)
        self.assertEqual(result["decode_tps"], 2)
        self.assertEqual(result["elapsed_s"], 8)

    def test_document_truth_is_derived_from_correct_lines(self):
        for n in (1100, 4050):
            text, truth = documents.corpus(n)
            self.assertEqual(len(text.splitlines()), n)
            for site, (code, tag) in truth.items():
                hit = text.splitlines()[int(tag[2:-1]) - 1]
                self.assertTrue(all(s in hit for s in [site, code, tag]))
                self.assertEqual(text.count(code), 1)

    def test_score_disallows_unpaired_or_extra_answers(self):
        truth = {"东岸": ["DD9823", "[L0053]"], "北港": ["DB4179", "[L0531]"]}
        ans = "东岸 DD9823 [L0531]\n北港 DB4179 [L0531]"
        score = documents.score(ans, truth)
        self.assertTrue(score["东岸"]["answer"])
        self.assertFalse(score["东岸"]["cited"])
        self.assertTrue(score["北港"]["cited"])
        self.assertFalse(documents.score(ans + "\n北港 DB4179 [L0001]", truth)["北港"]["answer"])
        self.assertFalse(documents.score(ans + " [L1111]", truth)["北港"]["cited"])

    def test_chat_and_agent_have_the_same_question(self):
        for case in agents.fixtures():
            self.assertNotIn(case["expected"], agents.task_text(case))
            for token in case["evidence"]:
                self.assertIn(token, "".join(case["files"].values()))

    def test_summary_sees_every_source_line(self):
        class Local:
            def __init__(self):
                self.sources = []

            def count(self, text):
                return len(text)

            def ask(self, task, material, limit=128):
                self.sources.append(material)
                return "note"

        local = Local()
        text, _ = documents.corpus(1100)
        documents.query(local, "summary", text)
        self.assertEqual("\n".join(local.sources[:-1]), text)
        self.assertGreater(len(local.sources), 2)


class PublishedResults(unittest.TestCase):
    folder = Path(__file__).resolve().parents[1] / "docs" / "results"

    def load(self, name):
        return json.loads((self.folder / f"{name}.json").read_text(encoding="utf-8"))

    def test_reference_csv_matches_recordings(self):
        short = {(r["context"], r["kv"]): r for r in self.load("matrix")["samples"]}
        medium = {
            (r["context"], r["kv"]): r
            for name in ("medium-f16", "medium-q8")
            for r in self.load(name)["runs"]
        }
        with (self.folder / "performance.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 8)
        for row in rows:
            key = (int(row["context_tokens"]), row["kv"])
            sample, doc = short.pop(key), medium.pop(key)
            self.assertEqual(int(row["short_trials"]), len(sample["runs"]))
            for field in ("ttft_s", "decode_tps"):
                value = median(t[field] for t in sample["runs"])
                self.assertEqual(row["median_" + field], f"{value:.3f}")
            self.assertEqual(int(row["peak_server_ws_mib"]), sample["peak"]["working_set_mib"])
            self.assertEqual(int(row["peak_device_used_mib"]), sample["peak"]["gpu_mib"])
            self.assertEqual(int(row["peak_system_used_mib"]), sample["peak"]["system_mib"])
            self.assertEqual(float(row["document_elapsed_s"]), doc["elapsed_s"])
            self.assertEqual(int(row["document_prompt_tokens"]), doc["calls"][0]["input"])
            cited = sum(m["cited"] for m in doc["marks"].values())
            self.assertEqual(int(row["correct_citations"]), cited)
            self.assertEqual(int(row["total_citations"]), len(doc["marks"]))
        self.assertFalse(short or medium)

    def test_recorded_answers_match_source_and_citations(self):
        for name in ("medium-f16", "medium-q8", "boundary", "documents", "search32", "long"):
            with self.subTest(name=name):
                result = self.load(name)
                source, truth = documents.corpus(result["lines"])
                self.assertEqual(len(source), result["chars"])
                self.assertEqual(truth, result["truth"])
                for row in result["runs"]:
                    if row.get("error") == "context_overflow":
                        self.assertGreater(row["prompt_tokens"], row["context"])
                    else:
                        self.assertEqual(documents.score(row["answer"], truth), row["marks"])

    def test_recorded_task_and_tool_counts(self):
        data = self.load("agents")
        expected = {case["id"]: case["expected"] for case in agents.fixtures()}
        for row in data["cases"]:
            self.assertEqual(row["expected"], expected.pop(row["id"]))
            self.assertEqual(row["chat"]["answer"], row["expected"])
            self.assertEqual(row["agent"]["answer"], row["expected"])
            self.assertTrue(row["agent"]["evidence_seen"])
        self.assertFalse(expected)
        lines = list(report.agent_table(data))
        self.assertIn("Chat 4/4 (100.0%) · DSH 4/4 (100.0%)", lines)
        self.assertIn("Recorded tool calls 6/6 (100.0%) · Missing tool records 0", lines)
