"""Lossless neutral rendering of structured slots, no invented narrative facts."""
import json


def claim_text(claim: dict) -> str:
    return "；".join(f"{key}={json.dumps(value, ensure_ascii=False)}" for key, value in claim.items())


def rule_explanation(option: dict) -> str:
    return f"规则备用：依据当前性格及局部信息，选择候选 {option['option_id']}。"
