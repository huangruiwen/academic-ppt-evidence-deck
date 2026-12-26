# 证据绑定、逐字数值与图表编号

## 1. 证据对象结构

每页 `claim_evidence` 与 `claims[].evidence` 使用：

```json
{
  "locator": "Fig. 3, p.5 / §4.2",
  "source": "paper.pdf",
  "quote": "原文逐字片段（含数字与单位）",
  "kind": "figure|table|section|number|equation|schematic"
}
```

`locator` 必须能被第三方按 `/app/work/materials/*.txt` 中的 `[[PAGE n]]` 标记回查；`quote` 必须是原文子串（`check_model.py` 与 `verify_deck.py` 用归一化子串双重校验，允许空白差异，不允许改写数值）。

## 2. 硬规则

1. `paper.json` / `brief.json` 的 `figures` 与 `tables` 收集所有 `Fig. N` / `Table N` 逐字图注与页码；页面引用前交叉验证，不存在即报错。
2. 数值、单位、百分号、置信区间、样本量从原文逐字复制；**不重打、不取整、不换算、不改单位**。`verify_deck.py` 会抽取页上所有非平凡数字与原文比对。
3. 示意图（schematic / conceptual / illustration）必须标 `kind: schematic`，`evidence_strength` 不得为 `strong`；展示时在 caption 注明「示意图，非实验数据」。
4. 他人结果 / 基线必须写明来源（如 `Table 1, baseline row`），不得表述为本文方法结果。
5. 缺图、位图无法取数、图注缺失时宁可只保留原文定位，不伪造图表或补造数据，并在 `uncertainty` 标 `material_missing` / `cannot_judge`。
6. 从 PDF 插图时先用 `extract_figures.py` 得到 `/app/work/figure_candidates.json`，核对 `fig_id` 与逐字 `caption` 是否与页面主张一致，再把 `path` 填入 `assets[].path`；不按文件名顺序猜测图片对应哪张图。

## 3. 逐页金标准与复核产物

- `/app/output/slide_manifest.json`：逐页实际放入 PPTX 的标题、主张、要点、表格、图片来源、备注与证据定位。
- `/app/output/evidence-map.json` / `.md`：每页 → locator / quote / source / evidence_strength 对照表。
- `/app/work/verification.json`：独立回读 PPTX 的校验结果（页数、备注覆盖、引文命中、数值逐字、图表编号、几何边界、字体、模板继承）。

## 4. 常见错误自检

- 把 Fig. 2 的 caption 写到引用 Fig. 3 的页上 → 图表编号交叉核对可拦。
- 把 `±0.4` 写成 `0.4`、把 `95% CI` 写成 `95%` → 逐字 `display` 校验可拦。
- 把方法流程图当成性能提升证据 → `schematic` 标记 + 强证据上限可拦。
- 凭印象写「提升 20%」 → 引文命中与数值逐字校验可拦。
