# 输出契约与 result.json 字段映射

公开接口样例 `assets/example-input.json` 的 `output_contract` 为：
`["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]`。
正式案例以运行时 `/input/case.json` 中的 `output_contract` 为准；`finalize_result.py` 会把契约中的**每一个根字段**原样放到 `/app/output/result.json` 顶层，缺失映射时填 `null` 并在 `null_reasons` 写明原因。

| 根字段 | 来源 | 说明 |
|---|---|---|
| `case_id` | `brief.json` / `case.json` | 与输入一致，不得改写 |
| `status` | `finalize_result.py` | `completed` / `partial` / `failed`；PDF 缺失或校验不全必须降级 `partial` |
| `editable_source` | `/app/output/presentation.pptx` | 真实可编辑 PPTX 路径，附 sha256、页数于 `deliverables` |
| `export_artifact` | `/app/output/rendered/presentation.pdf` | 真实 PDF 导出；渲染器缺失时为 null 并记原因，不伪造 |
| `content_map` | `/app/output/slide_manifest.json` | 逐页金标准：role、claim、evidence、bullets、assets、notes、uncertainty、time_sec |
| `compliance_checks` | `verification.json` + `render_report.json` | 页数、备注覆盖、引文逐字命中、图表编号、数值逐字、模板继承、字体/溢出/裁切、PDF 页数一致 |
| `exceptions` | 各阶段汇总 | 每条含 `code`、`severity`、`detail`、`handling` |

补充字段（便于复核）：`sources`、`uncertainty`（分为 `material_missing`/`cannot_judge`/`run_failed`）、`change_records`（含逐页 diff 与版本历史）、`plan`、`deliverables`、`output_contract`、`output_contract_source`、`null_reasons`。

**自检**：`finalize_result.py` 校验所有声明的工件路径真实存在；若不存在自动降级 `status: partial` 并写入 `declared_artifact_missing`。
