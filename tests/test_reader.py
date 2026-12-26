import tempfile
import unittest
from pathlib import Path

from qwen_dsh import reader


class Budget:
    limit = 850

    def __init__(self):
        self.batches = []

    @staticmethod
    def count(value):
        return len(value)

    def ask(self, task, text, output):
        self.batches.append(text)
        if len(task) + len(text) > self.limit:
            raise AssertionError("over budget")
        return "摘要"


class ReaderTests(unittest.TestCase):
    def test_text_encodings(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "测试.txt"
            for encoding in ("utf-8-sig", "utf-16", "utf-32", "gb18030"):
                p.write_bytes("月亮\r\n窗台".encode(encoding))
                self.assertEqual(reader.read_txt(p)[0], "月亮\n窗台")
            p.write_bytes(b"abc\x00def")
            with self.assertRaises(ValueError):
                reader.read_txt(p)

    def test_split_preserves_text_and_line_numbers(self):
        text = "第一行。\n第二行。\n第三行。\n" + "字" * 2200
        parts = reader.split_text(text, 10)
        self.assertEqual("".join(p[3] for p in parts), text)
        for _, line, offset, chunk in parts:
            self.assertEqual(text[offset - 1 : offset - 1 + len(chunk)], chunk)
            self.assertEqual(text[: offset - 1].count("\n") + 1, line)
            self.assertLessEqual(len(chunk), 10)

    def test_keyword_results_include_source(self):
        parts = [(1, 1, 1, "苹果树"), (2, 2, 5, "海边的珍珠")]
        self.assertEqual(reader.ranked(parts, "珍珠"), [parts[1]])
        result = reader.lookup(Budget(), parts, "珍珠", lambda _: None)
        self.assertIn("第2行", result)
        self.assertIn("海边的珍珠", result)
        self.assertNotIn("苹果树", result)

    def test_hierarchical_summary(self):
        budget = Budget()
        pieces = reader.split_text("夏" * 2400, 200)
        self.assertEqual(reader.summarize(budget, pieces, lambda _: None), "摘要")
        self.assertGreater(len(budget.batches), 1)
        for i in range(1, len(pieces) + 1):
            self.assertIn(f"[段{i}]", "".join(budget.batches))

    def test_reject_oversized_chunk(self):
        with self.assertRaises(ValueError):
            reader.pack(Budget(), [(1, 1, "abc")], 10)

    def test_cancel_does_not_make_a_request(self):
        import threading

        service = reader.Service.__new__(reader.Service)
        service.cancel = threading.Event()
        service.cancel.set()
        with self.assertRaises(InterruptedError):
            service.call("/tokenize")
