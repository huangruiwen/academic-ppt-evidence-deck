# 模板继承、局部编辑与导出渲染

## 1. 模板继承

- `build_deck.py` 始终以 `Presentation(template_or_starting_deck)` 打开真实 PPTX，继承母版、版式、主题色、字体与页脚。
- 优先填充 `slide.placeholders` 中的 title/body/picture/table 占位符；槽位不足时新增普通文本框，并在 `change_records` 记录原因。
- 不修改 `slide_master`、`theme`、页脚占位符；不给文本强行覆盖字体/配色。
- 字号下限 14pt；形状不得越出幻灯片边界；图片通过等比缩放放入内容框，`crop_* = 0`。

## 2. 编辑 / 适配模式

- 工单若为 `edit`/`adapt`，使用 `starting-deck.pptx` 作为基准，`edits` 清单逐条执行：`set_title`、`replace_text`、`insert_figure`、`set_notes`、`add_slide`、`remove_slide`、`reorder`。
- 未涉及页保持原样；`slide_diff.md` 与 `change_records.json` 记录逐页 before/after 与操作理由。
- `version_history.json` 记录 v0（原始基准，含 sha256）与 v1（交付版）；回退方式 = 复制 v0 基准文件。

## 3. 导出与渲染检查

- `render_export.py` 调用 LibreOffice（`soffice --headless --convert-to pdf`）导出真实 PDF；用 PyMuPDF 或 `pdftoppm` 生成逐页 PNG 到临时目录，再拼成**唯一一张** `contact-sheet.png`，清理临时 PNG。
- 检查项：PDF 页数是否等于 PPTX 页数、文本层是否非空、字体列表是否疑似替换、形状边界、图片裁切、文本密度溢出估计。
- 无渲染器时如实写 `render_status: export_unavailable`，`finalize_result.py` 自动降级 `status: partial`；**不伪造 PDF 或预览图**。
