"""No network access or model files are required for these tests."""

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from qwen_dsh import assets


class Response(io.BytesIO):
    def __init__(self, data, status, content_range=None):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Length": str(len(data)), "Content-Range": content_range}


class Transfers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name) / "sample.gguf"
        self.url = "https://example.invalid/test"
        self.part = self.dest.with_name("sample.gguf.part")
        self.content = b"GGUF123456"
        self.digest = hashlib.sha256(self.content).hexdigest()

    def download(self, response):
        opener = Mock()
        opener.open.return_value = response
        with patch.object(assets.urlreq, "build_opener", return_value=opener):
            assets.transfer(self.url, self.dest, len(self.content), self.digest)
        return opener

    def test_resume(self):
        self.part.write_bytes(b"GGUF")
        opener = self.download(Response(b"123456", 206, "bytes 4-9/10"))
        self.assertEqual(opener.open.call_args.args[0].get_header("Range"), "bytes=4-")
        self.assertEqual(self.dest.read_bytes(), self.content)
        self.assertFalse(self.part.exists())

    def test_server_ignores_range(self):
        self.part.write_bytes(b"GGUF")
        self.download(Response(self.content, 200))
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_wrong_range_keeps_partial_file(self):
        self.part.write_bytes(b"GGUF")
        with self.assertRaisesRegex(RuntimeError, "range"):
            self.download(Response(b"123456", 206, "bytes 3-8/10"))
        self.assertEqual(self.part.read_bytes(), b"GGUF")

    def test_invalid_html_response_keeps_partial_file(self):
        self.part.write_bytes(b"GGUF")
        with self.assertRaisesRegex(RuntimeError, "header"):
            self.download(Response(b"<html>oops", 200))
        self.assertEqual(self.part.read_bytes(), b"GGUF")

    def test_bad_hash_quarantined(self):
        with self.assertRaisesRegex(RuntimeError, "SHA-256"):
            self.download(Response(b"GGUF123450", 200))
        self.assertFalse(self.dest.exists())
        self.assertEqual(len(list(self.dest.parent.glob("*.bad-*"))), 1)

    def test_existing_file_never_overwritten(self):
        self.dest.write_bytes(b"GGUF123450")
        with self.assertRaisesRegex(RuntimeError, "Existing file"):
            self.download(None)
        self.assertEqual(self.dest.read_bytes(), b"GGUF123450")

    def test_completed_part_needs_no_network(self):
        self.part.write_bytes(self.content)
        self.download(None).open.assert_not_called()
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_https_cannot_downgrade(self):
        with self.assertRaisesRegex(RuntimeError, "HTTPS"):
            assets.HTTPSOnly().redirect_request(None, None, 301, "", {}, "http://example.invalid")
