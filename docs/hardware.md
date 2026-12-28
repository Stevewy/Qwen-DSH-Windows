# 硬件兼容性与性能 · Hardware and performance

## 兼容性

| 硬件 | 软件与权重 | 证据与范围 |
| --- | --- | --- |
| RTX 4070 12 GB、i5-13600KF、32 GB RAM | Windows x64、驱动 610.88、llama.cpp b13409、GSQ-RCO-IQ3_XXS | 32K、64K、128K、256K 各测 FP16 与 Q8_0，短对话和约 1 万 token 档案均成功 |
| 同一台机器，DSH 0.2.0-rc.2 | Node.js 24.15.0、Python 3.12、只读会话 | 32K FP16 的四项文件任务通过，工具调用成功 6/6。256K FP16 曾做单文件冒烟测试 |
| 其他 GPU 与内存组合 | 待实测 | 未测试，欢迎[提交结果](../CONTRIBUTING.md)。以上配置不代表最低要求 |

## 实测表

首字和生成速度来自 272 tokens 输入、32 tokens 输出，预热后测 3 次取中位数。内存为短测采样峰值。最后一列是同一份 300 行合成档案全文核对的总耗时，输入 10,113 tokens，输出 49 tokens，每组测一次。所有耗时均以秒计，内存均以 GiB 计。

| 窗口 | KV | 首字 | token/s | 进程工作集 | 整卡显存 | 全机内存 | 档案耗时 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 32K | FP16 | 0.939 | 46.624 | 13.07 | 10.92 | 24.08 | 28.276 |
| 32K | Q8_0 | 0.950 | 48.207 | 13.17 | 10.86 | 24.78 | 30.015 |
| 64K | FP16 | 0.975 | 44.647 | 12.87 | 10.92 | 23.57 | 31.681 |
| 64K | Q8_0 | 0.906 | 44.614 | 13.04 | 10.86 | 23.70 | 31.011 |
| 128K | FP16 | 1.356 | 35.418 | 12.43 | 10.89 | 23.42 | 38.807 |
| 128K | Q8_0 | 1.108 | 40.852 | 12.81 | 11.00 | 24.06 | 35.631 |
| 256K | FP16 | 1.674 | 29.411 | 11.51 | 11.00 | 23.70 | 50.678 |
| 256K | Q8_0 | 1.366 | 34.120 | 12.34 | 11.05 | 24.48 | 43.163 |

主机内存与显存按不同方式统计，不能简单相加。启动前各组已有 1,404–1,573 MiB 显存占用。启动器启用自动适配，FP16 的 Flash Attention 使用自动模式，Q8_0 则显式开启。比较结果适用于这两套配置。样本较少，不能断言所有条件下某一档更快。

## 数据索引

- [短提示原始测量](results/matrix.json) · [汇总 CSV](results/performance.csv)
- [300 行 FP16](results/medium-f16.json) · [300 行 Q8_0](results/medium-q8.json)
- [1,100 行 32K 直接输入](results/boundary.json) · [32K 检索](results/search32.json) · [64K 三种方法](results/documents.json)
- [4,050 行 128K 与 256K](results/long.json) · [文件任务与工具计数](results/agents.json)
- [文章](12gb-35b-256k.md) · [复现步骤](../benchmarks/README.md)

## English summary

One Windows PC was tested. The rows show context, KV type, median time to first visible text in seconds, median decode tokens/s, model working set, total GPU usage, system-wide RAM in GiB and seconds to answer the 10,113-token prompt. Memory peaks were sampled every 200 ms only during the three short trials. Numbers include other processes where applicable. These results do not certify other devices.
