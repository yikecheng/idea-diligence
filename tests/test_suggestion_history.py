"""Run the evidence, decision, and audit paths through real SQLite."""

import pytest

from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.report import render_html, render_markdown
from idea_diligence.storage import (
    add_founder_evidence, append_research_round, list_experiment_suggestions, list_followup_experiments,
    load_research, load_workspace, resolve_experiment_suggestion, save_evidence_review, save_experiment_outcome, save_run,
)


@pytest.fixture
def saved(tmp_path):
    db = tmp_path / "audit.sqlite3"
    report = run_analysis(load_demo_brief("repro-triage"), mode="demo", demo_slug="repro-triage")
    return db, save_run(report, db), report


def test_dismissal_and_a_new_review_do_not_erase_suggestions(saved):
    db, run, report = saved
    save_evidence_review(run, "A2", "S2", "accept", path=db)
    [first] = list_experiment_suggestions(run, db)
    resolve_experiment_suggestion(run, first["id"], "dismiss", db)
    save_evidence_review(run, "A2", "S2", "accept", "Rechecked the page", db)
    latest, first = list_experiment_suggestions(run, db)
    assert latest["status"] == "proposed" and first["status"] == "dismissed"
    save_evidence_review(run, "A2", "S2", "exclude", "Context was too broad.", db)
    latest, first = list_experiment_suggestions(run, db)
    assert latest["status"] == "superseded"
    with pytest.raises(ValueError, match="no longer available"):
        resolve_experiment_suggestion(run, latest["id"], "apply", db)
    assert not list_followup_experiments(run, db)
    workspace = {**load_workspace(run, db), "suggestions": [latest, first], **load_research(run, db)}
    for output in (render_markdown(report, workspace), render_html(report, workspace)):
        assert "Evidence-based experiment suggestions" in output
        assert "Superseded" in output
        assert "A newer evidence review is available" in output
        assert "https://mybinder.readthedocs.io/en/latest/introduction.html" in output


def test_started_trial_invalidates_open_revision(saved):
    db, run, _ = saved
    save_evidence_review(run, "A2", "S2", "accept", path=db)
    save_experiment_outcome(run, "running", 2, 1, "First two trial notes.", path=db, provenance="simulated")
    save_experiment_outcome(run, "completed", 12, 8, "Completed synthetic session.", path=db, provenance="simulated")
    save_evidence_review(run, "A2", "S2", "accept", "Rechecked after the trial", db)
    later, first = list_experiment_suggestions(run, db)
    assert later["action"] == "keep"
    assert first["status"] == "superseded"
    assert "completed" in later["reason"]
    results = [event["detail"] for event in load_research(run, db)["activity"] if event["kind"] == "experiment_outcome"]
    assert [row["notes"] for row in results] == ["Completed synthetic session.", "First two trial notes."]
    assert results[0]["previous"]["participants"] == 2
    assert all(row["provenance"] == "simulated" for row in results)


def test_link_only_candidate_keeps_manual_passage_and_search_origin(saved):
    db, run, _ = saved
    url = "https://example.edu/queue/help"
    discovery = {
        "lead_checks": [], "candidates": [{"url": url, "fetch_status": "link_only",
                                          "provider": "Mwmbl", "passage": ""}],
        "fallback": {"triggered": True, "reason": "no_discussion_results", "attempts": []},
    }
    round_ = append_research_round(run, "office hours queue", [], db, discovery=discovery)
    with pytest.raises(ValueError, match="does not belong"):
        add_founder_evidence(run, "A2", "Help", url, "Checked passage.", "context", path=db,
                             discovery_ref=round_["id"] + 1)
    added = add_founder_evidence(run, "A2", "Help", url, "Checked passage.", "context", path=db,
                                 discovery_ref=round_["id"])
    origin = added["source"]["discovery_origin"]
    assert origin == {"search_round": round_["id"], "provider": "Mwmbl",
                      "fetch_status": "link_only", "passage_origin": "founder_checked"}
    [evidence_event, search_event] = load_research(run, db)["activity"]
    assert evidence_event["detail"]["discovery_origin"] == origin
    assert search_event["detail"]["round_id"] == origin["search_round"]
