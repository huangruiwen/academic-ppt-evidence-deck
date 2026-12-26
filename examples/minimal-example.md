# 最小调用示例（合成夹具，非真实案例结果）

本示例使用 `assets/example-input.json` 与 `assets/example-deck-model.json` 演示接口与完整流程。**其中文本为虚构合成夹具，不冒充任何正式案例输入或输出。**

## 输入

```json
{
  "case_id": "SYN-SLIDES",
  "output_contract": ["case_id", "status", "editable_source", "export_artifact", "content_map", "compliance_checks", "exceptions"]
}
```

## 调用

```bash
export SKILL=/skills/weekly-skill PYTHONUTF8=1
mkdir -p /app/work/example /app/output/example

# 1) 校验示例模型（示例为合成夹具，需 --allow-draft）
python3 "$SKILL/scripts/check_model.py" "$SKILL/assets/example-deck-model.json" \
  --brief "$SKILL/assets/example-input.json" --out /app/work/example/check.json --allow-draft

# 2) 生成示意 PPTX（无模板时降级为空白 deck，并如实记录 template_missing）
python3 "$SKILL/scripts/build_deck.py" --model "$SKILL/assets/example-deck-model.json" \
  --brief "$SKILL/assets/example-input.json" --out /app/work/example/example.pptx --work /app/work/example

# 3) 独立回读校验
python3 "$SKILL/scripts/verify_deck.py" --model "$SKILL/assets/example-deck-model.json" \
  --brief "$SKILL/assets/example-input.json" --deck /app/work/example/example.pptx \
  --out /app/work/example/verify.json --work /app/work/example
```

## 示意输出（格式示意，非评分结果）

```json
{
  "case_id": "SYN-SLIDES",
  "status": "partial",
  "editable_source": "/app/work/example/example.pptx",
  "export_artifact": null,
  "content_map": [{"slide_no": 1, "role": "title", "claim": "示例主张", "evidence": ["p.1"]}],
  "compliance_checks": {"checks_passed": 5, "checks_total": 7},
  "exceptions": [{"code": "template_missing", "severity": "error", "handling": "blank deck; no template claim"}]
}
```

正式运行时一律使用 `discover.py` → `inspect_template.py` → `draft_model.py` → 填写 `deck-model.json` → `check_model.py` → `run_pipeline.py` 全流程，详见 `SKILL.md`。
