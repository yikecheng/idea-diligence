"""Keep example counts and founder-reported results identifiable across the workspace."""

import json
import sqlite3
from contextlib import closing

import pytest

from idea_diligence.decision import clean_count_rule, count_rule_text, outcome_assessment
from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.report import render_html, render_markdown
from idea_diligence.storage import (
    list_followup_experiments,
    load_research,
    load_run,
    load_workspace,
    save_evidence_review,
    save_experiment_outcome,
    save_followup_experiment,
    save_followup_outcome,
    save_run,
)


def test_legacy_sqlite_outcome_and_followup_json_default_to_unlabelled(tmp_path):
    path = tmp_path / "existing.sqlite3"
    report = run_analysis(load_demo_brief(), "demo")
    plan = report["experiment"]
    legacy = {"assumption_id": plan["assumption_id"], "status": "completed", "participants": 8,
              "qualifying": 4, "notes": "Existing result", "decision": "continue", "updated_at": "ts"}
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE runs (id INTEGER PRIMARY KEY, created_at TEXT, title TEXT, mode TEXT, report TEXT);
            CREATE TABLE experiment_outcomes (
                run_id INTEGER PRIMARY KEY, assumption_id TEXT, status TEXT, participants INTEGER,
                qualifying INTEGER, notes TEXT, decision TEXT, updated_at TEXT
            );
            CREATE TABLE followup_experiments (id INTEGER PRIMARY KEY, run_id INTEGER, created_at TEXT,
                                               plan TEXT, outcome TEXT, UNIQUE (run_id, plan));
        """)
        db.execute("INSERT INTO runs VALUES (1, 'ts', 'Audio brief', 'demo', ?)", (json.dumps(report),))
        db.execute("INSERT INTO experiment_outcomes VALUES (1, ?, ?, ?, ?, ?, ?, ?)", tuple(legacy.values()))
        db.execute("INSERT INTO followup_experiments VALUES (2, 1, 'ts', ?, ?)",
                   (json.dumps(plan), json.dumps(legacy)))

    assert load_workspace(1, path)["outcome"] == {**legacy, "provenance": None}
    assert list_followup_experiments(1, path)[0]["outcome"]["provenance"] is None
    assert "Provenance not recorded" in render_markdown(report, load_workspace(1, path))
    assert load_run(1, path) == report


def test_memos_label_results_and_record_review_and_decision_history(tmp_path):
    path = tmp_path / "runs.sqlite3"
    report = run_analysis(load_demo_brief(), "demo")
    run_id = save_run(report, path)
    first_link = report["links"][0]
    save_evidence_review(run_id, first_link["assumption_id"], first_link["source_id"], "accept", path=path)
    save_experiment_outcome(run_id, "completed", 8, 5, decision="continue", path=path, provenance="simulated")
    plan = {**report["experiment"], "title": "Repeat pilot", "count_rule": {"minimum_observations": 8, "minimum_qualifying": 4}}
    planned = save_followup_experiment(run_id, plan, path)
    recorded = save_followup_outcome(run_id, planned["id"], "completed", 8, 3, decision="revise", path=path,
                                      provenance="observed")
    assert recorded["provenance"] == "observed"
    workspace = {**load_workspace(run_id, path), "followups": list_followup_experiments(run_id, path),
                 **load_research(run_id, path)}
    expected_summary = "Recorded outcomes · Observed in a real test · Simulated example"
    for memo in (render_markdown(report, workspace), render_html(report, workspace)):
        assert expected_summary in memo
        assert "Simulated example · Completed · 5 of 8 met the metric" in memo
        assert "Observed in a real test · Completed · 3 of 8 met the metric" in memo
        assert "Did not meet the count threshold · 3 qualifying, 4 required" in memo
        assert "At least 4 qualifying outcomes after at least 8 total observations" in memo
        assert "Source and decision audit" in memo
        assert "Source review · Accepted" in memo
    assert load_run(run_id, path) == report
    with pytest.raises(ValueError, match="Observed in a real test"):
        save_experiment_outcome(run_id, "completed", 8, 4, path=path, provenance="verified")


def test_counts_only_compare_to_an_explicit_fixed_rule():
    count_rule = {"minimum_observations": 8, "minimum_qualifying": 4}
    plan = {"threshold": "Founder-defined text", "count_rule": clean_count_rule(count_rule)}
    completed = {"status": "completed", "participants": 8, "qualifying": 4}
    assert outcome_assessment({"threshold": "4 of 8"}, completed) is None
    assert count_rule_text(plan) == "At least 4 qualifying outcomes after at least 8 total observations."
    assert outcome_assessment(plan, completed).startswith("Met the count threshold")
    assert outcome_assessment(plan, {**completed, "participants": 7}).startswith("Insufficient observations")
    assert outcome_assessment(plan, {**completed, "status": "running"}) is None
    with pytest.raises(ValueError, match="cannot exceed"):
        clean_count_rule({**count_rule, "minimum_qualifying": 9})
