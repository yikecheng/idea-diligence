import pytest

from idea_diligence.decision import outcome_assessment
from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.scorecard import MAX_BYTES, experiment_handoff, parse_scorecard, plan_digest, scorecard_template
from idea_diligence.storage import (
    list_followup_experiments, load_research, load_workspace, save_experiment_outcome,
    save_followup_experiment, save_followup_outcome, save_run,
)


@pytest.fixture
def report():
    return run_analysis(load_demo_brief("repro-triage"), "demo", demo_slug="repro-triage")


def sheet(plan, rows):
    return (scorecard_template(plan) + rows).encode()


def test_checked_count_does_not_claim_full_criterion(report):
    plan = report["comparison_followup"]
    card = parse_scorecard(plan, sheet(plan, "P02,no\np01,YES\n\nP03,yes\n"))
    assert card == {
        "plan_sha256": plan_digest(plan), "participants": 3, "qualifying": 2,
        "rows": [{"observation_id": f"P0{i}", "met_criterion": value}
                 for i, value in enumerate((True, False, True), 1)],
    }
    assert outcome_assessment(plan, {**card, "status": "completed"}).startswith("Insufficient observations")
    handoff = experiment_handoff(plan, "Follow-up 1")
    assert all(fragment in handoff for fragment in (
        plan["procedure"], plan["metric"], plan["threshold"], plan_digest(plan),
        "At least 4 qualifying outcomes after at least 6 total observations.",
        "additional decision criteria in your own study notes",
    ))


@pytest.mark.parametrize(("rows", "error"), [
    ("P01,yes\np01,no\n", "appears twice"),
    ("P01,yes\np1,no\n", "appears twice"),
    ("Jane_Doe,yes\n", "anonymous code"),
    ("person@example.com,yes\n", "anonymous code"),
    ("=1+1,yes\n", "anonymous code"),
    ("P01,1\n", "yes or no"),
    ("P01,yes,true\n", "one code"),
    ("P01,\"yes\n", "valid UTF-8 CSV"),
    ("\n", "at least one observation"),
])
def test_bad_observation_rows_are_rejected(report, rows, error):
    plan = report["experiment"]
    with pytest.raises(ValueError, match=error):
        parse_scorecard(plan, sheet(plan, rows))


def test_wrong_plan_and_over_limit_are_rejected(report):
    plan = report["experiment"]
    with pytest.raises(ValueError, match="different plan version"):
        parse_scorecard({**plan, "threshold": "Different decision rule"}, sheet(plan, "P01,yes\n"))
    with pytest.raises(ValueError, match="too large"):
        parse_scorecard(plan, b" " * (MAX_BYTES + 1))
    with pytest.raises(ValueError, match="2,000 observations"):
        parse_scorecard(plan, sheet(plan, "".join(f"P{i},no\n" for i in range(2_001))))


def test_import_is_atomic_replayable_and_scoped_to_saved_test(report, tmp_path):
    path = tmp_path / "runs.sqlite3"
    run = save_run(report, path)
    original = report["experiment"]
    followup = save_followup_experiment(run, report["comparison_followup"], path)
    options = {"path": path, "provenance": "simulated"}
    good = sheet(followup["plan"], "P01,yes\nP02,no\n")
    wrong = sheet(original, "P01,yes\n")
    with pytest.raises(ValueError, match="different plan version"):
        save_followup_outcome(run, followup["id"], "completed", None, None, **options, scorecard_csv=wrong)
    assert list_followup_experiments(run, path)[0]["outcome"] is None
    assert all(event["kind"] != "followup_outcome" for event in load_research(run, path)["activity"])
    with pytest.raises(ValueError, match="as observed or simulated"):
        save_followup_outcome(run, followup["id"], "completed", None, None, path=path, scorecard_csv=good)
    with pytest.raises(ValueError, match="running or completed"):
        save_followup_outcome(run, followup["id"], "planned", None, None, **options, scorecard_csv=good)
    saved = save_followup_outcome(run, followup["id"], "completed", None, None, **options, scorecard_csv=good)
    reopened = list_followup_experiments(run, path)[0]["outcome"]
    assert reopened == saved and saved["scorecard"]["qualifying"] == 1
    assert load_workspace(run, path)["outcome"] is None
    assert save_followup_outcome(run, followup["id"], "completed", None, None, **options, scorecard_csv=good) == saved
    with pytest.raises(ValueError, match="corrected scorecard"):
        save_followup_outcome(run, followup["id"], "completed", 2, 2, **options)
    result = save_followup_outcome(run, followup["id"], "completed", 2, 1, decision="revise", **options)
    assert result["scorecard"] == saved["scorecard"]
    events = [event["detail"] for event in load_research(run, path)["activity"] if event["kind"] == "followup_outcome"]
    assert len(events) == 2
    revision = next(event for event in events if event["decision"] == "revise")
    assert revision["previous"]["scorecard"] == saved["scorecard"]
    recorded = save_experiment_outcome(run, "running", None, None, **options, scorecard_csv=wrong)
    assert load_workspace(run, path)["outcome"] == recorded
    assert recorded["scorecard"]["plan_sha256"] != reopened["scorecard"]["plan_sha256"]
