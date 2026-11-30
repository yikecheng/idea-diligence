"""Exercise capture and source-review bookkeeping without provider requests."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest

from idea_diligence.engine import load_demo_brief, run_analysis
from scripts import live_audit


def test_consent_and_credentials_are_required_before_writes() -> None:
    with TemporaryDirectory() as folder:
        audit_root = Path(folder) / "audit"
        with (
            patch.object(live_audit, "AUDIT_ROOT", audit_root),
            patch.dict(os.environ, {"OPENAI_API_KEY": "", "TAVILY_API_KEY": ""}),
            patch.object(live_audit, "run_analysis") as analysis,
        ):
            with pytest.raises(ValueError, match="allow-external"):
                live_audit.capture("catch-me-up", allow_external=False)
            with pytest.raises(ValueError, match="OPENAI_API_KEY, TAVILY_API_KEY"):
                live_audit.capture("catch-me-up", allow_external=True)
            assert not audit_root.exists()
            analysis.assert_not_called()


def test_readiness_reports_only_presence_and_never_calls_providers(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-readiness-openai")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    with patch.object(live_audit, "run_analysis") as analysis:
        check = live_audit.readiness("stage-cue-handoffs")
        analysis.assert_not_called()
    assert check["credentials_present"] == {"OPENAI_API_KEY": True, "TAVILY_API_KEY": False}
    assert check["credentials_verified"] is False and check["provider_requests_made"] == 0
    assert check["title"] == "Stage Cue Change Handoffs"
    assert "test-readiness-openai" not in json.dumps(check)


def test_capture_retains_partial_run_and_digest_bound_human_judgments() -> None:
    brief = load_demo_brief()
    report = run_analysis(brief)
    report.update(mode="live", status="partial", warnings=["Simulated search timeout for this test."])
    report["usage"].update(model_calls=2, search_calls=3, input_tokens=808, output_tokens=303,
                           estimated_model_cost_usd=0.00197)
    with TemporaryDirectory() as folder:
        with (
            patch.object(live_audit, "AUDIT_ROOT", Path(folder)),
            patch.dict(os.environ, {"OPENAI_API_KEY": "unit-model", "TAVILY_API_KEY": "unit-search"}),
            patch.object(live_audit, "run_analysis", return_value=report) as analysis,
        ):
            path = live_audit.capture("catch-me-up", allow_external=True)
            analysis.assert_called_once_with(brief, mode="live", allow_external=True)
        original = path.read_bytes()
        payload = json.loads(original)
        assert payload["report"]["warnings"] == report["warnings"]
        assert payload["provider_costs"]["model_cost_estimate_usd"] == 0.00197
        assert payload["provider_costs"]["tavily_cost_charged_usd"] is None
        assert b"unit-model" not in original and b"unit-search" not in original
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert "judgments are pending" in (path.parent / "review-queue.txt").read_text()
        assert live_audit.summary(path)["reviewed"] == 0
        primary_link = report["links"][0]
        review_args = {
            "assumption_id": primary_link["assumption_id"],
            "source_id": primary_link["source_id"],
            "reviewer": "QA",
        }
        with pytest.raises(ValueError, match="could not be inspected"):
            live_audit.record_review(path, **review_args, passage="unavailable",
                                     inference="warranted", note="Could not load URL.")
        original_review = live_audit.record_review(
            path, **review_args, passage="located", inference="warranted", note="Found the product capability."
        )
        corrected_review = live_audit.record_review(
            path, **review_args, passage="located", inference="not-warranted", note="Scope is narrower than claimed.",
            reviewer_type="ai-assisted",
        )
        assert path.read_bytes() == original
        assert original_review.is_file() and corrected_review.is_file()
        assert stat.S_IMODE(corrected_review.stat().st_mode) == 0o600
        stats = live_audit.summary(path)
        assert stats["reviewed"] == 1 and stats["passage_located"] == 1 and stats["inference_warranted"] == 0
        assert stats["by_reviewer_type"] == {"human": 0, "ai-assisted": 1}
        assert len(stats["remaining"]) == len(report["links"]) - 1
        receipt = live_audit.receipt(path)
        assert receipt["format"] == live_audit.RECEIPT_FORMAT
        assert receipt["usage"]["estimated_model_cost_usd"] == 0.00197
        assert receipt["warning_count"] == 1 and receipt["run_status"] == "partial"
        assert receipt["source_checks"]["inference_warranted"] == 0
        assert receipt["source_checks"]["by_reviewer_type"]["ai-assisted"] == 1
        receipt_text = json.dumps(receipt)
        assert "Simulated search timeout" not in receipt_text
        assert "Scope is narrower" not in receipt_text
        assert "https://" not in receipt_text
        assert "unit-model" not in receipt_text and "unit-search" not in receipt_text
