"""Generate B/C handoff samples from actual engine state, never invented output."""
from pathlib import Path
import json

from engine import Engine, rule_decide
from engine.fixtures import technical_fixture, start_branch
from engine.models import export_schemas


def main():
    root = Path(__file__).resolve().parent.parent
    def save(name, value):
        (root / "examples" / name).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    save("scenario.fixture.json", technical_fixture())
    e = start_branch(Engine(technical_fixture(), 7, "rules", log_dir=None))
    save("snapshot.branch.json", e.snapshot())
    context = e.prepare_step()
    save("decision-context.json", context)
    p = rule_decide(context)
    save("decision-proposal.json", p)
    e.commit_decision(context, p, "rules")
    while e.phase == "branch":
        context = e.prepare_step()
        e.commit_decision(context, rule_decide(context), "rules")
    save("snapshot.finished.json", e.snapshot())
    save("lens-character.json", e.lens_character("c2"))
    save("lens-chain.json", e.lens_chain("fixture_fact"))
    save("events.json", e.log())
    mainline_path = root / "content" / "scenario.integration.json"
    if mainline_path.exists():
        mainline = json.loads(mainline_path.read_text(encoding="utf-8"))
        story = start_branch(Engine(mainline, 7, "rules", log_dir=None))
        for _ in range(2):
            ctx = story.prepare_step()
            story.commit_decision(ctx, rule_decide(ctx), "rules")
        ctx = story.prepare_step()
        save("mainline-decision-context.json", ctx)
        story.commit_decision(ctx, rule_decide(ctx), "rules")
        save("mainline-lens-resident.json", story.lens_character("resident"))
    export_schemas(root / "schemas")
    print("Exported fixture, engine samples and JSON schemas.")


if __name__ == "__main__":
    main()
