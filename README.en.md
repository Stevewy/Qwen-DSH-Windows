# Qwen DSH Windows

[中文](README.md) · [Settings](settings.example.json) · [256K example](settings.256k.example.json) · [Test notes](TESTING.md)

Run Qwen4 on Windows with llama.cpp and one NVIDIA GPU. Use DeepSeek Harness (DSH) to locate files in a workspace or use the desktop reader to work through a long TXT file in batches.

**Project credit.** [Stevewy](https://github.com/Stevewy) proposed the idea and requirements, downloaded the weights, tried the prototype on a Windows machine and reported file access, context overflow and truncated answers. **AI (OpenAI Codex) wrote the integration code, tests and documentation in this repository, ran the local checks and prepared the publication.** Credit for the model, inference engine and harness belongs to their respective upstream projects.

## RTX 4070 results

A 135,738-token request took 481.15 seconds on the reference PC. With the same 256K window, keyword retrieval followed by generation took 15.98 seconds. Both paths returned the three requested codes and correct line references. The accelerated replay below visualizes a separate 1,100-line synthetic test.

![Keyword search and line-by-line answer verification](docs/media/demo.gif)

[Article in Chinese](docs/12gb-35b-256k.md) · [Hardware and timing tables](docs/hardware.md) · [Reproduce](benchmarks/README.md) · [Contribute](CONTRIBUTING.md) · [Roadmap](ROADMAP.md)

## Choose an entry point

| Goal | Run |
| --- | --- |
| Local browser chat | `Chat.cmd`. If prompted, copy the key from the private file shown in the console. |
| Ask about local files | `Start.cmd`. In a new DSH session select **Qwen4 分段阅读**, `localqwen` and **read-only**. |
| Find a passage in a TXT file | Start either service above, then open `Read-TXT.cmd`. Pick a TXT file, enter keywords and choose **按关键词提问**. The result includes matching passages and line numbers. |
| Summarize a whole TXT file | Choose **分段总结全文**. The reader summarizes batches and combines their summaries. Verify important details against the original. |
| Stop | When idle, press `Q` in the launcher or double-click `Stop.cmd`. Keep the launcher open until shutdown. |

The browser chat cannot open a file merely from its path. DSH provides workspace tools. The standalone reader only sends excerpts of the selected text to the local model and provides no file or shell tools to it. The reader's interface and prompts are in Chinese.

## First run

1. Install [64-bit Python for Windows](https://www.python.org/downloads/windows/) 3.11 or later with the Windows launcher and Tcl/Tk. Use a CUDA 12.4-capable NVIDIA driver. The test system had an RTX 4070 with 12 GB VRAM and 32 GB RAM. Allow at least 35 GB of free space for a fresh installation.
2. [Download and extract the ZIP](https://github.com/Stevewy/Qwen-DSH-Windows/archive/refs/heads/main.zip) or clone the repository. Run `Check.cmd` to see detected paths and file sizes without downloading anything.
3. For DSH, install [Node.js](https://nodejs.org/) and the pinned DSH package below. Node.js 24 was used for testing. Skip this step for chat and the TXT reader alone. An isolated npm installation is also possible.
4. Run `Download.cmd` for **weights only** (27.06 GB). Run it again to resume. The first launch also needs about 745 MiB of llama.cpp and CUDA archives. You can go directly to `Start.cmd` or `Chat.cmd` and confirm the model download when prompted.

```powershell
npm install -g @deepseek-ai/dsh@0.2.0-rc.2
```

For a first DSH test put a non-sensitive `sample.txt` in `%USERPROFILE%\Qwen-Workspace`. In the reading preset ask the model to use the read tool to list dates from the first 10 lines with line numbers. The preset limits each read to 60 lines, 800 characters per line and 6,144 bytes. Search covers selected passages only. For a full pass, use the reader. It supports UTF-8, UTF-16/32 with BOM, and GB18030.

## Existing weights and custom paths

Add `settings.json` next to `qwen.cmd` with only the values you want to override. Use absolute local paths or Windows environment variables. For example, to reuse the two original GGUF files and move the workspace, use the following settings.

```json
{
  "model_dir": "D:/Models/Qwen4",
  "workspace": "D:/Reading"
}
```

Keep both shards together with their original names.

- `Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf`
- `Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf`

The default data directory is `%LOCALAPPDATA%\Qwen-DSH-Windows`. Weights go into `models` and ZIP files into `downloads`. Set `data_dir` or `archive_dir` to relocate these. Choose dedicated local directories, avoid links and network shares, and keep the workspace separate from the data directory.

To keep another DSH version installed, use `npm install --prefix "$env:LOCALAPPDATA\QwenDshTools" @deepseek-ai/dsh@0.2.0-rc.2` and set `dsh_entry` to `%LOCALAPPDATA%/QwenDshTools/node_modules/@deepseek-ai/dsh/lib/bin.js`. The launcher sets a separate `DSH_HOME` and applies the route with `--patch`, leaving your regular `~/.dsh` profile alone.

## Context and output

| Settings | Single-slot window | DSH response cap | KV cache |
| --- | ---: | ---: | --- |
| [Default](settings.example.json) | 32,768 | 4,096 | FP16 |
| [Long context](settings.256k.example.json) | 262,144 | 16,384 | FP16 |

Stop the service, merge the desired fields into `settings.json`, restart and create a new session. Smaller windows may be much faster. If memory is tight, reduce `context` or try `kv_cache` set to `q8_0`. The IQ3_XXS weights remain unchanged.

- **Context overflow.** Instructions, tools, history, input and output share a window. Try `/compact`, a fresh session or the standalone reader.
- **Truncated answer.** Ask the model to continue from the last paragraph, or adjust `max_tokens` for the DSH route. The TXT reader has its own per-batch budgets.
- **Ports.** The model API defaults to `http://127.0.0.1:18080/v1` and DSH to `http://127.0.0.1:13080/`. Use `model_port` and `web_port` to resolve conflicts. Use the automatically opened DSH tab for authentication.
- **Startup issues.** Check the log path printed by the launcher, disk space, free memory, drivers and ports. Run tasks sequentially on the single slot.

## Data and upstream projects

Both services bind to loopback. The launcher generates a local API key. Keep the data directory private because it may contain keys, logs, DSH history and caches. Use a trusted workspace and read-only permissions. Changing providers, permissions or plugins in DSH can change where data goes. Downloads require network access.

The [pinned third-party Heretic v3 model](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF/tree/a31d2884817f3a887bf3df014d9ac4106a287b18) may generate inaccurate or inappropriate content. The runtime comes from [llama.cpp b13409](https://github.com/ggml-org/llama.cpp/releases/tag/b13409) and the workspace tools from [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness). The repository contains integration code, settings examples, tests and documentation. See [config.py](qwen_dsh/config.py) for pinned file names, sizes and SHA-256 values.

## License

The integration code, tests, settings examples and documentation in this repository are available under the [MIT License](LICENSE). Model weights, llama.cpp, DeepSeek Harness and other third-party components retain their respective licenses.
