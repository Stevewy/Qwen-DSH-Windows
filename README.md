# Qwen DSH Windows

[English](README.en.md) · [配置示例](settings.example.json) · [256K 配置](settings.256k.example.json) · [测试记录](TESTING.md)

在 Windows 上运行本地 Qwen4，用 DeepSeek Harness（DSH）查找工作区里的文件，或让桌面阅读器分批处理长 TXT。推理使用 llama.cpp 和一张 NVIDIA 显卡。

**项目由谁完成**　[Stevewy](https://github.com/Stevewy) 提出了这个项目的想法和使用需求，在自己的电脑上下载权重、试用原型，并反馈了读不到本地文件、上下文超限和回答截断等问题。**AI（OpenAI Codex）根据这些需求编写了本仓库的代码、测试和文档，执行了本地验证并整理发布。** 模型、推理引擎和 DSH 由各自的上游项目提供。

## RTX 4070 实测

**[12GB 显存跑 35B 大模型，256K 上下文真的有必要吗？](docs/12gb-35b-256k.md)**

在这台机器上，一次 135,738 token 的全文请求需要 481.15 秒。仍用 256K 窗口，先检索再答只用了 15.98 秒。两次都找对了三个签收码和对应行号。下面是另一组 1,100 行合成档案测试的加速回放。

![先按关键词定位原文，再核对模型给出的签收码和行号](docs/media/demo.gif)

[硬件与性能表](docs/hardware.md) · [复现实验](benchmarks/README.md) · [参与项目](CONTRIBUTING.md) · [版本规划](ROADMAP.md)

## 先选一种用法

| 想做什么 | 操作 |
| --- | --- |
| 和模型聊天 | 双击 `Chat.cmd`。网页需要密钥时，从启动窗口标出的 `api-key.txt` 复制一行内容。 |
| 让模型在指定目录找文件 | 双击 `Start.cmd`。在 DSH 新建会话，选择 **Qwen4 分段阅读**、`localqwen` 和 **只读**。 |
| 在几十万字的 TXT 中找一段话 | 保持上面任一服务运行，双击 `Read-TXT.cmd`，选择 TXT，输入原文中的名字或关键词。结果下方有候选原文、段号和行号。 |
| 看整篇摘要 | 在阅读器选择“分段总结全文”。它会逐批生成摘要，再合并各批结果。重要细节请回看原文。 |
| 释放显存 | 等任务结束，在启动窗口按 `Q`，或双击 `Stop.cmd`。请保留启动窗口直到服务停止。 |

DSH 提供工作区工具。普通聊天页面不会因为收到一个磁盘路径就能打开文件。独立阅读器只把所选文本的片段发给本机模型，不向模型提供命令行或文件工具。

## 首次运行

1. 安装 64 位 [Python](https://www.python.org/downloads/windows/) 3.11 或以上版本，保留 Windows 启动器及 Tcl/Tk。准备支持 CUDA 12.4 的 NVIDIA 驱动。参考测试机为 RTX 4070 12 GB、32 GB 内存。首次全量安装建议预留至少 35 GB 可用空间。
2. [下载本仓库 ZIP](https://github.com/Stevewy/Qwen-DSH-Windows/archive/refs/heads/main.zip) 并完整解压，或用 Git 克隆。双击 `Check.cmd` 查看解释器、路径和分片大小。这一步不下载文件。
3. 使用 DSH 时额外安装 [Node.js](https://nodejs.org/) 和下方固定版本的 DSH。验证使用 Node.js 24。已有其他 DSH 版本时，可以参考下方独立安装方式。仅用聊天和 TXT 阅读器可跳过此步。
4. 双击 `Download.cmd` **只下载权重**，约 27.06 GB。中断后再次运行可续传。首次启动模型还会按需获取约 745 MiB 的 llama.cpp 和 CUDA 压缩包。也可以直接双击 `Start.cmd` 或 `Chat.cmd`，缺少权重时会提示确认。

```powershell
npm install -g @deepseek-ai/dsh@0.2.0-rc.2
```

首次尝试 DSH，可将一个无敏感内容的 `sample.txt` 放在默认工作区 `%USERPROFILE%\Qwen-Workspace`。新建只读会话，选择上述模型和预设后发送这句话。

> 请使用 read 读取 sample.txt 的前 10 行，提取里面的日期，并标注原文行号。

阅读预设把单次 `read` 限制在 60 行、每行 800 字符、正文 6,144 字节以内。检索只覆盖部分内容。需要逐段处理时，请用 TXT 阅读器。它支持 UTF-8、带 BOM 的 UTF-16/32 和 GB18030，操作界面和回答提示使用中文。

## 复用已有权重

在 `qwen.cmd` 同级目录新建 `settings.json`，只填写要覆盖的字段。支持绝对路径、正斜杠和 `%LOCALAPPDATA%` 等 Windows 环境变量。下面的路径仅为示例。

```json
{
  "model_dir": "D:/Models/Qwen4",
  "workspace": "D:/Reading"
}
```

`model_dir` 直接指向包含以下两个文件的目录。不改名、不合并。校验失败会保留已有文件。

- `Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf`
- `Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf`

默认数据目录为 `%LOCALAPPDATA%\Qwen-DSH-Windows`。`models` 存放权重，`downloads` 存放 ZIP。可以在配置中指定 `data_dir` 或 `archive_dir`。使用独立的本地目录，避免符号链接、目录联接和网络共享。工作区需与数据目录分开。

若要保留已有 DSH 版本，可用 `npm install --prefix "$env:LOCALAPPDATA\QwenDshTools" @deepseek-ai/dsh@0.2.0-rc.2`。然后将 `dsh_entry` 设为 `%LOCALAPPDATA%/QwenDshTools/node_modules/@deepseek-ai/dsh/lib/bin.js`。启动器为项目单独设置 `DSH_HOME`，通过 `--patch` 加载本地路由，不改已有的 `~/.dsh` 配置。

## 上下文和输出

| 配置 | 单槽总窗口 | DSH 单次输出上限 | KV 缓存 |
| --- | ---: | ---: | --- |
| [默认配置](settings.example.json) | 32,768 | 4,096 | FP16 |
| [长文本示例](settings.256k.example.json) | 262,144 | 16,384 | FP16 |

停服后把长文本示例里的字段合并到 `settings.json`，再启动并新建会话。显存或内存紧张时可先减小 `context`，或将 `kv_cache` 改成 `q8_0` 后重试。KV 缓存精度与 IQ3_XXS 权重量化分别设置。单卡运行时，整套权重不必全部放进显存。

- **输入超限**　系统提示、工具、对话历史、文本和回答共用一个窗口。可新建会话、使用 `/compact` 或改用分段阅读。窗口越大，内存占用和等待时间可能越高。
- **回答被截断**　可发送“从最后一段继续，不要重复”，或调高 `max_tokens`。此项配置作用于 DSH 模型路由，桌面阅读器对每批摘要另设预算。
- **连接或端口冲突**　默认模型地址为 `http://127.0.0.1:18080/v1`，DSH 为 `http://127.0.0.1:13080/`。可分别修改 `model_port` 和 `web_port`。DSH 的首次认证请使用启动时自动打开的浏览器标签页。
- **加载失败**　先看启动窗口给出的日志路径，确认磁盘空间、驱动、可用内存和端口。模型只有一个槽，请依次运行长任务。

## 数据与来源

服务监听回环地址，启动器为本地模型创建随机密钥。项目数据目录可能包含密钥、DSH 历史、缓存和日志，请勿分享。只选择可信的工作区和只读模式。DSH 是独立应用，切换提供商、权限或插件会改变数据的去向。下载组件需要网络。

[固定版本的模型](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF/tree/a31d2884817f3a887bf3df014d9ac4106a287b18) 为第三方 Heretic v3 变体，其输出可能有误或包含不适宜内容。运行库来自 [llama.cpp b13409](https://github.com/ggml-org/llama.cpp/releases/tag/b13409)，工具环境来自 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)。仓库只包含集成代码、配置示例、测试和文档。下载文件的名称、字节数与 SHA-256 记录在 [config.py](qwen_dsh/config.py)。

## 许可证

本仓库的集成代码、测试、配置示例和文档采用 [MIT 许可证](LICENSE)。模型权重、llama.cpp、DeepSeek Harness 及其他第三方组件遵循各自的许可条款。
