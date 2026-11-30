"""Human review summaries derived independently of the original analysis."""

EVIDENCE_VERDICTS = ("accept", "question", "exclude")
OUTCOME_STATUSES = ("planned", "running", "completed")
OUTCOME_DECISIONS = ("undecided", "continue", "revise", "stop")
OUTCOME_PROVENANCE_LABELS = {
    None: "Provenance not recorded",
    "observed": "Observed in a real test",
    "simulated": "Simulated example",
}


def clean_count_rule(raw: object) -> dict[str, int] | None:
    """Keep an explicitly entered count rule distinct from free-form threshold text."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Enter both minimum counts for the decision rule.")
    observed = raw.get("minimum_observations")
    qualifying = raw.get("minimum_qualifying")
    if type(observed) is not int or type(qualifying) is not int or not 1 <= qualifying <= observed <= 1_000_000:
        raise ValueError("Use whole-number minimums from 1 to 1,000,000. The qualifying minimum cannot exceed the observation minimum.")
    return {"minimum_observations": observed, "minimum_qualifying": qualifying}


def count_rule_text(plan: dict) -> str | None:
    if rule := plan.get("count_rule"):
        return (f"At least {rule['minimum_qualifying']:,} qualifying outcomes after at least "
                f"{rule['minimum_observations']:,} total observations.")
    return None


def outcome_assessment(plan: dict, outcome: dict) -> str | None:
    """Compare completed counts with a declared rule without making a founder decision."""
    rule = plan.get("count_rule")
    if not rule or outcome.get("status") != "completed":
        return None
    observed = outcome.get("participants")
    qualifying = outcome.get("qualifying")
    if observed is None or qualifying is None:
        return "Threshold comparison needs recorded counts."
    if observed < rule["minimum_observations"]:
        return (f"Insufficient observations · {observed:,} recorded, "
                f"{rule['minimum_observations']:,} required.")
    comparison = "Met the count threshold" if qualifying >= rule["minimum_qualifying"] else "Did not meet the count threshold"
    return f"{comparison} · {qualifying:,} qualifying, {rule['minimum_qualifying']:,} required."


def _status(stances: set[str]) -> str:
    supports = "supports" in stances
    challenges = "challenges" in stances
    if supports and challenges:
        return "mixed"
    if supports:
        return "supported"
    if challenges:
        return "challenged"
    return "context" if "context" in stances else "open"


def effective_assumptions(report: dict, reviews: list[dict]) -> list[dict]:
    """Add evidence-review counts and a direction based on accepted links only."""
    lookup = {(review["assumption_id"], review["source_id"]): review for review in reviews}
    result = []
    for assumption in report.get("assumptions", []):
        assumption_id = assumption["id"]
        tallies = dict.fromkeys((*EVIDENCE_VERDICTS, "unreviewed"), 0)
        accepted_stances = set()
        for link in report.get("links", []):
            if link["assumption_id"] != assumption_id:
                continue
            review = lookup.get((assumption_id, link["source_id"]), {})
            verdict = review.get("verdict", "unreviewed")
            tallies[verdict] += 1
            if verdict == "accept":
                fit = review.get("evidence_fit")
                if fit == "different_context":
                    accepted_stances.add("context")
                elif fit != "unrelated":
                    accepted_stances.add(link["stance"])
        reviewed = sum(tallies[key] for key in EVIDENCE_VERDICTS)
        result.append({
            **assumption,
            "reviewed_status": _status(accepted_stances) if reviewed else None,
            "reviewed_count": reviewed,
            "accepted_count": tallies["accept"],
            "questioned_count": tallies["question"],
            "excluded_count": tallies["exclude"],
            "unreviewed_count": tallies["unreviewed"],
        })
    return result
