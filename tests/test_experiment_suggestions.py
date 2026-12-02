"""A review explains potential plan changes without rewriting the test."""

from copy import deepcopy

import pytest

from idea_diligence.engine import EXPERIMENT_FIELDS, load_demo_brief, run_analysis
from idea_diligence.experiment_suggestions import suggest_experiment


@pytest.fixture
def report():
    return run_analysis(load_demo_brief("repro-triage"), demo_slug="repro-triage")


@pytest.fixture
def accepted():
    return {
        "assumption_id": "A2", "source_id": "S2", "verdict": "accept",
        "note": "I checked that a repository can already be shared.", "updated_at": "2026-11-30T23:45:00+00:00",
    }


def test_existing_public_demo_suggests_a_comparable_baseline(report, accepted):
    original = deepcopy(report)
    suggestion = suggest_experiment(report, report["experiment"], accepted)
    assert suggestion["action"] == "refine"
    before, after = suggestion["before"], suggestion["after"]
    assert before == original["experiment"]
    assert report == original
    assert before["assumption_id"] == after["assumption_id"] == "A1"
    assert before["threshold"] == after["threshold"]
    assert before["count_rule"] == after["count_rule"]
    assert before["procedure"] in after["procedure"]
    assert "Binder" in after["procedure"] and "both conditions" in after["procedure"]
    assert [change["field"] for change in suggestion["changes"]] == ["procedure"]
    assert "incumbent capability" in suggestion["changes"][0]["reason"]
    expected = report["sources"][1]
    assert suggestion["evidence"]["url"] == expected["url"]
    assert suggestion["evidence"]["passage"] == expected["passage"]
    assert suggestion["evidence"]["reviewed_at"] == accepted["updated_at"]
    assert suggest_experiment(report, after, accepted)["action"] == "keep"


def test_retargets_a_documented_overlap_inside_original_capacity(report, accepted):
    found = "This documented workflow already exists in the competing product."
    for row in report["assumptions"]:
        if row["id"] == "A3":
            row["status"] = "open"
            row["statement"] = "A café worker can weigh and log a discard in under 15 seconds."
    plan = {
        **report["experiment"], "assumption_id": "A2",
        "procedure": "Show five independent café managers a mockup.",
        "time": "Four days for five 20-minute sessions", "cost": "$0 of external spend",
    }
    for row in report["assumptions"]:
        if row["id"] in {"A1", "A4"}:
            row["status"] = "supported"
    result = suggest_experiment(report, plan, accepted, effect="counterexample", finding=found, participant_limit=2)
    after = result["after"]
    assert result["action"] == "retarget"
    assert after["assumption_id"] == "A3"
    assert "at most 2 people" in after["procedure"]
    assert "five attempts" in after["procedure"]
    assert "under 15 seconds" in after["procedure"]
    assert "mockup or a bench setup" in after["procedure"]
    assert after["time"] == "Within four days"
    assert "no-spend" in after["cost"]
    assert "record unique people separately" in after["procedure"]
    assert "as a rehearsal" in after["threshold"]
    assert after["count_rule"] == {"minimum_observations": 5, "minimum_qualifying": 4}
    assert all(len(after[key]) <= limit for key, limit in EXPERIMENT_FIELDS.items())
    assert all(change["reason"] and change["before"] != change["after"] for change in result["changes"])


@pytest.mark.parametrize(
    ("effect", "finding", "signal"),
    [
        ("measurement_detail", "Arrival directions are published separately from internal route maps.", "score this verified distinction"),
        ("comparable_workflow", "Students can describe a problem and select a queue.", "comparison condition"),
    ],
)
def test_specific_confirmed_fact_refines_procedure(report, accepted, effect, finding, signal):
    # A founder can confirm a new scope implication while keeping the link directional status at context.
    report["sources"][1]["kind"] = "founder_supplied"
    report["links"][0]["stance"] = "context"
    original = report["experiment"]
    result = suggest_experiment(report, original, accepted, effect=effect, finding=finding)
    assert result["action"] == "refine"
    assert result["evidence"]["confirmed_finding"] == finding
    assert result["evidence"]["stance"] == "context"
    assert signal in result["after"]["procedure"]
    assert finding in result["after"]["procedure"]
    assert result["before"]["threshold"] == result["after"]["threshold"]
    assert [change["field"] for change in result["changes"]] == ["procedure"]


@pytest.mark.parametrize("verdict", ["question", "exclude", None])
def test_unconfirmed_source_creates_no_suggestion(report, accepted, verdict):
    assert suggest_experiment(report, report["experiment"], {**accepted, "verdict": verdict}) is None


def test_source_and_link_must_match_saved_assumption(report, accepted):
    report["links"] = [row for row in report["links"] if row["source_id"] != accepted["source_id"]]
    assert suggest_experiment(report, report["experiment"], accepted) is None


@pytest.mark.parametrize("status", ["running", "completed"])
def test_existing_protocol_stays_fixed_while_in_progress_or_completed(report, accepted, status):
    result = suggest_experiment(report, report["experiment"], accepted, plan_status=status)
    assert result["action"] == "keep"
    assert status in result["reason"]
    assert result["after"] == report["experiment"]
    assert result["changes"] == []


def test_context_source_and_positive_capability_do_not_imply_user_behavior(report, accepted):
    selected = {**accepted, "assumption_id": "A3", "source_id": "S1"}
    result = suggest_experiment(report, report["experiment"], selected)
    assert result["action"] == "keep"
    assert result["evidence"]["stance"] == "supports"
    assert result["after"] == result["before"]
    assert suggest_experiment(report, report["experiment"], accepted, effect="context")["action"] == "keep"


def test_search_metadata_cannot_trigger_plan_changes_even_after_accept(report, accepted):
    report["sources"][1]["kind"] = "search_snippet"
    result = suggest_experiment(
        report, report["experiment"], accepted, effect="counterexample", finding="This link is a possible counterexample.",
    )
    assert result["action"] == "keep"
    assert "original page" in result["reason"]


def test_confirmed_founder_challenge_drives_suggestion_while_context_waits(report, accepted):
    report["sources"][1]["kind"] = "founder_supplied"
    report["links"][0]["stance"] = "context"
    report["links"][0]["proposed_stance"] = "context"
    original = report["experiment"]
    assert suggest_experiment(report, original, accepted)["action"] == "keep"
    report["links"][0]["proposed_stance"] = "challenges"
    unassessed = suggest_experiment(report, original, accepted)
    assert unassessed["action"] == "keep" and unassessed["reason_code"] == "evidence_fit_needed"
    suggestion = suggest_experiment(report, original, accepted, evidence_fit="same_context")
    assert suggestion["action"] == "refine"
    assert suggestion["evidence"]["stance"] == "context"
    assert suggestion["evidence"]["proposed_stance"] == "challenges"
    assert "Binder" in suggestion["after"]["procedure"]


def test_flags_capacity_conflicts_and_leaves_existing_counts_untouched(report, accepted):
    result = suggest_experiment(report, report["experiment"], accepted, participant_limit=6)
    assert result["action"] == "keep"
    assert "12 people and your limit is 6" in result["reason"]
    assert result["after"] == result["before"]


def test_mixed_accepted_links_do_not_produce_automatic_direction_change(report, accepted):
    assumptions = [dict(row, reviewed_status="mixed") if row["id"] == "A2" else row for row in report["assumptions"]]
    result = suggest_experiment(report, report["experiment"], accepted, assumptions=assumptions)
    assert result["action"] == "keep"
    assert "both ways" in result["reason"]


def test_missing_experiment_preserves_accepted_evidence_and_invites_planning(report, accepted):
    result = suggest_experiment(report, None, accepted)
    assert result["action"] == "keep"
    assert result["before"] is None and result["after"] is None and not result["changes"]
    assert result["evidence"]["source_id"] == "S2"


def test_does_not_shorten_a_full_procedure_or_repeat_it(report, accepted):
    original = dict(report["experiment"], procedure="Compare " + "x" * 692)
    result = suggest_experiment(report, original, accepted)
    assert result["action"] == "keep"
    assert result["after"]["procedure"] == original["procedure"]


def test_requires_fact_and_valid_cap_for_explicit_edit(report, accepted):
    with pytest.raises(ValueError, match="valid effect"):
        suggest_experiment(report, report["experiment"], accepted, effect="comparison_workflow")
    with pytest.raises(ValueError, match="verified fact"):
        suggest_experiment(report, report["experiment"], accepted, effect="comparable_workflow", finding="  ")
    with pytest.raises(ValueError, match="whole-number"):
        suggest_experiment(report, report["experiment"], accepted, participant_limit=True)
