# 接口与运行数据

## 业务链路

词典版本 → 布卷倒排匹配 → 材质和针法规格排序 → 取料签。按工坊与制作工法选俗名，保留改写前字位；同轴入库批按色差和应领长度排序。当业务集合为空时，响应包含结构化裁决与空的 `trim_lots` 列表。业务查询以当前进程时钟为上界。

- 查询请求字段有 `id`、`text`、`at`、`start`、`stop`、`limit`、`region`、`filters`。时刻用 UTC Unix 秒表示。`start` 计入，`stop` 排除。`id` 在同一库中唯一。回执在首选拼配或受限文书的可见窗口变化后失效；布卷账或巡测补录改判排位、但首选拼配未变时，原回执继续有效。
- 修补单每段按原长单独裁下，不能把零头拼成一段。`filters.lengths_cm` 列出每段原长（至少一段，最多 120 段）；未给出时按 `cuts`（默认 2）重复 `length_cm`。各卷的裁段合计须落在可领容量（`stock_cm - sealed_cm`）之内，任一卷超出即整套拼配作废。拼配优先少开布卷，使几处补丁同色；同等卷数下按色差与领料排序择优，然后才取下限更小的残卷优先，避免残卷闲置时另开新卷。
- 名录列包括 `key`、`title`、`content`、`aliases`、`region`、`family`、`source`、`starts`、`ends`、`roles` 和 `attrs`。业务属性为 `stock_cm`、`sealed_cm`、`dye_lot`、`fiber`、`stitches`、`declared_delta`、`needle_max`、`width_mm`。字段类型、检索通道权重与时效窗见 `configs/operations.json`。
- 观测版式为 `shade.v1`（delta_e_centi、swatches）。只有采样与到达均不晚于查询的样本可参与计算。无有效观测时按下游规则读取保守登记值，来源随结果返回。
- 词典条目声明触发词 `from`、目标词 `to`、`replace` 或 `expand`、优先级与可选地区、事项、时间范围。改写帧将原文字位持久绑定到查询回执。
- 限制按登记号、范围、来源、类别或区域命中。受限资料同时需要身份符合 `roles` 与当前操作范围授权。历史 `at` 只适用于非保密业务，保密问答始终检查当前有效文书。

## 写入与恢复

使用 `stage --file <json>` 或 `POST /api/changes/stage` 提交 `ticket`、`channel`、`base` 与 `operations`。`channel` 可为 `catalog`、`dictionary`、`policy`、`signals`。行级拒绝返回原因。`publish` 使用 `ticket` 和 `effective` 签发有效行。`cancel` 使用 `ticket` 放弃未发布草稿。`rollback` 使用新的 `ticket`、`base`、较早的 `target` 和 `effective` 生成补偿版本。已撤销的目录标识持续保留墓碑，重新签发须使用新标识。相同变更重试返回相同的发布结果，旧基础世代无法覆盖新数据。

查询和回执在 SQLite 事务内绑定索引、词典、限制与观测。`GET /api/editions` 可查看历史与投影摘要。`SERVICE_OPERATOR_KEY` 配置变更接口的 Bearer 凭据。`SERVICE_READERS` 采用 `{"<token>":{"name":"<id>","roles":["<role>"]}}`，无凭据按通用身份处理。CLI 的身份文件供本机维护使用。
