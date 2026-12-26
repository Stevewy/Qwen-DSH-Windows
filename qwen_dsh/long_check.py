"""Optional synthetic retrieval test for an idle, running model."""

import secrets
import time

from .config import NAME, check
from .server import idle, local_request, running


def run(cfg, tokens):
    running(cfg)
    props = local_request(cfg, "/props")
    window = int(props["default_generation_settings"]["n_ctx"])
    check(1024 <= tokens <= window - 512, f"Choose 1024..{window - 512} padding tokens.")
    check(idle(cfg), "The slot is busy.")
    padding = " lake" * tokens
    actual = len(
        local_request(cfg, "/tokenize", {"content": padding, "add_special": False}, timeout=120)[
            "tokens"
        ]
    )
    check(actual == tokens, "Unexpected tokenizer. Stopping before inference.")
    a, b, c = [secrets.token_hex(4) for _ in range(3)]
    split = len(padding) // 2
    prompt = (
        f"Remember three labels. FIRST = {a}\n"
        + padding[:split]
        + f"\nMIDDLE = {b}\n"
        + padding[split:]
        + f"\nLAST = {c}\nReturn FIRST, MIDDLE and LAST values, in that order. Only the values."
    )
    start = time.monotonic()
    output = local_request(
        cfg,
        "/v1/chat/completions",
        {
            "model": NAME,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 96,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        },
        timeout=3600,
    )
    answer = output["choices"][0]["message"].get("content") or ""
    ok = 0 <= answer.find(a) < answer.find(b) < answer.find(c)
    print(
        "Prompt tokens",
        output["usage"]["prompt_tokens"],
        "elapsed seconds",
        round(time.monotonic() - start, 2),
    )
    check(ok, "Model missed one or more labels, or returned them out of order.")
    print("Three synthetic labels returned in order. This does not measure document comprehension.")
