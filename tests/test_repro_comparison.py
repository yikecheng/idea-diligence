import json
from pathlib import Path

from idea_diligence.engine import FIXTURE_DIR, load_demo_brief, run_analysis
from scripts.replay_comparison import _workspace_output


def test_completed_comparison_matches_inputs_and_preserves_original_test():
    spec = json.loads((FIXTURE_DIR / "repro_comparison_inputs.json").read_text())
    result_path = Path(__file__).resolve().parents[1] / "evidence" / "repro_comparison.json"
    result = json.loads(result_path.read_text())
    expected = {key: spec[key] for key in ("direct_ai", "competitor_report")}
    expected["idea_diligence"] = _workspace_output()
    assert {row["condition"]: row["content"] for row in result["outputs"]} == expected
    assert result["case"]["study_kind"] == "internal"
    assert result["case"]["top_uncertainty"] == spec["case"]["top_uncertainty"]
    assert result["founder_feedback"]["change"] == "changed"

    slug = "repro-triage"
    report = run_analysis(load_demo_brief(slug), "demo", demo_slug=slug)
    assert report["experiment"]["count_rule"] == {"minimum_observations": 12, "minimum_qualifying": 8}
    assert report["comparison_followup"]["count_rule"] == {"minimum_observations": 6, "minimum_qualifying": 4}
    assert report["comparison_followup"]["assumption_id"] == report["experiment"]["assumption_id"]
