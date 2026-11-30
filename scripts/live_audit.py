"""Capture one real model-and-search run and record human source checks locally."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from idea_diligence.engine import DEFAULT_DEMO_SLUG, list_demo_cases, load_demo_brief, run_analysis
from idea_diligence.providers import OPENAI_BASE, ProviderConfig

AUDIT_ROOT = Path(__file__).resolve().parents[1] / ".local" / "live-audit"
CAPTURE_FORMAT = "idea-diligence-live-audit-v1"
PASSAGE_VERDICTS = ("located", "different", "unavailable")
INFERENCE_VERDICTS = ("warranted", "not-warranted", "unclear")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _private_write(path: Path, content: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(content)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    _private_write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _review_queue(result: dict[str, Any]) -> str:
    headings = [
        "Human review queue",
        "",
        "Review judgments are pending. Start by opening each original source.",
        "Check passage presence and whether the passage warrants this specific link independently.",
        "Record judgments through the review subcommand so the record includes the capture digest.",
        "",
    ]
    assumptions = {row["id"]: row for row in result["assumptions"]}
    sources = {row["id"]: row for row in result["sources"]}
    for link in result["links"]:
        assumption = assumptions[link["assumption_id"]]
        source = sources[link["source_id"]]
        headings.extend([
            f"{assumption['id']} / {source['id']} · {link['stance']}",
            "",
            f"Assumption: {assumption['statement']}",
            f"Original source: {source['url']}",
            f"Captured passage ({source['kind']}): {source['passage']}",
            f"Proposed interpretation: {link['reason']}",
            "",
        ])
    if not result["links"]:
        headings.append("The run returned no linked passages to review.")
    return "\n".join(headings) + "\n"


def capture(case: str, *, allow_external: bool) -> Path:
    """Send only the named public example brief through the production engine."""
    if not allow_external:
        raise ValueError("Pass --allow-external to send the selected public example to the configured providers.")

    config = ProviderConfig.from_env()
    if not config.ready:
        missing = []
        if not config.model_key:
            missing.append("OPENAI_API_KEY")
        if not config.search_key:
            missing.append("TAVILY_API_KEY")
        raise ValueError("Set the missing environment variables: " + ", ".join(missing) + ".")

    brief = load_demo_brief(case)
    started = _utc_now()
    AUDIT_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    bundle = Path(tempfile.mkdtemp(prefix=f"run-{started:%Y%m%dT%H%M%SZ}-", dir=AUDIT_ROOT))
    report = run_analysis(brief, mode="live", allow_external=True)
    usage = report["usage"]
    payload = {
        "format": CAPTURE_FORMAT,
        "started_at_utc": started.isoformat(),
        "finished_at_utc": _utc_now().isoformat(),
        "input": {"public_example": case, "material": "brief only"},
        "provider_costs": {
            "model_endpoint": "OpenAI" if config.base_url == OPENAI_BASE else "configured OpenAI-compatible endpoint",
            "model_calls_attempted": usage["model_calls"],
            "model_input_tokens_reported": usage["input_tokens"],
            "model_output_tokens_reported": usage["output_tokens"],
            "model_cost_estimate_usd": usage["estimated_model_cost_usd"],
            "model_cost_basis": "Standard uncached list rates for reported tokens when available.",
            "tavily_basic_searches_attempted": usage["search_calls"],
            "tavily_credits_reported": usage.get("tavily_credits_reported"),
            "tavily_responses_with_credit_usage": usage.get("tavily_credit_responses", 0),
            "tavily_cost_charged_usd": None,
        },
        "report": report,
    }
    path = bundle / "run.json"
    _write_json(path, payload)
    _private_write(bundle / "review-queue.txt", _review_queue(report))
    return path


def _load_capture(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("format") != CAPTURE_FORMAT:
        raise ValueError("Expected run.json created by the live audit command.")
    result = payload.get("report")
    if not isinstance(result, dict) or result.get("mode") != "live":
        raise ValueError("Expected a live-run capture.")
    return result, hashlib.sha256(raw).hexdigest()


def record_review(
    path: Path, *, assumption_id: str, source_id: str, passage: str,
    inference: str, reviewer: str, note: str,
) -> Path:
    """Attach one human judgment to the exact version of the captured report."""
    path = path.resolve()
    result, digest = _load_capture(path)
    link = next((link for link in result["links"]
                 if (link["assumption_id"], link["source_id"]) == (assumption_id, source_id)), None)
    if link is None:
        raise ValueError("That assumption and source pair does not appear in the capture.")
    if passage not in PASSAGE_VERDICTS or inference not in INFERENCE_VERDICTS:
        raise ValueError("Choose a valid passage and inference verdict.")
    if passage == "unavailable" and inference == "warranted":
        raise ValueError("A source that could not be inspected cannot verify the proposed inference.")
    reviewer, note = reviewer.strip(), note.strip()
    if not reviewer or not note:
        raise ValueError("Provide reviewer initials or name and a short reason for the verdicts.")
    reviewed_at = _utc_now()
    review = {
        "capture_sha256": digest,
        "reviewed_at_utc": reviewed_at.isoformat(),
        "assumption_id": assumption_id,
        "source_id": source_id,
        "proposed_stance": link["stance"],
        "reviewer": reviewer,
        "passage_verdict": passage,
        "inference_verdict": inference,
        "note": note,
    }
    output = path.parent / f"review-{reviewed_at:%Y%m%dT%H%M%S%fZ}.json"
    _write_json(output, review)
    return output


def summary(path: Path) -> dict[str, Any]:
    """Count reviewed links for this exact run and expose coverage independently of approval."""
    result, digest = _load_capture(path)
    pairs = {(row["assumption_id"], row["source_id"]) for row in result["links"]}
    latest = {}
    for candidate in sorted(path.parent.glob("review-*.json")):
        try:
            item = json.loads(candidate.read_text(encoding="utf-8"))
            pair = item["assumption_id"], item["source_id"]
            if item["capture_sha256"] == digest and pair in pairs:
                latest[pair] = item
        except (OSError, AttributeError, KeyError, TypeError, ValueError):
            continue
    return {
        "run_status": result["status"],
        "model_calls": result["usage"]["model_calls"],
        "search_calls": result["usage"]["search_calls"],
        "links": len(pairs),
        "reviewed": len(latest),
        "passage_located": sum(row.get("passage_verdict") == "located" for row in latest.values()),
        "inference_warranted": sum(row.get("inference_verdict") == "warranted" for row in latest.values()),
        "remaining": [" / ".join(pair) for pair in sorted(pairs - latest.keys())],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run", help="Send a checked-in public brief through the live engine.")
    run.add_argument("--case", default=DEFAULT_DEMO_SLUG, choices=[case["slug"] for case in list_demo_cases()])
    run.add_argument("--allow-external", action="store_true", help="Permit the provider requests and usage charges.")
    review = commands.add_parser("review", help="Record a human judgment after opening the original source.")
    review.add_argument("capture", type=Path)
    review.add_argument("assumption_id")
    review.add_argument("source_id")
    review.add_argument("--passage", required=True, choices=PASSAGE_VERDICTS)
    review.add_argument("--inference", required=True, choices=INFERENCE_VERDICTS)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--note", required=True)
    status = commands.add_parser("status", help="Summarize the captured run and manual review coverage.")
    status.add_argument("capture", type=Path)
    args = parser.parse_args()

    try:
        if args.action == "run":
            path = capture(args.case, allow_external=args.allow_external)
            stats = summary(path)
            print(f"Capture path {path}\nReview queue path {path.parent / 'review-queue.txt'}")
            print(json.dumps(stats, indent=2))
            return 0 if stats["run_status"] == "complete" else 1
        if args.action == "review":
            path = record_review(args.capture, assumption_id=args.assumption_id, source_id=args.source_id,
                                 passage=args.passage, inference=args.inference,
                                 reviewer=args.reviewer, note=args.note)
            print(f"Saved human review at {path}")
        else:
            print(json.dumps(summary(args.capture), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Live audit: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
