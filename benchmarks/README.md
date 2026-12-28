# 从零复现测试 · Benchmark guide

这些脚本按顺序启动本地服务，用合成材料测试，然后关闭自己启动的实例。只在本机空闲时运行。运行前先按 [项目说明](../README.md) 完成安装、退出模型和 DSH，并确认端口空闲。脚本沿用 `settings.json` 的模型目录和端口，可用 `--settings` 指定另一个本地配置。请勿把配置文件或密钥上传。

## 最短路径

已安装项目、NVIDIA 驱动及 NVML 后，从仓库根目录打开 PowerShell。下方命令会预热一次，再做 3 次短请求。已有同名结果文件时请改文件名。

```powershell
python -I -B -u -X utf8 benchmarks/performance.py --windows 32 --caches f16 --out result-32.json
python -I -B -X utf8 benchmarks/report.py result-32.json
```

如果测试的是其他硬件，请先检查剩余显存、内存、系统负载和散热。无需盲目运行所有档位。当前显存计量假定只有一张 NVIDIA 卡，CUDA 和 NVML 使用相同的设备索引。脚本使用 64 位 Windows 的 `nvml.dll`。

## 完整复现命令

以下示例使用默认安装目录。报告写到本地 `measurements` 文件夹，默认不纳入版本控制。原始参考数据放在 [docs/results](../docs/results/)。

```powershell
New-Item -ItemType Directory -Force -Path measurements
python -I -B -u -X utf8 benchmarks/performance.py --out measurements/matrix.json
python -I -B -X utf8 benchmarks/report.py measurements/matrix.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 300 --windows 32 64 128 256 --cache f16 --methods full --out measurements/medium-f16.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 300 --windows 256 128 64 32 --cache q8_0 --methods full --out measurements/medium-q8.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 1100 --windows 32 --methods full --out measurements/boundary.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 1100 --windows 32 --methods search --out measurements/search32.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 1100 --windows 64 --methods full search summary --out measurements/documents.json
python -I -B -u -X utf8 benchmarks/documents.py --lines 4050 --windows 128 256 --cache q8_0 --methods full search --out measurements/long.json
python -I -B -u -X utf8 benchmarks/agents.py --out measurements/agents.json
python -I -B -X utf8 benchmarks/report.py measurements/agents.json
```

运行 `agents.py` 还需要固定版本的 DSH 和 Node.js。参考测试使用默认 32K / FP16 路由。请不要在生产任务、游戏或其他 GPU 测试期间运行推理测试。

只想查看已附的实测结果时，可直接运行下面两条命令。它们只读取 JSON，无需显卡、权重或 DSH。任务成功率以文件中已记录的题目数为分母，工具成功率只统计已记录的调用。工具记录缺失的任务会单独计数。

```powershell
python -I -B -X utf8 benchmarks/report.py docs/results/matrix.json
python -I -B -X utf8 benchmarks/report.py docs/results/agents.json
```

## 口径与边界

- `performance.py` 逐个窗口交替使用 FP16 和 Q8_0，设置单槽、相同权重、温度 0、种子 42、`cache_prompt=false`。用请求开始到首个非空 `delta.content` 计首字延迟。用输出 token 数减一，除以最后和首个可见内容块的时间差估计解码速度。如果返回 `server_tps`，可以交叉核对。分组取三次中位数，保留原始记录。每组启动和 8 token 预热单独列出。
- `peak` 记录预热后测量期间每 200 ms 采样的最大值。`gpu_mib` 是 NVML 报告的整卡已用显存，`system_mib` 为全机物理内存已用量，`working_set_mib` 为 llama-server 当前驻留的进程工作集。它们属于不同口径，不能直接相加。`baseline` 在启动模型前采样。启动期间瞬时峰值和长文任务的峰值不在这张表内。
- `documents.py` 用固定随机种子生成档案，和桌面阅读器共用关键词排序与批次打包代码。为公平比对，三个方法使用同一道题、同一套输出和行号要求。检索每 25 行一块，取分数最高的 4 块。定向摘要用约 5,200 token 预算打包，每批保留验收事实，最后汇总作答。此策略专为核对事实设计，和图形界面通用摘要的提示词不同。计时从方法调用开始，包含检索、分批、模型请求，排除加载和预先测量文档长度。
- 只在同一行出现单个指定站名和唯一正确的形如 `AB1234` 的编号时计答案正确，引用另需唯一且精确的 `[L0001]` 格式行号。答案和判分均在 JSON 中。失败、截断、引用错位均应报告。
- `agents.py` 的直接问答已附文件正文。Agent 在临时工作区以只读权限获取正文，每题用新会话，问答与 Agent 交替先后。Agent 耗时从提交提示到检测到 `turn/end`，包含工具和模型往返，轮询间隔 100 ms。排除启动模型、初始化 DSH、建会话与人工找材料的时间。要求答案精确匹配、调用工具并从成功的工具结果看到预期证据词。`model_steps` 是助手消息条数。
- 参考环境只有一台，短测不等于持续满载，窗口容量也不表示文档理解能力。请把复测的硬件、版本、输入输出长度与结果一起记录。

## Reproducing a result

Run the commands from the repository root on an idle Windows x64 machine. Install the pinned model and runtime first. Use a fresh output file for each run. The matrix uses single-GPU NVML readings, three warm measurements per pair and the median for reporting. Document tasks compare full input, keyword ranking and query-aware summaries. The four DSH tasks require a separate read-only session and real tool evidence. Report failures as well as successes. See [contributing](../CONTRIBUTING.md) for the public hardware report format.
