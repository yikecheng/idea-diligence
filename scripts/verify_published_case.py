"""Verify the public Binder record and replay its decision without providers."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.published_case import load_published_case
from idea_diligence.storage import (
    list_experiment_suggestions,
    list_followup_experiments,
    load_research,
    load_run,
    load_workspace,
    resolve_experiment_suggestion,
    save_evidence_review,
    save_run,
)


def replay_decision(record: dict) -> dict[str, bool]:
    baseline = record["baseline"]
    evidence = record["evidence"]
    decision = record["decision"]
    slug = record["provenance"]["demo_slug"]
    report = run_analysis(load_demo_brief(slug), demo_slug=slug)
    source = next((item for item in report["sources"] if item["id"] == evidence["id"]), {})
    with TemporaryDirectory(prefix="published-binder-case-") as folder:
        database = Path(folder) / "replay.sqlite3"
        run_id = save_run(report, database)
        save_evidence_review(run_id, evidence["assumption_id"], evidence["id"], evidence["verdict"], path=database)
        proposals = list_experiment_suggestions(run_id, database)
        proposal = proposals[0] if proposals else {}
        waiting_for_adoption = not list_followup_experiments(run_id, database)
        result = {}
        if len(proposals) == 1 and proposal["status"] == "proposed":
            result = resolve_experiment_suggestion(run_id, proposal["id"], "apply", database)
        followups = list_followup_experiments(run_id, database)
        activity = list(reversed(load_research(run_id, database)["activity"]))
        workspace = load_workspace(run_id, database)
        final_report = load_run(run_id, database)

    history = record["history"]["local_browser_events"]
    return {
        "same_initial_brief_and_plan": (
            report["brief"] == baseline["brief"] and report["experiment"] == baseline["original_plan"]
        ),
        "same_public_source_and_passage": all(source.get(key) == evidence[key] for key in ("id", "url", "passage")),
        "no_provider_calls": report["usage"]["model_calls"] == report["usage"]["search_calls"] == 0,
        "same_recommendation_and_changed_fields": (
            proposal.get("action") == decision["action"]
            and proposal.get("changes") == [
                {**change, "before": baseline["original_plan"][change["field"]],
                 "after": decision["adopted_plan"][change["field"]]}
                for change in decision["changes"]
            ]
        ),
        "adoption_creates_the_same_followup": (
            waiting_for_adoption
            and result.get("status") == decision["status"]
            and len(followups) == 1
            and followups[0]["plan"] == decision["adopted_plan"]
        ),
        "original_plan_and_outcomes_preserved": (
            final_report["experiment"] == baseline["original_plan"]
            and workspace["outcome"] is None
            and bool(followups)
            and followups[0]["outcome"] is None
        ),
        "same_event_order": [event["kind"] for event in activity] == [event["kind"] for event in history],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hashes-only", action="store_true", help="Verify the frozen case without replaying decisions.")
    args = parser.parse_args()
    record = load_published_case()
    checks = {"record_digests_valid": True}
    if not args.hashes_only:
        checks.update(replay_decision(record))
    print(json.dumps({
        "case": record["case_id"],
        "recorded_build": record["provenance"]["deployed_revision"],
        "payload_sha256": record["integrity"]["payload_sha256"],
        "checks": checks,
    }, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
