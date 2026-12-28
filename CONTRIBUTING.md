# 参与项目 · Contributing

最需要的反馈是更多硬件上的实测结果，特别是其他 12 GB 显卡、笔记本和内存较小的主机。加载失败、超时和引用错误也值得记录。无需购买或升级设备。

## 提交一次测量

1. 阅读 [基准测试说明](benchmarks/README.md)，记录项目版本、硬件和可用内存。
2. 只测试你能运行的配置。确保没有用户任务占用模型，保留失败和重复测量的结果。
3. 在 [硬件实测表单](https://github.com/Stevewy/Qwen-DSH-Windows/issues/new?template=hardware.yml) 中填写结果。报告只需贴指标，发布前检查数据。不要上传模型、日志、会话、认证链接、密钥或个人路径。

## 提交代码

在独立分支上做一项可说明的修改，附上验证步骤。请说明修改动机、适用环境、已运行的测试和仍未验证的事项。新增模型或运行库需提供上游链接、固定版本、文件大小和 SHA-256。配置应继续保持单机回环监听和独立的 DSH 数据目录。

```powershell
python -m unittest discover -s tests -v
python -I -X utf8 qwen.py doctor
node --check qwen_dsh/smoke.cjs
node --check benchmarks/agent.cjs
```

普通测试使用合成数据，无需显卡或权重。涉及模型调用的修改请另附可复现的本机结果。只在空闲的测试机运行长上下文实验。

## English

Hardware reports are welcome, including failures. Include exact model, software and device versions, window and KV type, actual token counts, repeated timings and the memory metric used. See the [benchmark guide](benchmarks/README.md) and use the hardware report form. Keep secrets, private paths, logs, session content and model files out of issues and pull requests.

For code changes, describe the motivation, scope, reproduction steps and any untested paths. Run the offline checks above. Keep automation independent of personal data and GPUs. Include a small synthetic test for bug fixes where possible.
