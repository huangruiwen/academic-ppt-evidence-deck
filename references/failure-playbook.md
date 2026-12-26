# 异常处理手册

| 情况 | 识别方式 | 处置 | 记录字段 |
|---|---|---|---|
| PDF 加密 / 扫描件 | `discover.py` 的 `meta.warning = empty_text_layer_or_encrypted` | 依次试 pypdf / pdftotext / OCR；仍失败则只用可核验元数据，不补造正文 | `uncertainty.material_missing`, `exceptions` |
| 缺图 / 位图无法取数 | `brief.json` 有图注无对应图片文件 | 引用原图注与页码，不重绘不伪造数据 | `uncertainty.cannot_judge`, `figure_unavailable` |
| 模板或起始 deck 缺失 | `paths.template` 和 `paths.starting_deck` 均为空 | 降级空白 deck，**不宣称模板合规** | `template_missing`, `status: partial` |
| 缺 python-pptx | import 失败 | `pip install --quiet python-pptx pillow`；仍失败则交付诚实 partial | `run_failed` |
| 缺 LibreOffice | `render_report.json.status = export_unavailable` | 保留可编辑 PPTX + result.json，不伪造 PDF | `render_warning`, `status: partial` |
| 占位符不足 / 长标题 / 大表格 | `layout_estimate_issues` 非空 | 优先复用母版版式；必要加文本框或拆页；字号 ≥ 14pt | `change_records`, `compliance_checks` |
| 页数超限 | workorder `slide_count` 与模型页数不符 | 删非决定性支撑页，保留主线必需页 | `check_model.errors` → 修正后重跑 |
| 引文/数值无来源、Fig 引用不存在 | `check_model.py` / `verify_deck.py` 报错 | 回源补引文或改页，不猜测 | `quote_not_verbatim`, `figure_not_in_paper`, `numbers_verbatim_in_source` |
| 编辑目标不存在 | `edit_target_invalid` | 跳过该操作并继续，记录异常 | `exceptions` |
| 运行超时风险 | 已用模型请求/时间接近预算 | 停止内容迭代，保留已生成的诚实 partial 产物 | `run_log.jsonl` |
