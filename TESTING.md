# 验证记录 · Test notes

## v0.1.0 复现材料

后续对照测试覆盖 32K、64K、128K、256K 的 FP16 和 Q8_0，以及实际的 135,738 token 请求。请参阅[硬件与性能记录](docs/hardware.md)、[详细方法](benchmarks/README.md)和[原始数据](docs/results/)。

离线测试会用随附的 JSON 复算短测中位数，核对 CSV、内存峰值和文档耗时，重新生成测试档案并核对答案与行号，同时检查 Agent 任务和工具调用统计。这些检查验证已保存数据的一致性。要在自己的机器上测量速度，请按复现指南运行推理脚本。

## 首轮原型验证

验证环境为 Windows x64、RTX 4070 12 GB、32 GB 内存、Python 3.12、Node.js 24、DSH 0.2.0-rc.2、llama.cpp b13409，两片 GSQ-RCO-IQ3_XXS 权重。测试使用临时端口、独立的 DSH 数据目录和生成的 TXT。

| 检查 | 结果 |
| --- | --- |
| 分片与运行库 | 对已有的两片 GGUF 和两个 ZIP 做 SHA-256 校验，解压到新目录并验证二次复用。 |
| 32K / FP16 | 确认单槽 32,768，短对话返回随机标记。DSH 在只读会话实际调用 `read`，正确返回测试文件第一行。 |
| 256K / FP16 | 确认单槽 262,144，短对话和 DSH 文件读取通过。另启动 DSH Web 并确认回环监听，测试全程不打开浏览器。 |
| 独立阅读器与停服 | 通过阅读器后端在合成 TXT 里检索编号，回答包含正确编号。`Stop.cmd` 通知本次启动器退出，模型和 DSH 测试进程都结束。 |

256K 下有一次阅读器请求处理了约 950 个输入 token、生成了 44 个 token，服务器记录总耗时约 152 秒。这是单次观察结果。实际速度与可用内存、显存和其他负载有关。

这些检查覆盖配置加载、短请求和工具调用。首轮只测了 FP16。后续 Q8_0 测试也没有覆盖填满 256K 的真实文档、全新电脑的联网全量下载、所有 GPU 或图形界面的每个按键。断点续传与摘要分批另有离线测试。

## Reproduce the checks

On Windows, open PowerShell in the extracted repository. Offline tests use only the Python standard library, including Tkinter. They simulate redirects, interrupted transfers, mismatched digests, file encodings, retrieval and summary grouping. No model or network is needed for these unit tests.

```powershell
python -m unittest discover -s tests -v
.\qwen.cmd doctor
```

With Node.js and the pinned DSH package, validate the extra profile layer. This initializes the project-specific profile and workspace.

```powershell
.\qwen.cmd check-dsh
```

With both GGUF files present, stop other instances using these ports and run the following checks one at a time. The first model launch may fetch the pinned runtime ZIPs. Each smoke test starts a server, sends a short request and shuts it down. The DSH test also creates a temporary workspace and checks a real read-only file tool call with a random first line.

```powershell
.\qwen.cmd verify
.\qwen.cmd smoke
.\qwen.cmd smoke-dsh
```

For an optional retrieval probe, run `Start.cmd` or `Chat.cmd` and wait until the slot is idle. Then open a second terminal.

```powershell
.\qwen.cmd status
.\qwen.cmd long-check --tokens 8192
```

The probe places three random labels around repeated filler. The token argument sets the amount of padding. It prints the actual prompt size and checks the order of the returned labels. Longer probes can take a long time. Successful label retrieval does not establish comprehension of long documents.

## Limits of the results

On the RTX 4070 system above, both FP16 KV settings passed the short chat and DSH read checks. The desktop reader backend and managed shutdown were also exercised at 256K. One short TXT query took roughly 152 seconds at that setting. This observation is not a benchmark. Existing weights and ZIPs were verified locally. Follow-up measurements include Q8_0 and a 135,738-token prompt. The tests did not cover full network downloads, a full 256K document, other GPUs or interactive browser sign-in.
