"""Prepare a masked packet and complete the internal rehearsal through the lab API."""

from argparse import ArgumentParser
import json
from pathlib import Path

from idea_diligence.engine import FIXTURE_DIR, load_demo_brief, run_analysis
from idea_diligence.evaluation import (
    RUBRIC, attach_outputs, create_case, feedback_status, get_blind_packet,
    record_founder_feedback, record_review, reveal_review, submitted_reviews,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATABASE = ROOT / ".local" / "repro-comparison.sqlite3"


def _workspace_output() -> str:
    slug = "repro-triage"
    report = run_analysis(load_demo_brief(slug), "demo", demo_slug=slug)
    sources = {source["id"]: source for source in report["sources"]}
    target = next(row for row in report["assumptions"] if row["id"] == report["experiment"]["assumption_id"])
    test = report["experiment"]
    citations = ", ".join(f"[{source['title']}]({source['url']})" for source in sources.values())
    return (
        "### Evidence\n\n"
        "Binder offers a way to share an interactive repository, and Code Ocean packages code and environments. "
        "That makes shareable execution a weak differentiator. ReproScout demonstrates evidence review and report "
        f"export in a bounded workflow. The sources describe capabilities. {citations}\n\n"
        f"### Main uncertainty\n\n{target['statement']} {target['reason']} The public documents give context about "
        "what tools offer. Researchers’ decisions still need to be observed.\n\n"
        f"### Next test\n\n{test['procedure']} {test['metric']} {test['threshold']}"
    )


def prepare(db: Path) -> dict:
    spec = json.loads((FIXTURE_DIR / "repro_comparison_inputs.json").read_text(encoding="utf-8"))
    case_id = create_case(spec["case"], path=db, study_kind="internal", provenance=spec["provenance"])
    attach_outputs(case_id, {
        "direct_ai": spec["direct_ai"], "competitor_report": spec["competitor_report"],
        "idea_diligence": _workspace_output(),
    }, path=db)
    return {"case_id": case_id, "case": spec["case"], "rubric": RUBRIC, "outputs": get_blind_packet(case_id, path=db)}


def finish(db: Path, case_id: int, feedback: Path) -> dict:
    submissions = json.loads(feedback.read_text(encoding="utf-8"))
    review, proxy = submissions["reviewer"], submissions["founder_proxy"]
    record_review(case_id, "Independent model reviewer", review["ratings"], review["notes"], path=db)
    [stored_review] = submitted_reviews(case_id, path=db)
    if feedback_status(case_id, path=db)["can_reveal"] or reveal_review(case_id, stored_review["id"], path=db):
        raise RuntimeError("The comparison revealed before receiving the founder response.")
    record_founder_feedback(case_id, proxy["preference"], proxy["novelty"], path=db,
                            next_action=proxy["next_action"], change=proxy["change"], change_reason=proxy["reason"])
    result = reveal_review(case_id, stored_review["id"], path=db)
    if result is None:
        raise RuntimeError("The completed comparison did not reveal.")
    return result


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DATABASE)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("prepare")
    complete = actions.add_parser("finish")
    complete.add_argument("case_id", type=int)
    complete.add_argument("feedback", type=Path)
    args = parser.parse_args()
    summary = prepare(args.db) if args.action == "prepare" else finish(args.db, args.case_id, args.feedback)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
