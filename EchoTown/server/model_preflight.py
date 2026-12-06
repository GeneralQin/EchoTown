"""Send one real model decision using a labeled, independent technical fixture."""

import asyncio
import json
import time

from .model import LLMGateway, LLMUnavailable


PREFLIGHT_CONTEXT = {
    "character": {
        "char_id": "fixture_observer",
        "role": "技术测试观察者",
        "traits": {"A": 0.7, "R": 0.6, "T": 0.5, "D": 0.5, "C": 0.5, "E": 0.5},
    },
    "beliefs": [{"belief_id": "fixture_note", "kind": "observed", "claim_text": "亲眼见到一张测试纸条，无法辨认作者。", "confidence": 0.7}],
    "recent_experiences": [{"kind": "observe", "summary": "本场景只用于技术测试。"}],
    "allowed_actions": [
        {"option_id": "fixture_check", "type": "verify", "source_belief": "fixture_note", "description": "核对纸条来源"},
        {"option_id": "fixture_wait", "type": "wait", "source_belief": None, "description": "等待新信息"},
    ],
}


async def main() -> int:
    gateway = LLMGateway(max_calls=1)
    started = time.monotonic()
    try:
        await gateway.decide(PREFLIGHT_CONTEXT)
    except LLMUnavailable as exc:
        result = {"ok": False, "http_status": exc.http_status, "reason": exc.reason}
    else:
        result = {
            "ok": True, "http_status": gateway.last_http_status,
            "proposal_schema_valid": True, "candidate_valid": True, "evidence_refs_valid": True,
        }
    result.update(transport="configured_profile", context_source="technical_fixture", requests_attempted=gateway.calls, elapsed_seconds=round(time.monotonic() - started, 3))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
