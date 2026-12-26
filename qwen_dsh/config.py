"""Pinned upstream artifacts and local settings. No filesystem changes on import."""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
HOST = "127.0.0.1"
NAME = "qwen4-35b-a3b-heretic-v3-iq3-xxs"
DSH_VERSION = "0.2.0-rc.2"
PROVIDER = "localqwen"
KEY_ENV = "QWEN_DSH_LOCAL_KEY"
REPO = "OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF"
REV = "a31d2884817f3a887bf3df014d9ac4106a287b18"
FILES = (
    (
        "Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf",
        15537914144,
        "f2fdd94c127873cd47c515b8b8308128ded47bd54f48775e4516400815996891",
    ),
    (
        "Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf",
        11520258240,
        "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4",
    ),
)
TAG = "b13409"
PACKS = (
    (
        "llama-b13409-bin-win-cuda-12.4-x64.zip",
        390102479,
        "bca96a6734b4a03e6229bc773047752a70a337951311450c339402c9fee24fba",
    ),
    (
        "cudart-llama-bin-win-cuda-12.4-x64.zip",
        391443627,
        "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
    ),
)


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def local_path(value):
    check(isinstance(value, str) and value.strip(), "Expected a local path.")
    raw = os.path.expandvars(value)
    check(not re.search(r"%[^%]+%", raw), f"Unexpanded variable in {value}")
    path = Path(raw).expanduser()
    check(
        path.is_absolute() and not str(path).startswith("\\\\"),
        f"Use an absolute local path, not a network share: {value}",
    )
    return Path(os.path.abspath(path))


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    model_dir: Path
    archive_dir: Path
    workspace: Path
    dsh_entry: Path | None = None
    model_port: int = 18080
    web_port: int = 13080
    context: int = 32768
    max_tokens: int = 4096
    kv_cache: str = "f16"
    gpu: int = 0

    @property
    def url(self):
        return f"http://{HOST}:{self.model_port}"

    @property
    def binary(self):
        return self.data_dir / "bin" / TAG / "llama-server.exe"

    @property
    def key(self):
        return self.data_dir / "api-key.txt"

    @property
    def state(self):
        return self.data_dir / "instance.json"

    @property
    def overlay(self):
        return self.data_dir / "local.generated.patch.yml"

    @classmethod
    def load(cls, path=None):
        values = read(PROJECT / "settings.example.json")
        target = path or PROJECT / "settings.json"
        if target.exists() or path:
            overrides = read(target)
            check(isinstance(overrides, dict), "Settings must be a JSON object.")
            unknown = overrides.keys() - values.keys()
            check(not unknown, f"Unknown settings: {sorted(unknown)}")
            values.update(overrides)
        for name in ("data_dir", "workspace", "model_dir", "archive_dir", "dsh_entry"):
            if values[name] is not None:
                values[name] = local_path(values[name])
        root = values["data_dir"]
        check(
            root and root.parent != root and values["workspace"],
            "Choose dedicated data and workspace folders.",
        )
        values["model_dir"] = values["model_dir"] or root / "models"
        values["archive_dir"] = values["archive_dir"] or root / "downloads"
        cfg = cls(**values)
        for key in ("model_port", "web_port", "context", "max_tokens", "gpu"):
            check(type(values[key]) is int, f"{key} must be an integer.")
        check(
            1024 <= cfg.model_port <= 65535
            and 1024 <= cfg.web_port <= 65535
            and cfg.model_port != cfg.web_port,
            "Choose distinct ports from 1024 to 65535.",
        )
        check(16384 <= cfg.context <= 262144, "context must be 16384..262144.")
        check(
            256 <= cfg.max_tokens <= cfg.context // 2, "Reserve at least half of context for input."
        )
        check(cfg.kv_cache in ("f16", "q8_0"), "kv_cache must be f16 or q8_0.")
        check(0 <= cfg.gpu <= 31, "Invalid CUDA device index.")
        check(
            root != cfg.workspace
            and cfg.workspace not in root.parents
            and root not in cfg.workspace.parents,
            "Keep workspace and data_dir separate. The latter contains credentials.",
        )
        return cfg
