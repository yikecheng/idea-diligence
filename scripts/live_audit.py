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

from idea_diligence.engine import (
    DEFAULT_DEMO_SLUG, MAX_SEARCH_CALLS, RUN_SECONDS, list_demo_cases, load_demo_brief, run_analysis,
)
from idea_diligence.providers import DEFAULT_MODEL, OPENAI_BASE, ProviderConfig

PROJECT_ROOT = Path(__file__).resolve().parents[1]
AUDIT_ROOT = PROJECT_ROOT / ".local" / "live-audit"
AUDIT_BRIEFS = {"stage-cue-handoffs": PROJECT_ROOT / "fixtures" / "live_audit_briefs" / "stage-cue-handoffs.json"}
CAPTURE_FORMAT = "idea-diligence-live-audit-v1"
RECEIPT_FORMAT = "idea-diligence-provider-receipt-v1"
PASSAGE_VERDICTS = ("located", "different", "unavailable")
INFERENCE_VERDICTS = ("warranted", "not-warranted", "unclear")
REVIEW_TYPES = ("human", "ai-assisted")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _private_write(path: Path, content: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(content)


def _write_json(path: Path, value: dict[str, Any]) -> None:
    _private_write(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _case_slugs() -> list[str]:
    return [*AUDIT_BRIEFS, *(case["slug"] for case in list_demo_cases())]


def _load_public_brief(case: str) -> dict[str, str]:
    if case in AUDIT_BRIEFS:
        return json.loads(AUDIT_BRIEFS[case].read_text(encoding="utf-8"))
    return load_demo_brief(case)


def readiness(case: str) -> dict[str, Any]:
    """Check the public fixture and variable presence without contacting providers."""
    brief = _load_public_brief(case)
    config = ProviderConfig.from_env()
    return {
        "case": case,
        "title": brief["title"],
        "credentials_present": {"OPENAI_API_KEY": bool(config.model_key), "TAVILY_API_KEY": bool(config.search_key)},
        "credentials_verified": False,
        "provider_requests_made": 0,
        "budget": {"model_calls": 2, "search_calls": MAX_SEARCH_CALLS, "seconds": RUN_SECONDS},
    }


def _review_queue(result: dict[str, Any]) -> str:
    headings = [
        "Source review queue",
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

    brief = _load_public_brief(case)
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
    return payload, hashlib.sha256(raw).hexdigest()


def record_review(
    path: Path, *, assumption_id: str, source_id: str, passage: str,
    inference: str, reviewer: str, note: str, reviewer_type: str = "human",
) -> Path:
    """Attach one attributed source check to the exact captured report."""
    path = path.resolve()
    payload, digest = _load_capture(path)
    result = payload["report"]
    link = next((link for link in result["links"]
                 if (link["assumption_id"], link["source_id"]) == (assumption_id, source_id)), None)
    if link is None:
        raise ValueError("That assumption and source pair does not appear in the capture.")
    if passage not in PASSAGE_VERDICTS or inference not in INFERENCE_VERDICTS:
        raise ValueError("Choose a valid passage and inference verdict.")
    if reviewer_type not in REVIEW_TYPES:
        raise ValueError("Choose human or ai-assisted source review.")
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
        "reviewer_type": reviewer_type,
        "passage_verdict": passage,
        "inference_verdict": inference,
        "note": note,
    }
    output = path.parent / f"review-{reviewed_at:%Y%m%dT%H%M%S%fZ}.json"
    _write_json(output, review)
    return output


def _review_counts(path: Path, result: dict[str, Any], digest: str) -> dict[str, Any]:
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
        "links": len(pairs),
        "reviewed": len(latest),
        "passage_located": sum(row.get("passage_verdict") == "located" for row in latest.values()),
        "inference_warranted": sum(row.get("inference_verdict") == "warranted" for row in latest.values()),
        "by_reviewer_type": {
            kind: sum(row.get("reviewer_type", "human") == kind for row in latest.values())
            for kind in REVIEW_TYPES
        },
        "remaining": [" / ".join(pair) for pair in sorted(pairs - latest.keys())],
    }


def summary(path: Path) -> dict[str, Any]:
    """Count reviews on the exact capture independently of approval."""
    payload, digest = _load_capture(path)
    result = payload["report"]
    return {"run_status": result["status"], "model_calls": result["usage"]["model_calls"],
            "search_calls": result["usage"]["search_calls"], **_review_counts(path, result, digest)}


def _numeric_fields(values: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    fields = {}
    for key in keys:
        value = values.get(key)
        fields[key] = value if type(value) in (int, float) and 0 <= value <= 10**12 else None
    return fields


def receipt(path: Path) -> dict[str, Any]:
    """Export provider metrics and check counts without free text or credentials."""
    payload, digest = _load_capture(path)
    report = payload["report"]
    usage = report["usage"]
    costs = payload["provider_costs"]
    slug = payload["input"]["public_example"]
    model = usage.get("model")
    endpoint = costs.get("model_endpoint")
    stages = ("Plan", "Search", "Check evidence", "Next experiment")
    reviews = _review_counts(path, report, digest)
    reviews.pop("remaining")
    return {
        "format": RECEIPT_FORMAT, "capture_sha256": digest,
        "public_case": slug if slug in _case_slugs() else None,
        "reported_model": model if model == DEFAULT_MODEL else None,
        "model_endpoint": endpoint if endpoint in ("OpenAI", "configured OpenAI-compatible endpoint") else None,
        "run_status": report["status"] if report["status"] in ("complete", "partial") else None,
        "usage": _numeric_fields(usage, (
            "model_calls", "search_calls", "input_tokens", "output_tokens", "elapsed_seconds",
            "estimated_model_cost_usd", "tavily_credits_reported", "tavily_credit_responses",
        )),
        "tavily_billed_cost_usd": None,
        "stage_counts": {stage: sum(item["stage"] == stage for item in report["trace"]) for stage in stages},
        "warning_count": len(report["warnings"]),
        "sources_retained": len(report["sources"]),
        "experiment_proposed": report["experiment"] is not None,
        "source_checks": reviews,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    check = commands.add_parser("check", help="Check a brief, call budget and credential presence locally.")
    run = commands.add_parser("run", help="Send a checked-in public brief through the live engine.")
    for command in (check, run):
        command.add_argument("--case", default=DEFAULT_DEMO_SLUG, choices=_case_slugs())
    run.add_argument("--allow-external", action="store_true", help="Permit the provider requests and usage charges.")
    review = commands.add_parser("review", help="Record an attributed judgment after opening the original source.")
    review.add_argument("capture", type=Path)
    review.add_argument("assumption_id")
    review.add_argument("source_id")
    review.add_argument("--passage", required=True, choices=PASSAGE_VERDICTS)
    review.add_argument("--inference", required=True, choices=INFERENCE_VERDICTS)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--reviewer-type", choices=REVIEW_TYPES, default="human")
    review.add_argument("--note", required=True)
    status = commands.add_parser("status", help="Summarize the captured run and manual review coverage.")
    status.add_argument("capture", type=Path)
    public_receipt = commands.add_parser("receipt", help="Print an allowlisted metrics and source-check receipt.")
    public_receipt.add_argument("capture", type=Path)
    args = parser.parse_args()

    try:
        if args.action == "check":
            result = readiness(args.case)
            print(json.dumps(result, indent=2))
            return 0 if all(result["credentials_present"].values()) else 1
        if args.action == "run":
            path = capture(args.case, allow_external=args.allow_external)
            stats = summary(path)
            print(f"Capture path {path}\nReview queue path {path.parent / 'review-queue.txt'}")
            print(json.dumps(stats, indent=2))
            return 0 if stats["run_status"] == "complete" else 1
        if args.action == "review":
            path = record_review(args.capture, assumption_id=args.assumption_id, source_id=args.source_id,
                                 passage=args.passage, inference=args.inference,
                                 reviewer=args.reviewer, reviewer_type=args.reviewer_type, note=args.note)
            print(f"Saved source review at {path}")
        elif args.action == "receipt":
            print(json.dumps(receipt(args.capture), indent=2))
        else:
            print(json.dumps(summary(args.capture), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(2, f"Live audit: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
