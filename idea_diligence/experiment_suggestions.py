"""Explain a proposed experiment change after a founder reviews evidence."""

from copy import deepcopy
import re

from .decision import OUTCOME_STATUSES
from .engine import EXPERIMENT_FIELDS, _source_url


POLICY_VERSION = "reviewed-evidence-v3"
EVIDENCE_EFFECTS = ("auto", "comparable_workflow", "measurement_detail", "counterexample", "context")
EVIDENCE_FITS = ("unassessed", "same_context", "different_context", "unrelated")
FIELD_ORDER = ("assumption_id", *EXPERIMENT_FIELDS, "count_rule")
OPEN_STATUSES = {"open", "context", "mixed"}
REVIEWABLE_KINDS = {"page_excerpt", "founder_supplied"}
FINDING_LIMIT = 300

_SMALL_NUMBERS = dict(zip(
    "one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13),
))
_NUMBER = r"(?:\d{1,5}|" + "|".join(_SMALL_NUMBERS) + r")"
_PEOPLE = (
    r"(?:participants?|people|users?|volunteers?|peers?|workers?|researchers?|"
    r"managers?|owners?|shoppers?|founders?|developers?|freelancers?|staff|customers?|TAs?|"
    r"creators?|producers?|operators?|instructors?)"
)
_PEOPLE_QUALIFIERS = (r"(?:(?!per\b|by\b|for\b|from\b|observations?\b|attempts?\b|tests?\b|trials?\b|"
                     r"cases?\b|sessions?\b|tasks?\b|responses?\b|interviews?\b)[\w-]+\s+){0,2}?")
_SAMPLE = re.compile(
    rf"\b(?:recruit|invite|enroll|survey|interview|show|ask|with)\s+({_NUMBER})\s+{_PEOPLE_QUALIFIERS}{_PEOPLE}\b", re.I,
)
_PEOPLE_THRESHOLD = re.compile(
    rf"\b{_NUMBER}\s+(?:of|out of)\s+({_NUMBER})\s+{_PEOPLE_QUALIFIERS}{_PEOPLE}\b", re.I,
)
_DURATION = re.compile(
    rf"^(?:within\s+|up to\s+)?({_NUMBER}\s+(?:minutes?|hours?|days?|weeks?|months?|"
    r"mornings?|afternoons?|evenings?|weeknights?))\b", re.I,
)
_COST_LIMIT = re.compile(r"^(?:up to\s+)?(\$\d+(?:[,]\d{3})*(?:[.]\d{2})?)\b", re.I)
_COMPARISON = re.compile(r"\b(?:compar\w+|control|against|versus|counterbalanc\w+|with or without)\b", re.I)


def _sample_size(plan: dict) -> int:
    counts = _SAMPLE.findall(plan["procedure"])
    counts.extend(_PEOPLE_THRESHOLD.findall(plan["threshold"]))
    return max((int(value) if value.isdigit() else _SMALL_NUMBERS[value.lower()] for value in counts), default=0)


def _after_retarget(plan: dict, target: dict, limit: int | None) -> dict:
    aid = target["id"]
    claim = target["statement"].rstrip(".?!")
    cap = (f" Use at most {limit} people. Repeat with distinct cases and record unique people separately."
           if limit else " Use participants or test environments within the current limits.")
    small_sample = (" Treat results from fewer than three people as a rehearsal before recruiting more independent participants."
                    if limit and limit < 3 else "")
    duration = _DURATION.match(plan["time"])
    time = f"Within {duration[1].lower()}" if duration else "Confirm the schedule within the original time budget."
    amount = _COST_LIMIT.match(plan["cost"])
    if (amount and amount[1] == "$0") or plan["cost"].lower().startswith("no external spend"):
        cost = "Use available tools for a no-spend test."
    elif amount and not re.search(r"\b(?:per|each)\b|/", plan["cost"], re.I):
        cost = f"Use the original {amount[1]} budget as a ceiling. Estimate this test before spending."
    else:
        cost = "Estimate this test within the previous budget before spending."
    if target["category"] == "feasibility":
        return {
            "assumption_id": aid,
            "title": f"Check {aid} in five small workflow trials",
            "procedure": (
                f"Turn this claim into one reproducible task using a mockup or a bench setup. “{claim}.” "
                "Run five attempts within the existing time and cost limits. Before starting, define what "
                "counts as success, using any requirement in the claim. Record failed and blocked attempts." + cap
            ),
            "metric": "Attempts that meet the stated requirement out of five. Record setup problems and failure reasons separately.",
            "threshold": (
                "As a pilot rule, continue to a broader test if at least 4 of 5 attempts meet the requirement "
                "within the stated constraints. Otherwise fix the first repeatable failure and rerun." + small_sample
            ),
            "time": time, "cost": cost,
            "count_rule": {"minimum_observations": 5, "minimum_qualifying": 4},
        }
    return {
        "assumption_id": aid,
        "title": f"Compare the proposed workflow with the current option for {aid}",
        "procedure": (
            f"Use matched tasks to test this claim. “{claim}.” "
            "Have users try their current workflow and a mockup. Rotate order. Set a success criterion "
            "before the first run and score both conditions the same way." + cap
        ),
        "metric": "Paired tasks in which the mockup meets the predefined improvement criterion, with errors or failures tracked separately.",
        "threshold": (
            "As a pilot rule, continue if the mockup improves at least 3 of the first 4 matched task pairs "
            "without introducing more errors. Below that, investigate where the current workflow performed as well or better."
            + small_sample
        ),
        "time": time, "cost": cost,
        "count_rule": {"minimum_observations": 4, "minimum_qualifying": 3},
    }


def _refine_procedure(plan: dict, addition: str) -> dict | None:
    procedure = plan["procedure"]
    if len(addition) + len(procedure) + 2 > EXPERIMENT_FIELDS["procedure"]:
        return None
    return {**plan, "procedure": f"{addition}\n\n{procedure}"}


def _conflicting(assumption: dict) -> bool:
    return (assumption.get("reviewed_status") == "mixed"
            or assumption.get("current_status", assumption.get("status")) == "mixed")


def _recommend(plan, evidence, effect, assumptions, participant_limit, plan_status):
    if plan is None:
        return None, "no_plan", "This evidence is saved. Add a test plan before asking which parts to change.", {}
    if plan_status != "planned":
        return plan, "trial_started", f"The selected test is {plan_status}. Preserve its protocol and outcome history.", {}
    if evidence["kind"] not in REVIEWABLE_KINDS or not isinstance(evidence["passage"], str) or not evidence["passage"].strip():
        return plan, "insufficient_evidence", "Open the original page and record a reviewable excerpt before using this lead to revise a test.", {}
    if evidence["fit"] == "different_context":
        return plan, "evidence_out_of_scope", (
            "The source describes a different audience, market, or workflow. Keep it as background and "
            "look for a source that covers the people and conditions in this experiment."
        ), {}
    if evidence["fit"] == "unrelated":
        return plan, "evidence_out_of_scope", (
            "The verified fact is unrelated to the procedure, comparison, or success criterion in this experiment."
        ), {}
    active_id = plan["assumption_id"]
    linked = next(row for row in assumptions if row["id"] == evidence["assumption_id"])
    active = next((row for row in assumptions if row["id"] == active_id), None)
    if active is None:
        return plan, "missing_assumption", "The test's assumption is missing. Reconnect the test to a saved assumption first.", {}
    if _conflicting(linked) or _conflicting(active):
        return plan, "conflicting_evidence", (
            "The evidence points both ways. Review which conditions each source covers before changing the test."
        ), {}
    current = linked["id"] == active_id
    category = linked["category"]
    documented_challenge = (
        (evidence["kind"] == "page_excerpt" and evidence["stance"] == "challenges")
        or (evidence["kind"] == "founder_supplied" and evidence["proposed_stance"] == "challenges"
            and category == "defensibility")
    )
    overlap = effect == "counterexample" or (effect == "auto" and documented_challenge)
    if overlap and current and category == "defensibility":
        target = next((row for row in assumptions if row["id"] != active_id
                       and row["category"] in {"desirability", "feasibility"}
                       and row.get("current_status", row.get("status", "open")) in OPEN_STATUSES), None)
        if target:
            reason = (f"The accepted evidence shows overlap with {active_id}. The next unresolved "
                      f"question, {target['id']}, tests whether the proposed workflow adds value or can work in practice.")
            why = {
                "assumption_id": "Test an open question that the documented feature overlap leaves unanswered.",
                "title": "Name the question addressed by the new test.",
                "procedure": "Use a direct task for the new assumption within the existing operating limits.",
                "metric": "Count observable outcomes for the new assumption.",
                "threshold": "Propose a pilot cutoff for the new outcome before collecting observations.",
                "time": "Keep the previous time budget without carrying forward its recruitment schedule.",
                "cost": "Keep the previous spending limit and estimate the cost of the new procedure.",
                "count_rule": ("Count attempts for feasibility or matched task pairs for desirability. "
                               "Record the number of unique participants separately."),
            }
            return _after_retarget(plan, target, participant_limit), "documented_overlap", reason, why

    planned_people = _sample_size(plan)
    if participant_limit and planned_people > participant_limit:
        reason = (f"The saved procedure calls for {planned_people} people and your limit is {participant_limit}. "
                  "Revise the sample and success rule together before running it. The saved plan is preserved.")
        return plan, "recruitment_limit", reason, {}
    finding = evidence["confirmed_finding"]
    if effect == "comparable_workflow":
        if not _COMPARISON.search(plan["procedure"]):
            return plan, "plan_needs_manual_edit", (
                "The saved procedure has no clear comparison condition. Define the baseline and decide "
                "how both conditions will be scored before adding this capability."
            ), {}
        addition = (f"Include this verified feature of the existing workflow in the comparison condition. “{finding}” "
                    "Keep the baseline inputs and scoring the same when adding the proposed feature.")
        why = "Include an existing capability in the control so the test measures incremental value."
    elif effect == "measurement_detail":
        addition = (f"For each existing observation, score this verified distinction separately. “{finding}” "
                    "Record what you saw and a link or note that supports the classification.")
        why = "Add an observable distinction that the current procedure could miss."
    elif overlap and not current and category == "defensibility" and active["category"] == "desirability" and _COMPARISON.search(plan["procedure"]):
        detail = finding or evidence["passage"]
        addition = (f"Use the capability documented by {evidence['title']} in both conditions if available. "
                    f"“{detail}” Then vary the proposed benefit.")
        why = "Hold the documented incumbent capability constant so it cannot account for the measured difference."
    elif overlap and current and category == "feasibility" and finding:
        addition = (f"Include a test case for this verified exception in the existing trial. “{finding}” "
                    "Observe the exception separately with the existing score and cutoff.")
        why = "Check whether the existing technical test still passes under the documented constraint."
    else:
        if overlap and current and category == "defensibility":
            reason = "The evidence flags feature overlap. Record another testable assumption before redirecting this test."
        else:
            reason = ("This source can inform the background. Keep the current test until a source "
                      "supports a change to its comparison, measurement, or target.")
        return plan, "insufficient_evidence", reason, {}
    if addition in plan["procedure"]:
        return plan, "plan_already_answers", (
            "The saved procedure already covers the confirmed detail. Keep the current test and its decision rule."
        ), {}
    if revised := _refine_procedure(plan, addition):
        reason = f"Keep testing {active_id}. {why} The existing metric and decision threshold still apply."
        return revised, "useful_detail", reason, {"procedure": why}
    return plan, "plan_needs_manual_edit", (
        "Adding this detail would exceed the procedure's length limit. Review and shorten the procedure "
        "before editing so the existing protocol stays intact."
    ), {}


def suggest_experiment(
    report: dict, plan: dict | None, review: dict, *, effect: str = "auto",
    finding: str = "", participant_limit: int | None = None, plan_status: str = "planned",
    assumptions: list[dict] | None = None, evidence_fit: str = "unassessed",
) -> dict | None:
    """Return a reviewable plan comparison, without changing the plan or recording an outcome.

    Explicit effects describe a human-verified implication of the evidence. The
    A default directional edit requires a confirmed evidence fit, or a published
    passage loaded by the checked-in tutorial. Guided edits use the reviewer’s
    explicit finding and effect to propose a change.
    """
    if review.get("verdict") != "accept":
        return None
    aid, sid = review.get("assumption_id"), review.get("source_id")
    rows = report.get("assumptions", []) if assumptions is None else assumptions
    if not any(row["id"] == aid for row in rows):
        return None
    source = next((row for row in report.get("sources", []) if row["id"] == sid), None)
    link = next((row for row in report.get("links", []) if row["assumption_id"] == aid and row["source_id"] == sid), None)
    url = _source_url(source.get("url")) if source else None
    if not (source and link and url):
        return None
    if effect not in EVIDENCE_EFFECTS:
        raise ValueError("Choose a valid effect of the evidence on the test.")
    if evidence_fit not in EVIDENCE_FITS:
        raise ValueError("Choose how closely the evidence applies to the test.")
    if not isinstance(finding, str) or len(finding.strip()) > FINDING_LIMIT:
        raise ValueError(f"Keep the verified finding to {FINDING_LIMIT} characters.")
    finding = " ".join(finding.split())
    if effect not in {"auto", "context"} and evidence_fit in {"unassessed", "same_context"} and not finding:
        raise ValueError("Enter a verified fact from the source before suggesting a concrete change.")
    if participant_limit is not None and (type(participant_limit) is not int or not 1 <= participant_limit <= 1_000_000):
        raise ValueError("Use a positive whole-number participant limit.")
    if plan_status not in OUTCOME_STATUSES:
        raise ValueError("Choose the current status of the test.")
    evidence = {
        "assumption_id": aid, "source_id": sid, "title": source["title"], "url": url,
        "kind": source.get("kind"), "passage": source.get("passage", ""),
        "stance": link["stance"], "proposed_stance": link.get("proposed_stance"),
        "link_reason": link.get("reason", ""), "confirmed_finding": finding,
        "fit": evidence_fit,
        "review_note": review.get("note", ""), "reviewed_at": review.get("updated_at"),
    }
    after, reason_code, reason, rationale = _recommend(plan, evidence, effect, rows, participant_limit, plan_status)
    curated_passage = (report.get("mode") == "demo" and bool(report.get("demo_slug"))
                       and evidence["kind"] == "page_excerpt")
    if after != plan and effect == "auto" and evidence_fit == "unassessed" and not curated_passage:
        after = plan
        reason_code = "evidence_fit_needed"
        reason = (
            "The passage is saved. Confirm that it covers the audience, market, and workflow in this test "
            "before using it to change the protocol."
        )
        rationale = {}
    changes = []
    if plan is not None and after is not None:
        changes = [
            {"field": field, "before": plan.get(field), "after": after.get(field), "reason": rationale[field]}
            for field in FIELD_ORDER if plan.get(field) != after.get(field)
        ]
    action = "retarget" if any(row["field"] == "assumption_id" for row in changes) else "refine" if changes else "keep"
    return deepcopy({
        "policy_version": POLICY_VERSION, "effect": effect, "participant_limit": participant_limit,
        "action": action, "reason_code": reason_code, "reason": reason, "before": plan,
        "after": after, "changes": changes,
        "evidence": evidence,
    })
