import json
import sqlite3

import pytest
from streamlit.testing.v1 import AppTest

from idea_diligence import evaluation_ui
from idea_diligence.evaluation import (
    CASE_FIELDS,
    LABELS,
    RUBRIC,
    RUBRICS,
    RUBRIC_VERSION,
    attach_outputs,
    create_case,
    feedback_status,
    get_blind_packet,
    get_case,
    list_cases,
    record_founder_feedback,
    record_review,
    reveal_review,
    submitted_reviews,
)
from idea_diligence.storage import recent_runs


FIELDS = {
    "title": "Library Room Alerts",
    "brief": "Let students opt in to alerts for an open group study room.",
    "known_alternatives": "Campus library booking website",
    "known_assumptions": "Students need shorter waits.",
    "top_uncertainty": "Do alerts arrive early enough to book an available room?",
    "planned_test": "Interview six regular library visitors.",
    "budget": "Ten minutes and up to four public pages per condition",
    "source_scope": "Public library websites and campus discussion pages available on the same date",
}
PROVENANCE = "Synthetic case, rubric scores, and role-play feedback used solely to test the evaluation workflow."
ACTION = {
    "change": "changed",
    "next_action": "Manually send ten alerts and record how many recipients book the offered room within two minutes.",
    "change_reason": "Interviews would identify frustration. Observed bookings address the biggest uncertainty about alert timing.",
}
OUTPUTS = {
    "direct_ai": "Ask students whether they struggle to get a slot.",
    "competitor_report": "The library website already shows a calendar of room availability.",
    "idea_diligence": "Check how often an available room turns into a booking and who can access that data.",
}


def _ratings(score, rubric=RUBRIC):
    return {label: dict.fromkeys(rubric, score) for label in LABELS}


def _novelty():
    return {label: {"competitor": "", "risk": ""} for label in LABELS}


def test_freezes_context_and_distinct_condition_outputs_on_existing_database(tmp_path):
    path = tmp_path / "runs.sqlite3"
    assert recent_runs(path) == []
    with pytest.raises(ValueError, match="research budget"):
        create_case({**FIELDS, "budget": " "}, path, provenance=PROVENANCE)
    with pytest.raises(ValueError, match="biggest uncertainty"):
        create_case({**FIELDS, "top_uncertainty": " "}, path, provenance=PROVENANCE)
    with pytest.raises(ValueError, match="test planned"):
        create_case({**FIELDS, "planned_test": " "}, path, provenance=PROVENANCE)
    with pytest.raises(ValueError, match="study provenance"):
        create_case(FIELDS, path)
    with pytest.raises(ValueError, match="study type"):
        create_case(FIELDS, path, study_kind="unrecorded", provenance=PROVENANCE)
    assert list_cases(path) == []

    case_id = create_case(FIELDS, path, study_kind="simulated", provenance=PROVENANCE)
    assert get_case(case_id, path)["known_assumptions"] == FIELDS["known_assumptions"]
    assert get_case(case_id, path)["top_uncertainty"] == FIELDS["top_uncertainty"]
    assert get_blind_packet(case_id, path) == {}
    with pytest.raises(ValueError, match="three frozen outputs"):
        record_review(case_id, "Reviewer", _ratings(1), {}, path)
    with pytest.raises(ValueError, match="each comparison condition"):
        attach_outputs(case_id, {"direct_ai": "Only one output"}, path)
    with pytest.raises(ValueError, match="distinct"):
        attach_outputs(case_id, dict.fromkeys(OUTPUTS, "Repeated output"), path)
    assert get_case(case_id, path)["packet_ready_at"] is None

    attach_outputs(case_id, OUTPUTS, path)
    packet = get_blind_packet(case_id, path)
    assert tuple(packet) == LABELS
    assert set(packet.values()) == set(OUTPUTS.values())
    with pytest.raises(ValueError, match="still awaiting outputs"):
        attach_outputs(case_id, {key: value + " Updated." for key, value in OUTPUTS.items()}, path)
    assert get_blind_packet(case_id, path) == packet
    assert recent_runs(path) == []


def test_condition_reveal_waits_for_all_human_inputs(tmp_path):
    path = tmp_path / "study.sqlite3"
    case_id = create_case(FIELDS, path, required_reviews=2, study_kind="simulated", provenance=PROVENANCE)
    attach_outputs(case_id, OUTPUTS, path)
    ratings = _ratings(1)
    del ratings["B"]["new_risk"]
    with pytest.raises(ValueError, match="every rubric item"):
        record_review(case_id, "Reader 1", ratings, {}, path)
    with pytest.raises(ValueError, match="every rubric item"):
        record_review(case_id, "Reader 1", _ratings(1, RUBRICS[1]), {}, path)
    with pytest.raises(ValueError, match="0, 1, or 2"):
        record_review(case_id, "Reader 1", _ratings(True), {}, path)
    assert submitted_reviews(case_id, path) == []

    first_review = record_review(case_id, "Reader 1", _ratings(1), {"A": "Verify booking conversion."}, path)
    assert reveal_review(case_id, first_review, path) is None
    with pytest.raises(ValueError, match="already submitted"):
        record_review(case_id, "reader 1", _ratings(0), {}, path)
    with pytest.raises(ValueError, match="naming the overlooked risk"):
        record_review(case_id, "Reader 2", _ratings(2), {}, path)
    ratings = _ratings(1)
    ratings["A"]["resolves_uncertainty"] = 2
    with pytest.raises(ValueError, match="answer the original question"):
        record_review(case_id, "Reader 2", ratings, {}, path)
    notes = dict.fromkeys(LABELS, "Verify the booking conversion mentioned in the public library reports.")
    second_review = record_review(case_id, "Reader 2", _ratings(2), notes, path)
    assert reveal_review(case_id, second_review, path) is None
    assert feedback_status(case_id, path) == {
        "required_reviews": 2, "review_count": 2, "founder_recorded": 0, "can_reveal": False,
    }

    novelty = _novelty()
    novelty["A"]["risk"] = "Calendar data access was outside my original plan."
    with pytest.raises(ValueError, match="whether your plan changed"):
        record_founder_feedback(case_id, "C", novelty, path)
    with pytest.raises(ValueError, match="your next test or action"):
        record_founder_feedback(case_id, "C", novelty, path, **{**ACTION, "next_action": " "})
    with pytest.raises(ValueError, match="why your plan changed or stayed the same"):
        record_founder_feedback(case_id, "C", novelty, path, **{**ACTION, "change_reason": " "})
    with pytest.raises(ValueError, match="new action or keep the frozen plan"):
        record_founder_feedback(case_id, "C", novelty, path, **{**ACTION, "next_action": FIELDS["planned_test"].upper()})
    assert reveal_review(case_id, first_review, path) is None
    record_founder_feedback(case_id, "C", novelty, path, **ACTION)
    assert feedback_status(case_id, path)["can_reveal"]
    first = reveal_review(case_id, first_review, path)
    second = reveal_review(case_id, second_review, path)
    assert first["case"]["budget"] == FIELDS["budget"]
    assert first["review"]["rubric_version"] == RUBRIC_VERSION
    assert first["case"]["study_kind"] == "simulated"
    assert first["case"]["provenance"] == PROVENANCE
    assert first["case"]["top_uncertainty"] == FIELDS["top_uncertainty"]
    assert first["case"]["planned_test"] == FIELDS["planned_test"]
    assert first["outputs"][0]["reviewer_note"] == "Verify booking conversion."
    assert {o["condition"]: o["content"] for o in first["outputs"]} == OUTPUTS
    assert [o["experiment_design_score"] for o in first["outputs"]] == [5, 5, 5]
    assert [o["experiment_design_score"] for o in second["outputs"]] == [10, 10, 10]
    assert [o["scores"]["resolves_uncertainty"] for o in second["outputs"]] == [2, 2, 2]
    assert "resolves_uncertainty" not in second["experiment_criteria"]
    assert first["founder_feedback"]["preference"] == "C"
    assert first["founder_feedback"]["novelty"][0]["risk"] == novelty["A"]["risk"]
    assert {key: first["founder_feedback"][key] for key in ACTION} == ACTION
    assert "Observed outcomes require" in json.dumps(first)
    other_case = create_case(FIELDS, path, provenance=PROVENANCE)
    assert reveal_review(other_case, first_review, path) is None
    with pytest.raises(ValueError, match="already recorded"):
        record_founder_feedback(case_id, "tie", _novelty(), path, **ACTION)
    with pytest.raises(ValueError, match="registered number"):
        record_review(case_id, "Reader 3", _ratings(0), {}, path)


def test_legacy_case_keeps_original_combined_baseline_and_v1_results(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    historical_beliefs = "People wait too long. Run six interviews."
    with sqlite3.connect(path) as connection:
        connection.executescript("""CREATE TABLE evaluation_cases (
            id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, title TEXT NOT NULL, brief TEXT NOT NULL,
            known_alternatives TEXT NOT NULL, known_assumptions TEXT NOT NULL, budget TEXT NOT NULL,
            source_scope TEXT NOT NULL, required_reviews INTEGER NOT NULL, packet_ready_at TEXT
        );""")
        connection.execute(
            "INSERT INTO evaluation_cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, NULL)",
            (1, "2026-11-18T17:15:00+00:00", FIELDS["title"], FIELDS["brief"], FIELDS["known_alternatives"],
             historical_beliefs, FIELDS["budget"], FIELDS["source_scope"]),
        )
    attach_outputs(1, OUTPUTS, path)
    recorded = record_review(1, "Historical reader", _ratings(1, RUBRICS[1]), {}, path)
    record_founder_feedback(1, "tie", _novelty(), path)
    result = reveal_review(1, recorded, path)
    assert result["case"]["known_assumptions"] == historical_beliefs
    assert result["case"]["study_kind"] == "unrecorded"
    assert result["case"]["top_uncertainty"] is None
    assert result["case"]["planned_test"] is None
    assert result["review"]["rubric_version"] == 1
    assert "resolves_uncertainty" not in result["rubric"]
    assert result["founder_feedback"]["change"] is None


def test_unchanged_decision_reuses_the_frozen_action(tmp_path):
    path = tmp_path / "study.sqlite3"
    case_id = create_case(FIELDS, path, study_kind="internal", provenance=PROVENANCE)
    attach_outputs(case_id, OUTPUTS, path)
    rationale = "No output explained how to reach the students who missed the room alerts."
    record_founder_feedback(case_id, "tie", _novelty(), path, change="unchanged", change_reason=rationale)
    review = record_review(case_id, "Internal scorer", _ratings(0), {}, path)
    response = reveal_review(case_id, review, path)["founder_feedback"]
    assert response["next_action"] == FIELDS["planned_test"]
    assert response["change"] == "unchanged"
    assert response["change_reason"] == rationale


def test_streamlit_setup_scoring_and_founder_feedback(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(tmp_path / "evaluation.sqlite3"))
    entry_point = "from idea_diligence.evaluation_ui import show_evaluation\nshow_evaluation()"
    app = AppTest.from_string(entry_point, default_timeout=20)
    app.run()
    assert not app.exception
    app.text_input[0].set_value(FIELDS["title"])
    expected = {label: FIELDS[name] for name, (label, _) in CASE_FIELDS.items()}
    expected["Study provenance"] = PROVENANCE
    for field in app.text_area:
        field.set_value(expected[field.label])
    next(field for field in app.selectbox if field.label == "Study type").set_value("simulated")
    app.button[0].click().run()
    assert not app.exception
    assert app.subheader[0].value == "Prepare the review packet"

    outputs = [field for field in app.text_area if field.key and field.key.startswith("evaluation_output_")]
    for field, value in zip(outputs, OUTPUTS.values()):
        field.set_value(value)
    next(button for button in app.button if button.label == "Freeze and shuffle outputs").click().run()
    assert not app.exception
    assert "condition labels unlock" in app.info[0].value
    assert not app.table
    assert FIELDS["top_uncertainty"] in [item.value for item in app.text]

    app = AppTest.from_string(entry_point, default_timeout=20).run()
    next(field for field in app.text_input if field.label == "Reviewer alias").set_value("Independent reviewer")
    next(button for button in app.button if button.label == "Submit all three ratings").click().run()
    assert "0, 1, or 2" in app.error[0].value
    for field in app.selectbox:
        if field.key and field.key.startswith("evaluation_score_"):
            field.set_value(1)
    next(button for button in app.button if button.label == "Submit all three ratings").click().run()
    assert not app.exception
    assert not app.table

    app = AppTest.from_string(entry_point, default_timeout=20).run()
    app.radio[0].set_value("A")
    app.radio[1].set_value("changed")
    next(field for field in app.text_area if field.label.startswith("New test or next action")).set_value(ACTION["next_action"])
    next(field for field in app.text_area if field.label.startswith("Why did you")).set_value(ACTION["change_reason"])
    next(button for button in app.button if button.label == "Submit proxy feedback").click().run()
    assert not app.exception
    assert len(app.table) == 4
    assert set(app.table[0].value["Condition"]) == {"Standard AI prompt", "Static competitor report", "Idea Diligence"}
    assert set(app.table[0].value["Answers original question / 2"]) == {1}
    assert ACTION["next_action"] in [item.value for item in app.text]
    assert "Proxy preference" in [item.value.replace("**", "") for item in app.markdown]


def test_packaged_internal_comparison_renders_without_importing_cases(monkeypatch, tmp_path):
    sample_db = tmp_path / "sample.sqlite3"
    case_id = create_case(FIELDS, sample_db, study_kind="internal", provenance=PROVENANCE)
    attach_outputs(case_id, OUTPUTS, sample_db)
    review = record_review(case_id, "Desk reviewer", _ratings(1), {}, sample_db)
    record_founder_feedback(case_id, "tie", _novelty(), sample_db, **ACTION)
    sample_path = tmp_path / "repro_comparison.json"
    sample_path.write_text(json.dumps(reveal_review(case_id, review, sample_db)), encoding="utf-8")
    monkeypatch.setattr(evaluation_ui, "COMPARISON_SAMPLE", sample_path)
    user_database = tmp_path / "user.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(user_database))

    entry_point = "from idea_diligence.evaluation_ui import show_evaluation\nshow_evaluation()"
    app = AppTest.from_string(entry_point, default_timeout=20).run()
    assert not app.table
    app.toggle[0].set_value(True).run()
    assert not app.exception
    assert len(app.table) == 4
    assert "Internal desk comparison" in [caption.value for caption in app.caption]
    assert list_cases(user_database) == []
