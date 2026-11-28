# 预制梁试块复核验证目录

AI/ML · 传统ML · 中型

修改业务链路时先检查受影响模块的测试，再运行整套 `pytest`。回归记录须能够定位到具体单据或计算值。

## 功能模块

| 编号 | 功能 | 核对内容 | 核心文件 | 独立测试 |
|---|---|---|---|---|
| M1 | 梁批登记 | 单据版次与隔离 | `src/beamcure/beam_register/service.py` | `tests/test_beam_register.py` |
| M2 | 养护分窗 | 截止日和成熟标签 | `src/beamcure/curing_windows/service.py` | `tests/test_curing_windows.py` |
| M3 | 成熟度特征 | 原始数据到特征 | `src/beamcure/maturity_signals/service.py` | `tests/test_maturity_signals.py` |
| M4 | 强度分类 | 训练及可重复推断 | `src/beamcure/strength_classifier/service.py` | `tests/test_strength_classifier.py` |
| M5 | 试块核验 | 回放误差及可信区间 | `src/beamcure/cube_validation/service.py` | `tests/test_cube_validation.py` |
| M6 | 配比变化 | 差异定位和外推审查 | `src/beamcure/recipe_shift/service.py` | `tests/test_recipe_shift.py` |
| M7 | 压机复检 | 硬规则与额度分配 | `src/beamcure/retest_press/service.py` | `tests/test_retest_press.py` |
| M8 | 拆模凭证 | 单据及额度证据 | `src/beamcure/casting_release/service.py` | `tests/test_casting_release.py` |
| M9 | 浇次核验 | 浇次去重、分区校准与复压单 | `src/beamcure/curing_windows/service.py` | `tests/test_cast_heat.py` |

## 深度登记

| 编号 | 边界 | 判断 | 处理位置 | 测试定位 |
|---|---|---|---|---|
| TRAP-14 | 同版不同读数 | 两条都隔离，换序结论一致 | `src/beamcure/beam_register/service.py` | `tests/test_beam_register.py::test_conflicting_same_version_is_order_independent` |
| TRAP-19 | 多个规则或外推标记重叠 | 硬约束优先，保留全部命中码 | `src/beamcure/retest_press/service.py` | `tests/test_retest_press.py::test_hard_rule_precedes_outside_reference` |
| TRAP-23 | 标签落在窗口的终点 | 终点进入隔离段，窗口为半开区间 | `src/beamcure/curing_windows/service.py` | `tests/test_curing_windows.py::test_half_open_days` |
| TRAP-32 | 大偏移细方差与常数列 | 中心化后累加，常数列尺度为一 | `src/beamcure/maturity_signals/service.py` | `tests/test_maturity_signals.py::test_cancellation_safe_scaling` |
| TRAP-42 | 拟合窗口后才回传结果 | 依标签成熟时间屏蔽，未来数据不参与拟合 | `src/beamcure/curing_windows/service.py` | `tests/test_curing_windows.py::test_mature_label_cannot_cross_partition` |
| TRAP-43 | 回放没有成熟记录 | 记录未定义状态，避免以零误差替代 | `src/beamcure/cube_validation/service.py` | `tests/test_cube_validation.py::test_no_outcome_gets_undefined_metrics` |
| TRAP-44 | 校准样本不足 | 分派前转人工判读并保留原因 | `src/beamcure/cube_validation/service.py` | `tests/test_cube_validation.py::test_empty_calibration_requires_review` |
| TRAP-53 | 单条推断与混批 | 复用冻结参数，各条估计完全一致 | `src/beamcure/strength_classifier/service.py` | `tests/test_strength_classifier.py::test_input_batch_invariance` |
| TRAP-54 | 特征版本与模型不配对 | 拒绝继续推断并要求重拟合 | `src/beamcure/strength_classifier/service.py` | `tests/test_strength_classifier.py::test_mismatched_model_input_version_fails` |
| TRAP-61 | 同浇次换单号重出 | 只在一窗留用，其余窗以 `CAST_HEAT_LEAKAGE` 隔离，换序一致 | `src/beamcure/curing_windows/service.py` | `tests/test_cast_heat.py::test_rekeyed_heat_moves_out_of_later_window` |
| TRAP-62 | 同浇次不同试块同窗 | 留用窗内各试块各自计入，不并单 | `src/beamcure/curing_windows/service.py` | `tests/test_cast_heat.py::test_same_heat_cubes_each_count_in_retained_window` |
| TRAP-63 | 缺测单误并浇次 | 五项量测不全不参与归并 | `src/beamcure/curing_windows/service.py` | `tests/test_cast_heat.py::test_partial_profile_is_never_quarantined` |
| TRAP-64 | 某区校准缺一类实绩 | 该区当班单转人工判读，不借外区斜率，不扣工位 | `src/beamcure/cube_validation/service.py` | `tests/test_cast_heat.py::test_zone_missing_a_class_routes_to_manual_review_without_spending_capacity` |
| TRAP-65 | 同浇次多张复压单 | 按浇次重出单张复压单，换序结果一致 | `src/beamcure/retest_press/service.py` | `tests/test_casting_release.py::test_reissued_repress_docket_is_stable_under_reordering` |
