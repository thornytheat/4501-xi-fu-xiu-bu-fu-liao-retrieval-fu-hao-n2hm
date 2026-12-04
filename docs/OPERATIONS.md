# 值班复核

当剧场服装修复师需要复核戏服辅料修补领料单时运行 `PYTHONPATH=src python3 -m wardrobetrim demo --dirty`。先看初次响应中的 `editions`，再核对变更单的 `accepted`、`rejected` 与重开后的业务结果。`previous_receipt` 为 `RECEIPT_EXPIRED` 时，应使用新回执。

`sample_data/` 含工作初始状态、对应的查询及后续更正。可在本地复制更正单中的 `payload` 为 JSON 文件，通过对应 CLI 子命令重新演练。某些观察值采样较新但到达较迟，复核时使用查询时点可见的值。
