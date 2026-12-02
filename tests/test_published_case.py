"""Validate the public-safe Binder record and its read-only UI."""

import json

import pytest
from streamlit.testing.v1 import AppTest

from idea_diligence import published_case
from scripts.verify_published_case import replay_decision


def test_historical_record_and_current_replay():
    record = published_case.load_published_case()
    assert record["provenance"]["kind"] == "curated_browser_rehearsal"
    assert record["decision"]["participant_observations"] == 0
    assert record["decision"]["experiment_outcome"] is None
    assert record["history"]["hosted_browser_check"]["original_and_followup_visible"]
    checks = replay_decision(record)
    assert all(checks.values()), checks


def test_tampered_record_is_rejected(monkeypatch, tmp_path):
    changed = published_case.load_published_case()
    changed["evidence"]["passage"] = "Replaced quotation"
    path = tmp_path / "case.json"
    path.write_text(json.dumps(changed), encoding="utf-8")
    monkeypatch.setattr(published_case, "CASE_PATH", path)
    with pytest.raises(ValueError, match="recorded digests"):
        published_case.load_published_case()


def test_case_view_exposes_evidence_plans_history_and_download_without_writing(monkeypatch, tmp_path):
    db = tmp_path / "unused.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(db))
    view = AppTest.from_string(
        "from idea_diligence.published_case import show_published_case\nshow_published_case()"
    ).run()
    assert not view.exception
    content = "\n".join(item.proto.body for item in view.get("html"))
    assert '<h1 class="id-archive-title">Research Reproduction Triage</h1>' in content
    assert "No participants or experiment outcomes were recorded" in content
    assert "A Binder repository can be built by a BinderHub" in content
    assert "Give both conditions the shareable environment when available" in content
    assert "Decision threshold preserved" in content
    assert "at least 8 of 12" in content
    assert [item.label for item in view.expander] == [
        "Compare complete plans and decision rules", "Inspect the run history",
    ]
    assert view.get("download_button")[0].proto.label == "Download published case (JSON)"
    assert not view.button and not view.text_area and not db.exists()
