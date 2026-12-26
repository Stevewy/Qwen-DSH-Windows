import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qwen_dsh import config, harness, server


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.defaults = {"data_dir": str(self.root / "data"), "workspace": str(self.root / "work")}

    def load(self, **kwargs):
        file = self.root / "test.json"
        file.write_text(json.dumps(self.defaults | kwargs), encoding="utf8")
        return config.Settings.load(file)

    def test_unknown_keys(self):
        with self.assertRaisesRegex(RuntimeError, "Unknown"):
            self.load(context_size=1000)

    def test_bad_settings(self):
        for overrides in (
            dict(model_port=13080),
            dict(kv_cache="auto"),
            dict(context=123),
            dict(max_tokens=20000),
            dict(gpu=True),
            dict(workspace=str(self.root)),
        ):
            with self.subTest(overrides=overrides), self.assertRaises(RuntimeError):
                self.load(**overrides)

    def test_context_matches_both_ends(self):
        for window, output, cache in [
            (32768, 4096, "f16"),
            (262144, 16384, "f16"),
            (262144, 16384, "q8_0"),
        ]:
            cfg = self.load(context=window, max_tokens=output, kv_cache=cache)
            args = server.arguments(cfg)
            for key, value in {
                "-c": str(window),
                "-np": "1",
                "-ctk": cache,
                "-ctv": cache,
                "--host": "127.0.0.1",
                "--port": str(cfg.model_port),
            }.items():
                self.assertEqual(args[args.index(key) + 1], value)
            default, providers, preset = harness.overlay(cfg)
            provider = providers["config"]["providers"][config.PROVIDER]
            self.assertEqual(default["config"]["model"], config.NAME)
            self.assertEqual(provider["baseURL"], cfg.url + "/v1")
            self.assertEqual(provider["apiKeyEnv"], config.KEY_ENV)
            self.assertEqual(provider["models"][0]["contextWindow"], window)
            self.assertEqual(provider["models"][0]["maxTokens"], output)
            tools = preset["insert"][0]["config"]["plugins"]
            by_id = {p["id"]: p["config"] for p in tools}
            self.assertEqual(by_id["tool-fs"]["readMaxBytes"], 6144)
            self.assertNotIn("tool-shell", by_id)

    def test_isolated_dsh_environment(self):
        cfg = self.load()
        with patch.dict(
            os.environ,
            {
                "DSH_HOME": "ignore",
                "DEEPSEEK_API_KEY": "ignore",
                "OPENAI_API_KEY": "ignore",
                config.KEY_ENV: "ignore",
            },
        ):
            env = harness.environment(cfg)
            self.assertEqual(env["DSH_HOME"], str(cfg.data_dir / "dsh"))
            self.assertEqual(env["DSH_PERMISSION_MODE"], "read-only")
            self.assertNotIn("DEEPSEEK_API_KEY", env)
            self.assertNotIn("OPENAI_API_KEY", env)
            self.assertNotIn(config.KEY_ENV, env)

    def test_signal_is_local(self):
        with self.assertRaisesRegex(RuntimeError, "signal"):
            server.signal_path(self.load(), {"signal": "../stop-xxx"})

    def test_refuse_stop_when_busy(self):
        cfg = self.load()
        info = {"signal": "stop-" + "a" * 24}
        with (
            patch.object(server, "running", return_value=info),
            patch.object(server, "idle", return_value=False),
        ):
            with self.assertRaisesRegex(RuntimeError, "busy"):
                server.stop(cfg)
        self.assertFalse(server.signal_path(cfg, info).exists())

    def test_file_pin_lengths(self):
        self.assertEqual(sum(n for _, n, _ in config.FILES), 27058172384)
        for _, _, digest in config.FILES + config.PACKS:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
