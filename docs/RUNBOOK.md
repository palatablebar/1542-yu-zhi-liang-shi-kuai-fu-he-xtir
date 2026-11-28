# CURE / QA运行手册

更换班次或复算派单时使用。先确认 `/health` 返回 `ok`，再检查以下入口和凭证中的 `run_id`。

| 文档或路由 | 用途 |
|---|---|
| `sample_data/beam_register_sample.json` | 同时提供拟合、校准、回放和当班的样例 |
| `GET /api/beamcure/overview` | 默认额度和样例处置 |
| `POST /api/beamcure/run` | 用 `capacity` 和 `strategy` 调整派单，也可同时提供 `records` 与 `as_of` |
| `GET /api/beamcure/stages/<环节>` | 样例的分环节核对，可传相同额度、策略 |

导入 JSON 对象时 `records` 为 1–2500 条单据，`as_of` 为整数工日；默认第 96 日。额度接受 1–60，策略接受 `balanced` 或 `focus`。入站异常保留于第一环节。整批缺少成熟窗口时响应 422 并给出原因。

```sh
docker compose exec -T app python -m beamcure.entry evaluate --input sample_data/beam_register_sample.json --capacity 9
```

在网页筛选单号、作业区或原因，点击结果中的单号查看完整字段与处置证据。下载 JSON 可检视结果、对照原始资料摘要和模型特征版本。

核对浇次时看两处：养护分窗环节的 `cast_heat_rows`（同浇次被移出的窗口和单号，原因 `CAST_HEAT_LEAKAGE`）与 `destination_rows`（每张留用单的浇次和去向）。试块核验环节的 `作业区` 行给出各区校准方式；标为 `人工复核（缺一类实绩）` 的区，其当班单统一转人工判读，不占工位。压机复检环节的 `repress_rows` 为按浇次重出的当班复压单，同一浇次的试块共列一张单。重排导入顺序后 `run_id`、`rows` 与各环节处置应保持一致。
