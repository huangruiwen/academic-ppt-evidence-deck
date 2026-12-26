---
name: academic-ppt-evidence-deck
description: Turn a real research paper or scientific material into a template-compliant, natively editable academic presentation with page-level claim/evidence mapping, speaker notes, real PDF/PNG render checks, and an honest result.json. Use for academic PPT generation, slide editing/adaptation, inserting real paper figures, organizing page order and narrative arc under a fixed audience/time/slide budget, or producing a verifiable page-level evidence map. Works from actual /input/case.json, material.json, artifacts/slide-workorder.json and real target-template.pptx / starting-deck.pptx. Not for literature surveys, paper writing, designing new scientific figures, or developing PPT software.
---

# 学术 PPT 生成与编辑：主线先于页面 · 一页一主张一证据 · 模板继承 · 诚实可复核

本 Skill 把「连续叙述的科研材料」重排为「页级主张清楚、图表与数字可回溯、套得上给定母版、打开即可编辑放映」的学术汇报。
**Agent 的核心工作只有两件：读透实际输入、写准 `deck-model.json`；其余由确定性脚本完成建稿、回读校验、渲染检查与结果组装。**

禁止把摘要/段落整段贴页；禁止按领域标签或文件名补造数据；禁止生成占位图、凭空曲线或伪造 PDF；禁止脱离真实模板另起炉灶。

## 硬规则（任何情况下不可违反）

1. **事实来自实际文件**：先打开 `/input/case.json`、`task.md`、`material.json`、`artifacts/slide-workorder.json` 及材料/模板本体；输出契约、页数、时长、听众、编辑模式、模板继承规则一律以实际文件为准。
2. **先定主线再分页**：研究问题 → 缺口 → 方法 → 决定性证据 → 结论 → 局限；按论文贡献排序，不按论文章节机械搬运。
3. **一页一个主张**：每页唯一 `claim` + `evidence_strength`（strong/moderate/weak）+ `claim_evidence`（逐字引文 + 定位 + 来源）。示意图只能标 `schematic`，不能当强实验证据。
4. **数字、单位、图注、编号逐字**：从提取文本原样复制 `display`，不取整、不换算、不改写；`Fig. N` / `Table N` 必须在材料图/表清单中存在。
5. **模板优先**：始终用 `python-pptx` 打开真实的 `target-template.pptx` 或 `starting-deck.pptx`，只填占位符、不改母版/主题/配色/页脚；编辑模式只改指定页，未涉及页保持原样。字号不低于 14pt。
6. **备注与页面分离**：每页 `notes` 写过渡、强调、条件/限制、补充证据与预判问答，不复述页面文字。
7. **渲染预算**：`/app/output/rendered/` 只留 **1 份 PDF + 1 张拼图 `contact-sheet.png`**，不产逐页 PNG，避免多轮评测图片上限；无法导出时如实记录，绝不伪造。
8. **早保存、渐进改进**：先跑通 `run_pipeline.py` 得到诚实 `result.json`，再最多迭代 2 轮内容质量；预算 64 次模型请求 / 900 秒 / 单次 16384 tokens。

## 环境准备

```bash
export SKILL=/skills/weekly-skill PYTHONUTF8=1
mkdir -p /app/work /app/output
python3 -c "import pptx, PIL; print('deps ok')" || pip install --quiet python-pptx pillow
```

依赖：`python-pptx`、`Pillow`（渲染检查与拼图可选 PyMuPDF / pdfplumber / pypdf / pdftoppm / LibreOffice；缺失时脚本自动降级并如实记录）。本 Skill 全部资源为 UTF-8 文本，无二进制、无外部个人文件依赖。

## 标准工作流（按序执行，不要跳步）

### Step 0 — 发现真实输入与输出契约

```bash
python3 "$SKILL/scripts/discover.py" --case /input/case.json --task /input/task.md \
  --scan /input --out /app/work/brief.json
```

输出 `brief.json`：`case_id`、`output_contract`、workorder 事实（mode / slide_count / audience / duration / source_preservation / template_inheritance）、真实模板与起始 deck 路径、全部材料逐字提取文本、Fig/Table/number 候选清单。
若 `task.md` 不在 `/input/task.md`，先 `find /input /app/work -maxdepth 3 -name task.md` 定位后传入。**不要假设 `/input/paper.pdf` 存在。**
先读 `references/workflow.md` 和 `references/output-contract.md` 确认契约字段。

### Step 1 — 解析材料、提取真实图表与勘查模板

```bash
python3 "$SKILL/scripts/extract_figures.py" --brief /app/work/brief.json \
  --out /app/work/figure_candidates.json
python3 "$SKILL/scripts/inspect_template.py" \
  "$(python3 -c 'import json;d=json.load(open("/app/work/brief.json"));p=d["paths"];print(p.get("starting_deck") or p.get("template") or "")')" \
  -o /app/work/template_report.json
python3 "$SKILL/scripts/draft_model.py" --brief /app/work/brief.json \
  --template-report /app/work/template_report.json --out /app/work/deck-model.draft.json
```

`extract_figures.py` 从输入 PDF 提取**真实嵌入图片**并按同页 `Fig. N` 图注建立候选映射（仅提取、不生成，需人工核对图注后再使用）；若 PDF 为位图或提取失败，如实记 `notes`，不补造图。
`draft_model.py` 只生成**骨架**：正确页数、模板版式索引、来自原文逐字片段的候选证据；它**不是答案**，每个 `title`/`claim`/`bullets`/`assets`/`notes` 都必须由 Agent 依据真实材料填写核实。

### Step 2 — 写准 `deck-model.json`（Agent 核心工作）

把 `deck-model.draft.json` 复制为 `/app/work/deck-model.json`，先读 `references/narrative.md`、`references/evidence.md`、`references/notes_and_qa.md`，再逐页填实：

```json
{
  "case_id": "<与 brief 一致>",
  "title": "汇报标题", "goal": "一句话目标", "audience": "听众", "duration_minutes": 12,
  "mode": "create|edit|adapt", "base_slide_policy": "drop_samples|reuse|keep_all",
  "narrative_arc": ["问题","方法","证据","结论","局限"],
  "slides": [{
    "slide_no": 1, "role": "title|motivation|question|method|result|figure|table|discussion|limitation|conclusion|references",
    "layout_index": 0, "title": "页标题（主张式）",
    "claim": "本页唯一主张，一句话", "evidence_strength": "strong|moderate|weak",
    "claim_evidence": [{"locator":"Fig. 3, p.5 / §4.2","source":"paper.pdf","quote":"逐字原文","kind":"figure|table|section|number|equation|schematic"}],
    "bullets": ["要点 ≤ 5 条，每条 ≤ 90 字"],
    "table": {"headers": [], "rows": []},
    "assets": [{"path":"/input/.../fig3.png","kind":"figure","caption":"Fig. 3 原始图注","source":"paper.pdf","locator":"p.5"}],
    "notes": "讲稿：过渡/强调/限制/预判问答，不复述页面",
    "uncertainty": [], "time_sec": 60
  }],
  "edits": [{"slide_no": 2, "action": "set_title|replace_text|insert_figure|set_notes|add_slide|remove_slide|reorder", "title": "...", "reason": "..."}]
}
```

编辑/适配模式：传 `--template <starting-deck.pptx>`，填 `edits` 操作清单（逐条带 `reason`）；也可以直接逐页写 `slides` 并设 `base_slide_policy: "reuse"` 原位改写。不要覆盖起始 deck 源文件。

### Step 3 — 校验并一条命令出稿

```bash
python3 "$SKILL/scripts/check_model.py" /app/work/deck-model.json \
  --brief /app/work/brief.json --out /app/work/model-check.json

python3 "$SKILL/scripts/run_pipeline.py" --model /app/work/deck-model.json \
  --brief /app/work/brief.json --out /app/output --work /app/work
```

`run_pipeline.py` 依次执行 `check_model → build_deck → verify_deck → render_export → finalize_result`，任一步失败都会降级为诚实的 `partial` 并**始终写出 `result.json`**。

**交付产物**：
- `/app/output/presentation.pptx`（真实可编辑、继承母版）
- `/app/output/result.json`（含 `output_contract` 全部原始根字段 + `case_id`）
- `/app/output/slide_manifest.json`（逐页金标准）、`evidence-map.json/.md`、`speaker-notes.md`
- `/app/output/rendered/presentation.pdf` + `rendered/contact-sheet.png`
- `/app/work/change_records.json`、`slide_diff.md`、`version_history.json`、`verification.json`、`render_report.json`、`run_log.jsonl`

### Step 4 — 复核与修正（最多 2 轮）

检查 `result.json.status`；若为 `partial`，按 `exceptions` / `uncertainty` / `compliance_checks` 补缺后重跑 Step 3。
抽查至少 3 页：引文在提取文本命中、Fig/Table 编号存在、数值逐字一致、备注不复述页面、PDF 页数等于幻灯片数、拼图无裁切溢出。

## 异常处理速查（详见 `references/failure-playbook.md`）

| 情况 | 处置 |
|---|---|
| PDF 加密 / 扫描件无文本层 | 尝试 pypdf / `pdftotext` / OCR；仍不可读记 `material_missing`，不编造内容 |
| 缺图 / 位图无法取数 | 按原始图注与页码引用，记 `cannot_judge`；不重绘、不补造数据 |
| 模板或起始 deck 缺失 | 降级为空白 deck 并记 `template_missing`，**不宣称模板合规** |
| 缺 LibreOffice 无法导出 PDF | 记 `render_status: export_unavailable`、`status: partial`，仍交可编辑 PPTX |
| 占位符不足 / 长标题 / 大表格 | 复用母版版式，必要时加文本框或拆页，记 `change_records`；字号不低于 14pt |
| 页数超限 | 删非决定性支撑页，保留主线必需页，记录删除原因，不靠缩字号硬塞 |
| 引文/数值无来源、Fig 引用不存在 | `check_model.py` 报错，回源补证据或改页 |

## 最小调用示例（合成夹具，非真实案例）

`assets/example-input.json`、`assets/example-deck-model.json` 是明确标注的合成接口示例（虚构论文、非正式案例输出）：

```bash
python3 "$SKILL/scripts/check_model.py" "$SKILL/assets/example-deck-model.json" --out /app/work/example-check.json --allow-draft
python3 "$SKILL/scripts/build_deck.py" --model "$SKILL/assets/example-deck-model.json" \
  --out /app/work/example.pptx --work /app/work/example
python3 "$SKILL/scripts/verify_deck.py" --model "$SKILL/assets/example-deck-model.json" \
  --deck /app/work/example.pptx --out /app/work/example-verify.json --work /app/work/example
```

依赖、契约字段映射、叙事骨架、证据规则、备注/Q&A、模板与渲染细则见 `references/`；提交说明见 `SUBMISSION.md`。
