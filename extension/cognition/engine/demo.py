"""A-only headless demo. Live API calls belong to C and are not simulated here."""
import argparse
import json
from pathlib import Path

from .engine import Engine
from .decide import rule_decide
from .fixtures import technical_fixture, start_branch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["rules"], default="rules")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--log-dir", type=Path, default=Path("runs"))
    args = parser.parse_args()
    scenario = json.loads(args.scenario.read_text(encoding="utf-8")) if args.scenario else technical_fixture()
    engine = Engine(scenario, args.seed, args.mode, log_dir=args.log_dir)
    start_branch(engine)
    print(json.dumps({"fixture": scenario.get("is_fixture", False), "phase": engine.phase,
                      "controllers": [c["controller"] for c in engine.snapshot()["characters"]]}, ensure_ascii=False))
    while engine.phase == "branch":
        context = engine.prepare_step()
        events = engine.commit_decision(context, rule_decide(context), "rules")
        action = next(e["payload"] for e in events if e["type"] == "action")
        print(json.dumps({"tick": engine.tick, "actor": action["actor"], "action": action["type"],
                          "source": action["decision_source"], "result": action["result"]}, ensure_ascii=False))
    print(json.dumps({"phase": engine.phase, "run_id": engine.run_id, "events": engine.seq,
                      "log_path": str(args.log_dir / f"{engine.run_id}.jsonl")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
