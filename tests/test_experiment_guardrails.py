"""Synthetic evidence and protocol regressions outside the curated demo."""

import copy

import pytest

from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.experiment_suggestions import suggest_experiment
from idea_diligence.storage import (
    add_founder_evidence,
    list_experiment_suggestions,
    list_followup_experiments,
    load_workspace,
    save_evidence_review,
    save_run,
)


@pytest.fixture
def workspace():
    report = {
        "assumptions": [
            {"id": "A1", "category": "desirability", "status": "open",
             "statement": "Local family bakers will adopt a checklist that avoids missing custom-order details."},
            {"id": "A2", "category": "defensibility", "status": "open",
             "statement": "Adding photos to a custom-order form differentiates this checklist."},
        ],
        "sources": [
            {"id": "S1", "kind": "page_excerpt", "title": "Baking-order software",
             "url": "https://example.org/baking-orders",
             "passage": "Corporate chains can attach images to a wholesale order."},
        ],
        "links": [{"assumption_id": "A2", "source_id": "S1", "stance": "challenges"}],
    }
    plan = {
        "title": "Compare independent bakers’ order review",
        "assumption_id": "A1",
        "procedure": "Compare the checklist against the current workflow using the same orders in both conditions.",
        "metric": "Correct identifications of missing order details",
        "threshold": "At least 8 of 12 bakers identify all missing information.",
        "time": "One week",
        "cost": "$0",
    }
    review = {"assumption_id": "A2", "source_id": "S1", "verdict": "accept"}
    return report, plan, review


@pytest.mark.parametrize("evidence_fit", ["different_context", "unrelated"])
def test_real_words_in_the_wrong_context_do_not_change_the_test(workspace, evidence_fit):
    report, plan, review = workspace
    before = copy.deepcopy(report)
    result = suggest_experiment(
        report, plan, review, effect="comparable_workflow",
        finding="Enterprise wholesale forms accept photos.", evidence_fit=evidence_fit,
    )
    assert result["action"] == "keep"
    assert result["reason_code"] == "evidence_out_of_scope"
    assert result["evidence"]["fit"] == evidence_fit
    assert result["after"] == result["before"] == plan and not result["changes"]
    assert report == before


@pytest.mark.parametrize("kind", ["founder_supplied", "page_excerpt"])
def test_default_confirmation_cannot_change_the_plan_without_scope(workspace, kind):
    report, plan, review = workspace
    report["mode"] = "demo" if kind == "founder_supplied" else "live"
    if kind == "founder_supplied":
        report["demo_slug"] = "repro-triage"
        report["links"][0].update(stance="context", proposed_stance="challenges")
    report["sources"][0]["kind"] = kind

    result = suggest_experiment(report, plan, review)

    assert result["action"] == "keep"
    assert result["reason_code"] == "evidence_fit_needed"
    assert result["after"] == plan and not result["changes"]
    assert result["evidence"]["fit"] == "unassessed"


def test_directional_source_can_propose_when_reviewer_confirms_scope(workspace):
    report, plan, review = workspace
    report["mode"] = "live"
    report["sources"][0]["passage"] = "Independent bakeries can attach customer photos to a custom order."
    result = suggest_experiment(report, plan, review, evidence_fit="same_context")
    assert result["action"] == "refine"
    assert result["reason_code"] == "useful_detail"
    assert [row["field"] for row in result["changes"]] == ["procedure"]
    assert result["after"]["threshold"] == plan["threshold"]


def test_existing_acceptance_can_be_scoped_and_reassessed(tmp_path):
    db = tmp_path / "acceptance.sqlite3"
    report = run_analysis(load_demo_brief("repro-triage"), demo_slug="repro-triage")
    run_id = save_run(report, db)
    attached = add_founder_evidence(
        run_id, "A2", "Synthetic research workspace", "https://example.org/research-workspace",
        "You can share a link to the research coding environment for an existing project.",
        stance="challenges", path=db,
    )
    sid = attached["source"]["id"]

    save_evidence_review(run_id, "A2", sid, "accept", path=db)
    [unassessed] = list_experiment_suggestions(run_id, db)
    [review] = load_workspace(run_id, db)["reviews"]
    assert review["verdict"] == "accept"
    assert unassessed["reason_code"] == "evidence_fit_needed" and unassessed["status"] == "kept"

    save_evidence_review(run_id, "A2", sid, "accept", path=db, evidence_fit="same_context")
    latest, previous = list_experiment_suggestions(run_id, db)
    [review] = load_workspace(run_id, db)["reviews"]
    assert review["evidence_fit"] == "same_context"
    assert latest["status"] == "proposed" and latest["action"] == "refine"
    assert previous == unassessed
    assert not list_followup_experiments(run_id, db)


def test_vendor_capability_is_not_adoption_evidence(workspace):
    report, plan, review = workspace
    report["links"][0].update(assumption_id="A1", stance="supports")
    result = suggest_experiment(report, plan, {**review, "assumption_id": "A1"}, evidence_fit="same_context")
    assert result["action"] == "keep"
    assert result["reason_code"] == "insufficient_evidence"
    assert "background" in result["reason"]


@pytest.mark.parametrize("conflicting_id", ["A1", "A2"])
def test_a_directed_comparison_edit_waits_for_conflicting_accepted_evidence(workspace, conflicting_id):
    report, plan, review = workspace
    ranked = [
        {**item, "reviewed_status": "mixed"} if item["id"] == conflicting_id else item
        for item in report["assumptions"]
    ]
    result = suggest_experiment(
        report, plan, review, effect="comparable_workflow", evidence_fit="same_context",
        finding="The current tool accepts order photos.", assumptions=ranked,
    )
    assert result["action"] == "keep"
    assert result["reason_code"] == "conflicting_evidence"
    assert result["after"] == plan and not result["changes"]


def test_already_covered_detail_differs_from_insufficient_evidence(workspace):
    report, plan, review = workspace
    options = {"effect": "measurement_detail", "finding": "Order photos may be separate attachments.",
               "evidence_fit": "same_context"}
    first = suggest_experiment(report, plan, review, **options)
    assert first["action"] == "refine"
    result = suggest_experiment(report, first["after"], review, **options)
    context = suggest_experiment(report, first["after"], review, effect="context")
    assert result["action"] == context["action"] == "keep"
    assert result["reason_code"] == "plan_already_answers"
    assert context["reason_code"] == "insufficient_evidence"
    assert result["after"]["threshold"] == plan["threshold"]


def test_check_people_named_in_threshold_even_when_procedure_omits_count(workspace):
    report, plan, review = workspace
    result = suggest_experiment(
        report, {**plan, "threshold": "At least eight of twelve participants correctly review the order."},
        review, effect="measurement_detail", finding="Order photos may be separate attachments.", participant_limit=2,
    )
    assert result["action"] == "keep"
    assert result["reason_code"] == "recruitment_limit"
    assert "12 people and your limit is 2" in result["reason"]


@pytest.mark.parametrize("threshold", ["At least 4 of 5 matched task pairs qualify.",
                                      "At least 4 of 5 trials per participant qualify."])
def test_repeated_task_pairs_are_not_treated_as_unique_people(workspace, threshold):
    report, plan, review = workspace
    existing = {
        **plan, "procedure": "Compare both workflows on five orders with two participants.",
        "threshold": threshold,
        "count_rule": {"minimum_observations": 5, "minimum_qualifying": 4},
    }
    result = suggest_experiment(
        report, existing, review, effect="measurement_detail",
        finding="Order photos may be separate attachments.", participant_limit=2,
    )
    assert result["action"] == "refine"
    assert result["after"]["count_rule"] == existing["count_rule"]
    assert [item["field"] for item in result["changes"]] == ["procedure"]


def test_do_not_append_a_control_to_a_plan_that_has_none(workspace):
    report, plan, review = workspace
    result = suggest_experiment(
        report, {**plan, "procedure": "Ask volunteers what they like about the new checklist."},
        review, effect="comparable_workflow", finding="The current tool accepts order photos.",
    )
    assert result["action"] == "keep"
    assert result["reason_code"] == "plan_needs_manual_edit"
    assert "comparison condition" in result["reason"]


def test_started_trial_always_preserves_its_protocol(workspace):
    report, plan, review = workspace
    result = suggest_experiment(
        report, plan, review, effect="measurement_detail", finding="Order photos may be separate attachments.",
        evidence_fit="same_context", plan_status="completed",
    )
    assert result["action"] == "keep"
    assert result["reason_code"] == "trial_started"
    assert result["after"] == plan


def test_evidence_fit_is_a_closed_set(workspace):
    report, plan, review = workspace
    with pytest.raises(ValueError, match="how closely"):
        suggest_experiment(report, plan, review, evidence_fit="maybe")
