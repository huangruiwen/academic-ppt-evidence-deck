# 提交说明 — 学术 PPT 生成与编辑（ppt-6ad93034）

## 好任务

科研人员把论文「翻译」成汇报 PPT 是高频刚需（组会、开题、答辩、评审），但难点不是复制段落，而是取舍、页序、图表引用与模板约束。常见失败非常集中：整段摘要塞满页面、关键数字抄错或按印象取整、图表放占位图或凭空曲线、覆盖母版字体配色与页脚、导出 PDF 后字体替换/文字溢出/图片裁切、多轮迭代后说不清哪一版是交付版以及每页证据来自哪里。

本题因此要求提交一个**可被 Agent 原生加载并实际运行的 Skill**，而不是预制答案；平台用 3 个固定科研案例在「基础 Agent vs 加载 Skill 的 Agent」下对照评测。这使成果必须同时满足可复跑、可核验、可编辑与诚实降级，具有很高的真实科研工作流价值。

## 好作品

作品名：`academic-ppt-evidence-deck`，入口为 `SKILL.md`（合法 YAML frontmatter），配套 13 个确定性 Python 脚本、6 份参考规则、2 份合成接口示例与 3 个自检脚本，全部为 UTF-8 文本（27 个文件，约 155 KB，无二进制、无符号链接、无外部个人文件依赖）。

**核心方法：主线先于页面 · 一页一主张一证据 · 模板继承 · 诚实可复核。**

1. **发现与证据提取**（`discover.py`）：递归勘察 `/input`，读取 `case.json`、`material.json`、`artifacts/slide-workorder.json` 与 `task.md`，提取 `output_contract`、mode、页数、时长、听众、模板/起始 deck 路径；从 PDF/MD/TXT/PPTX 逐字提取文本并保留 `[[PAGE n]]` 定位，自动收集 Fig/Table 图注与数字候选。
2. **真实图表提取、模板勘查与骨架**（`extract_figures.py`、`inspect_template.py`、`draft_model.py`）：从输入 PDF 提取真实嵌入图片并按同页 `Fig. N` 图注建立候选（只提取不生成）；骨架只含正确页数、模板版式索引与原文逐字候选证据，明确标注为草案，迫使 Agent 核实每一页主张、图表与备注。
3. **模型强校验**（`check_model.py`）：逐页检查唯一 `claim`、引文归一化逐字命中、Fig/Table 编号存在、示意图不得标 `strong`、页数与工单一致、要点数量与段落倾倒风险。
4. **原生可编辑建稿/原位编辑**（`build_deck.py`）：始终用 `python-pptx` 打开真实 `target-template.pptx` 或 `starting-deck.pptx`，继承母版/版式/主题/页脚；只填占位符，字号 ≥ 14pt，图片等比插入不裁切，绝不虚构图形；编辑模式只改指定页并保留未涉及页；每页写演讲备注；自动生成逐页 before/after diff、版本历史（含 sha256 与回退方式）和页级金标准。
5. **独立回读与导出检查**（`verify_deck.py`、`render_export.py`）：12 项机械校验（页数、备注覆盖、引文逐字、数值逐字、图表编号、几何边界、图片裁切、字号、模板继承等）；LibreOffice 导出真实 PDF，逐页 PNG 仅在临时目录生成，最终只保留 **1 份 PDF + 1 张拼图 contact-sheet.png**，避免评测图片预算超限。
6. **契约对齐与诚实降级**（`finalize_result.py`、`run_pipeline.py`）：`result.json` 顶层覆盖 `output_contract` 全部字段并附 `case_id`、`sources`、`uncertainty`（分为 `material_missing`/`cannot_judge`/`run_failed`）、`change_records`、`plan`、`deliverables`；任何阶段失败都写 `partial` 而非伪造产物。

**适用条件与边界**：适用于根据真实论文/研究材料生成或编辑学术汇报、要求页级证据可回溯和模板合规的场景；不做文献综述、论文润色、科研绘图算法或 PPT 软件开发。缺图、位图无法取数、加密/扫描 PDF、模板缺失、无 LibreOffice、页数超限等均有明确降级与记录策略（见 `references/failure-playbook.md`）。

**最小调用示例**见 `examples/minimal-example.md`（标明为合成夹具，不冒充正式案例）。

## 好效果

- **本地可复跑验证**：`tests/self_check.py` 通过（27 文件、约 155 KB、UTF-8、无二进制/凭证/语法错误）；`tests/run_selftest.py` 使用合成夹具跑通 `discover → inspect_template → draft_model → check_model → run_pipeline` 全流程，`check_model 0 errors`，`verify_deck 12/12 通过`，`result.json` 契约字段覆盖 `7/7`；编辑模式原位修改测试确认未涉及页保持不变、变更页生成 diff。
- **诚实降级验证**：本地无 LibreOffice 时 `render_export.py` 如实输出 `export_unavailable`、`finalize_result.py` 自动将状态降为 `partial`，未伪造 PDF 或预览图；评测容器具备 office-renderer 时可产出真实 PDF 与拼图。
- **相对增益来源**：与基础 Agent 相比，本 Skill 用确定性脚本把「提取逐字引文 → 绑定页级证据 → 强校验数字/图号 → 继承模板建稿 → 导出回读」固化为一次管道，减少手工核对与返工轮次；正式基线对照与分维度得分由平台统一生成，本说明不虚构任何 benchmark 分数。

## 作品公开链接

见 `GITHUB_URL.txt`（第一行公开仓库链接，第二行指定 `SKILL.md`）。
