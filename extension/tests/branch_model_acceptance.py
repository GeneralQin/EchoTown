"""Offline decision-path checks using the packaged gateway with a local transport double."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
from unittest.mock import patch

EXT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(EXT), str(EXT / "backend"), str(EXT / "ab")]
from server.model import LLMGateway
import branch_service as branch


async def check():
    # Keep provider configuration and network completely outside this test.
    gateway = object.__new__(LLMGateway)
    gateway.configuration_error = None
    gateway.max_calls, gateway.calls, gateway.timeout = 2, 0, 1
    gateway._model = "test"
    ab = branch.ABEngine("test")
    ab.gateway = gateway
    game = branch.Game({role: branch._new_lens(role, None, []) for role in branch.ROLES})
    for seed in range(100):
        trial = deepcopy(game)
        trial.seed = str(seed)
        branch._enter_stage(trial)
        hop = trial.lines[-1]["transmission"]
        if hop["before_claim"] != hop["after_claim"]:
            break
    else:
        raise AssertionError("Expected a distorted relay")
    rumor_id = trial.lines[-1]["id"]
    before_text = next(row["text"] for row in trial.lines if row["id"] == hop["source_line_id"])
    after_text = trial.lines[-1]["text"]
    assert before_text != after_text
    trial.index = 1
    branch._enter_stage(trial)
    teacher = trial.lenses["teacher"]
    assert teacher.belief_metadata[rumor_id]["claim"] == hop["after_claim"]
    teacher_private = set(teacher.beliefs)
    seen = []

    def transport(body):
        visible = json.loads(json.loads(body)["messages"][1]["content"])
        known = {row["belief_id"]: row for row in visible["beliefs"]}
        assert set(known) == teacher_private
        assert visible["character"]["traits"] == branch._normalized_traits(teacher)
        claim = known[rumor_id]
        seen.append(claim)
        action = "seal_joint" if claim["claim_text"].endswith(after_text) else "seal_witness"
        return 200, dict(selected_option_id=action, basis=["seal_deadline", rumor_id],
                         judgments=[dict(about="转述", stance="suspect", score=.6, basis=[rumor_id])],
                         trait_keys=["T"], explanation="依据收到的转述核对封存记录。")

    gateway._request = transport
    async def decide(lens):
        return await ab.decide(lens, branch.STAGES[1], branch.CHOICES[1], "seal_standard", "seal_deadline")

    actual = await decide(teacher)
    original = deepcopy(teacher)
    original.beliefs[rumor_id] = "未经核实的转述：" + before_text
    original.belief_metadata[rumor_id]["claim"] = hop["before_claim"]
    control = await decide(original)
    assert (actual[:2], control[:2]) == (("seal_joint", "live"), ("seal_witness", "live"))
    assert actual[3]["judgments"][0]["basis"] == [rumor_id]
    consequences = []
    for result in (actual, control):
        played = deepcopy(trial)
        branch._apply_choice(played, "teacher", result[0], branch.CHOICES[1][result[0]])
        branch._advance(played, result[0])
        consequences.append((played.custodian, played.read_rights))
    assert consequences[0] != consequences[1]
    assert seen[0]["claim"] != seen[1]["claim"] or seen[0]["claim_text"] != seen[1]["claim_text"]
    budget = await decide(teacher)
    assert budget[1] == "fallback" and budget[-1]["reason"] == "call_budget" and gateway.calls == 2

    class LateGateway:
        calls = 0
        async def decide(self, context):
            self.calls += 1
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                return actual[3]

    ab.gateway = LateGateway()
    # A coarse clock can still report time remaining after the scheduler cancels the request.
    with patch.object(branch, "AB_TIMEOUT", .01), patch.object(branch, "monotonic", return_value=0.0):
        late = await decide(teacher)
    assert late[:2] == ("seal_standard", "fallback") and late[-1]["reason"] == "timeout"
    assert ab.gateway.calls == 1
    from unittest.mock import AsyncMock
    transient = ("seal_standard", "fallback", "", {}, {"reason": "network", "http_status": None})
    ab.decide = AsyncMock(side_effect=[transient, actual])
    trial.model_calls = 0
    args = (ab, trial, teacher, branch.STAGES[1], branch.CHOICES[1], "seal_standard", "seal_deadline")
    recovered = await branch.decide_action(*args)
    assert recovered[:2] == actual[:2] and trial.model_calls == 2
    assert [a["reason"] for a in recovered[-1]["attempts"]] == ["network", None]
    ab.decide = AsyncMock(return_value=transient)
    exhausted = await branch.decide_action(*args)
    assert exhausted[1] == "fallback" and ab.decide.await_count == 3
    trial.model_calls = branch.MODEL_CALLS_PER_GAME
    budgeted = await branch.decide_action(*args)
    assert budgeted[-1]["reason"] == "call_budget" and ab.decide.await_count == 3
    print("PASS bounded transport retries, audited recovery and per-game budget")
    print("PASS local received distorted report vs original changes executed legal action with fixed traits")
    print("PASS model judgments, call budget, timeout, discarded late response, zero retries")


if __name__ == "__main__":
    asyncio.run(check())
