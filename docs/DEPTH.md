# 戏服修补辅料检索运行约束

AI/ML - 搜索与推荐。词典版本 → 布卷倒排匹配 → 材质和针法规格排序 → 取料签。

## 功能模块

| 职责 | 执行动作 | 对外入口 | 源码 | 单元测试 |
|---|---|---|---|---|
| M1 工坊俗名词典 | 解释查询并核对词语范围 | `词典变更与查询` | `src/wardrobetrim/atelier_terms/contracts.py` `src/wardrobetrim/atelier_terms/phrases.py` `src/wardrobetrim/atelier_terms/service.py` | `tests/test_atelier_terms.py` |
| M2 布卷批次账 | 审核更正与索引条目 | `目录变更与回滚` | `src/wardrobetrim/roll_register/contracts.py` `src/wardrobetrim/roll_register/postings.py` `src/wardrobetrim/roll_register/service.py` | `tests/test_roll_register.py` |
| M3 修复材料准入 | 核对权限与生效窗 | `限制变更与查询` | `src/wardrobetrim/conservation_gate/contracts.py` `src/wardrobetrim/conservation_gate/eligibility.py` `src/wardrobetrim/conservation_gate/service.py` | `tests/test_conservation_gate.py` |
| M4 织物检索 | 读取匹配与候选来源 | `find-trim` | `src/wardrobetrim/weave_lookup/contracts.py` `src/wardrobetrim/weave_lookup/matching.py` `src/wardrobetrim/weave_lookup/service.py` | `tests/test_weave_lookup.py` |
| M5 色差巡测 | 核对可见的站点观测 | `观测变更与查询` | `src/wardrobetrim/dye_observations/contracts.py` `src/wardrobetrim/dye_observations/history.py` `src/wardrobetrim/dye_observations/service.py` | `tests/test_dye_observations.py` |
| M6 辅料领料排序 | 输出可执行的业务结果 | `find-trim` | `src/wardrobetrim/allotment/contracts.py` `src/wardrobetrim/allotment/selection.py` `src/wardrobetrim/allotment/service.py` | `tests/test_allotment.py` |
| M7 取料签 | 写入并回读版本凭据 | `GET /api/receipt/{id}` | `src/wardrobetrim/pickup_slip/contracts.py` `src/wardrobetrim/pickup_slip/audit.py` `src/wardrobetrim/pickup_slip/service.py` | `tests/test_pickup_slip.py` |

## 已知边界与回归

| 登记号 | 条件 | 系统处理 | 实现 | 用例 |
|---|---|---|---|---|
| TRAP-19 | 同短语的候选规则竞争 | 按明确优先级与稳定标识选择 | `src/wardrobetrim/atelier_terms/phrases.py` | `tests/test_atelier_terms.py::TestQueryUnderstanding::test_overlapping_dictionary_priority_is_deterministic` |
| TRAP-23 | 邻接窗口共用一个时点 | 开始计入且结束排除 | `src/wardrobetrim/conservation_gate/eligibility.py` | `tests/test_conservation_gate.py::TestEligibilityRules::test_adjacent_window_does_not_block` |
| TRAP-26 | 两个草稿基于同一世代同时签发 | 按事务内的世代比较拦截迟到提交 | `src/wardrobetrim/operations.py` | `tests/test_register_workflow.py::TestRegisterWorkflow::test_two_prepared_changes_do_not_overwrite_each_other` |
| TRAP-35 | 授权条件过滤后没有可用条目 | 空集合不计排名与关联词 | `src/wardrobetrim/weave_lookup/service.py` | `tests/test_weave_lookup.py::TestCandidateDiscovery::test_empty_acl_mask_produces_no_rank_scores` |
| TRAP-42 | 已采样数据在请求完成后才到达 | 同时检查时间窗与观测可见时点 | `src/wardrobetrim/dye_observations/history.py` | `tests/test_dye_observations.py::TestObservations::test_excludes_future_and_late_observation` |
| TRAP-43 | 没有相关词项时计算权重 | 空召回给明确结果 | `src/wardrobetrim/weave_lookup/matching.py` | `tests/test_weave_lookup.py::TestCandidateDiscovery::test_no_relevant_token_yields_empty_lexical_index` |
| TRAP-45 | 全角字符和组合重音混排 | 存储到原文字符区间的映射 | `src/wardrobetrim/atelier_terms/phrases.py` | `tests/test_atelier_terms.py::TestQueryUnderstanding::test_normalized_phrase_keeps_original_unicode_span` |
| TRAP-50 | 通道的原始得分尺度不同 | 按名次归并保留来源 | `src/wardrobetrim/weave_lookup/matching.py` | `tests/test_weave_lookup.py::TestCandidateDiscovery::test_lane_scale_invariant_and_derived_from_ranks` |
| TRAP-53 | 长短查询混跑导致上下文串扰 | 每次检索单独处理请求的候选与上下文 | `src/wardrobetrim/weave_lookup/service.py` | `tests/test_weave_lookup.py::TestCandidateDiscovery::test_mixed_query_sequence_does_not_poison_the_recall` |
| TRAP-54 | 授权窗口或上游版本变化 | 首选拼配或可见窗口变化后拒绝旧回执；仅布卷账/巡测补录排位变动而首选拼配未变时沿用旧签 | `src/wardrobetrim/pickup_slip/audit.py` | `tests/test_pickup_slip.py::TestSlipSurvivesUntilBundleChanges` |
| TRAP-60 | 长短不一的各段拼配 | 每段按原长单独裁下，任一卷合计超出可领容量则整套作废 | `src/wardrobetrim/allotment/selection.py` | `tests/test_allotment.py::TestBundlePlanning` |
| TRAP-61 | 残卷优先与整卷同色的取舍 | 先少开卷使补丁同色，同等卷数再让残卷先耗尽 | `src/wardrobetrim/allotment/selection.py` | `tests/test_allotment.py::TestBundlePlanning::test_remnant_roll_is_finished_before_a_fresh_roll` |
