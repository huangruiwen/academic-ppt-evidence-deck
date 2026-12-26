# 工作流、事实来源与执行预算

## 1. 事实来源优先级

1. `/input/case.json`（或 `$P2D_INPUT_DIR/case.json`）：`case_id`、`output_contract`、资源路径、约束。
2. `/input/task.md` 或 `/app/work/task.md`：任务书、mode、听众、时长、页数、模板与编辑规则。
3. `/input/material.json` 与 `/input/artifacts/slide-workorder.json`：材料清单与工单（mode、slide_count、source_preservation、template_inheritance）。
4. 真实材料文件（PDF / md / txt / docx / pptx / 图片 / 数据表）与真实 `target-template.pptx`、`starting-deck.pptx`。
5. `environment/resources.yaml`（若存在）：可用工具清单。

文件名与领域标签不可信：必须打开真实文件核对。若发现材料与标签矛盾，以材料为准并在 `uncertainty` 记录。

## 2. 发现与提取

`discover.py` 递归扫描输入目录，读取全部 JSON 并递归查找 `output_contract`、`mode`、`slide_count`、`audience`、`duration`、模板/起始 deck 路径；提取 PDF/MD/TXT/PPTX 文本到 `/app/work/materials/*.txt`，保留 `[[PAGE n]]` / `[[SLIDE n]]` 定位标记，并收集 Fig/Table/number 候选。

PDF 文本层兜底顺序：PyMuPDF → pypdf/PyPDF2/pdfplumber → `pdftotext -layout` → OCR（若可用）。仍不可读则写 `empty_text_layer_or_encrypted`，不猜测。

## 3. 时间与预算

- 64 次模型请求 / 900 秒 / 单次响应 16384 tokens（含推理）；3 个案例，每条件 3 次重复。
- **优先一次把 `deck-model.json` 写完整再跑 `run_pipeline.py`**；内容迭代最多 2 轮。
- 脚本均为确定性本地执行，不消耗模型请求；用脚本做机械校验，把模型预算留给内容取舍与证据核实。

## 4. 渲染预览图片预算

评测器汇总多轮运行的图片，存在图片数量上限。因此：
- `/app/output/rendered/` 只保留 **1 份 `presentation.pdf` + 1 张 `contact-sheet.png`**。
- 逐页 PNG 只写到临时目录 `/app/work/render_tmp` 并在拼图后清理；不要写入 `/app/output`。
- `render_report.json["previews"]` 只列 `contact-sheet.png`。
