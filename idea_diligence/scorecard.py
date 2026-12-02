"""Portable observation sheets tied to the exact experiment that defined them."""

import csv
import hashlib
import io
import json
import re

from .decision import count_rule_text

FORMAT = "idea-diligence-scorecard-v1"
COLUMNS = ("observation_id", "met_criterion")
MAX_ROWS = 2_000
MAX_BYTES = 96_000
ALIAS = re.compile(r"([PTpt])([0-9]{1,6})")


def plan_digest(plan: dict) -> str:
    """Fingerprint the saved title, test, measure, thresholds and constraints."""
    payload = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def scorecard_template(plan: dict) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow((FORMAT, plan_digest(plan)))
    writer.writerow(COLUMNS)
    return output.getvalue()


def experiment_handoff(plan: dict, version: str) -> str:
    fields = (
        ("Procedure", plan["procedure"]),
        ("Measure", plan["metric"]),
        ("Decision threshold", plan["threshold"]),
        ("Time", plan["time"]),
        ("Estimated cost", plan["cost"]),
    )
    sections = [
        f"# {plan['title']}",
        f"Idea Diligence · {version} · Assumption {plan['assumption_id']}",
        f"Plan reference `{plan_digest(plan)}`",
        *(f"## {label}\n\n{value}" for label, value in fields),
    ]
    if rule := count_rule_text(plan):
        sections.extend([
            f"## Count rule\n\n{rule}",
            "## Record observations\n\n"
            "Keep the first two rows of the companion CSV. Add one row per observation unit defined by the procedure. "
            "Use a unique code such as P01 for a participant or T01 for a trial. Enter yes if the unit met the saved measure, or no if it did not. "
            "Keep conditions, raw measures, exclusions, and any additional decision criteria in your own study notes. "
            "Return the CSV without names or contact information. The workspace checks counts against the declared minimums.",
        ])
    return "\n\n".join(sections) + "\n"


def parse_scorecard(plan: dict, data: bytes) -> dict:
    if not plan.get("count_rule"):
        raise ValueError("A scorecard requires an experiment with a count rule.")
    if len(data) > MAX_BYTES:
        raise ValueError("The scorecard is too large. Use up to 2,000 rows of anonymous codes.")
    try:
        rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = next(rows, [])
        digest = plan_digest(plan)
        if len(header) != 2 or header[0] != FORMAT:
            raise ValueError("Start with the scorecard template from this experiment.")
        if header[1] != digest:
            raise ValueError("This scorecard belongs to a different plan version. Select that version or download the current template.")
        if tuple(next(rows, [])) != COLUMNS:
            raise ValueError("Keep the columns observation_id and met_criterion from the template.")
        observations = {}
        for row in rows:
            if not row or all(not field.strip() for field in row):
                continue
            if len(observations) == MAX_ROWS:
                raise ValueError("A scorecard can contain up to 2,000 observations.")
            if len(row) != 2:
                raise ValueError(f"Record one code and one result on CSV line {rows.line_num}.")
            alias, result = (field.strip() for field in row)
            if not (code := ALIAS.fullmatch(alias)):
                raise ValueError(f"Use an anonymous code such as P01 or T01 on CSV line {rows.line_num}.")
            prefix, number = code.groups()
            alias = f"{prefix.upper()}{int(number):02d}"
            if alias in observations:
                raise ValueError(f"An observation code appears twice. Check CSV line {rows.line_num}.")
            if result.lower() not in {"yes", "no"}:
                raise ValueError(f"Use yes or no on CSV line {rows.line_num}.")
            observations[alias] = result.lower() == "yes"
    except (UnicodeDecodeError, csv.Error) as error:
        raise ValueError("Upload a valid UTF-8 CSV using the downloaded template.") from error
    if not observations:
        raise ValueError("Add at least one observation to the scorecard before uploading.")
    return {
        "plan_sha256": digest,
        "rows": [{"observation_id": alias, "met_criterion": result} for alias, result in sorted(observations.items())],
        "participants": len(observations),
        "qualifying": sum(observations.values()),
    }
