"""Immutable analysis snapshots and their local founder research and decisions."""

import json
import os
import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from .decision import EVIDENCE_VERDICTS, OUTCOME_DECISIONS, OUTCOME_PROVENANCE_LABELS, OUTCOME_STATUSES
from .engine import STANCES, _source_identity, _source_url, _space_normalized
from .local_analysis import _discussion_sources, _founder_experiment, _value
from .public_search import MAX_HITS, _clean_query
from .scorecard import parse_scorecard

MAX_RESEARCH_ROUNDS = 20
MAX_FOUNDER_SOURCES = 30
MAX_FOUNDER_LINKS = 50
_VISITOR_DATABASE = ContextVar("visitor_database", default=None)
MAX_FOLLOWUP_EXPERIMENTS = 20
OUTCOME_COLUMNS = "assumption_id, status, participants, qualifying, notes, decision, provenance, updated_at, scorecard"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, title TEXT NOT NULL,
    mode TEXT NOT NULL, report TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_reviews (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    assumption_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('accept', 'question', 'exclude')),
    note TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, assumption_id, source_id)
);
CREATE TABLE IF NOT EXISTS evidence_review_scope (
    run_id INTEGER NOT NULL,
    assumption_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    evidence_fit TEXT NOT NULL CHECK (evidence_fit IN ('unassessed', 'same_context', 'different_context', 'unrelated')),
    PRIMARY KEY (run_id, assumption_id, source_id),
    FOREIGN KEY (run_id, assumption_id, source_id)
        REFERENCES evidence_reviews(run_id, assumption_id, source_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS experiment_outcomes (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    assumption_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('planned', 'running', 'completed')),
    participants INTEGER,
    qualifying INTEGER,
    notes TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('undecided', 'continue', 'revise', 'stop')),
    provenance TEXT CHECK (provenance IN ('observed', 'simulated')),
    updated_at TEXT NOT NULL,
    scorecard TEXT,
    CHECK ((participants IS NULL AND qualifying IS NULL) OR
           (participants IS NOT NULL AND qualifying IS NOT NULL AND
            participants >= 0 AND qualifying >= 0 AND qualifying <= participants))
);
CREATE TABLE IF NOT EXISTS experiment_plans (
    run_id INTEGER PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS research_sources (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    identity TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('discussion_lead', 'founder_supplied')),
    source TEXT NOT NULL,
    PRIMARY KEY (run_id, source_id),
    UNIQUE (run_id, kind, identity)
);
CREATE TABLE IF NOT EXISTS research_links (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    assumption_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    proposed_stance TEXT NOT NULL CHECK (proposed_stance IN ('supports', 'challenges', 'context')),
    reason TEXT NOT NULL,
    added_at TEXT NOT NULL,
    PRIMARY KEY (run_id, assumption_id, source_id)
);
CREATE TABLE IF NOT EXISTS research_rounds (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    query TEXT NOT NULL,
    created_at TEXT NOT NULL,
    added_count INTEGER NOT NULL,
    results TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS research_rounds_run ON research_rounds (run_id, id);
CREATE TABLE IF NOT EXISTS research_discovery (
    round_id INTEGER PRIMARY KEY REFERENCES research_rounds(id) ON DELETE CASCADE,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workspace_activity (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS workspace_activity_run ON workspace_activity (run_id, id);
CREATE TABLE IF NOT EXISTS followup_experiments (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    plan TEXT NOT NULL,
    outcome TEXT,
    UNIQUE (run_id, plan)
);
CREATE INDEX IF NOT EXISTS followup_experiments_run ON followup_experiments (run_id, id);
CREATE TABLE IF NOT EXISTS experiment_suggestions (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    assumption_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    base_experiment_id INTEGER REFERENCES followup_experiments(id),
    created_at TEXT NOT NULL,
    detail TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'kept', 'applied', 'dismissed', 'superseded')),
    followup_id INTEGER REFERENCES followup_experiments(id),
    resolved_at TEXT,
    resolution_reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS experiment_suggestions_run ON experiment_suggestions (run_id, id);
"""


def database_path() -> Path:
    if visitor_path := _VISITOR_DATABASE.get():
        return visitor_path
    default = Path(__file__).resolve().parents[1] / ".local" / "runs.sqlite3"
    return Path(os.environ.get("IDEA_DILIGENCE_DB", default)).expanduser()


@contextmanager
def use_visitor_database(path: Path):
    """Use a separate database for one browser session's script execution."""
    token = _VISITOR_DATABASE.set(path)
    try:
        yield
    finally:
        _VISITOR_DATABASE.reset(token)


def is_visitor_demo() -> bool:
    return _VISITOR_DATABASE.get() is not None


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        _migrate_outcome_columns(db)
    except sqlite3.Error:
        db.close()
        raise
    return db


def _migrate_outcome_columns(db: sqlite3.Connection) -> None:
    additions = {"provenance": "TEXT CHECK (provenance IN ('observed', 'simulated'))", "scorecard": "TEXT"}
    if additions.keys() <= {column[1] for column in db.execute("PRAGMA table_info(experiment_outcomes)")}:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        # A second connection may have applied the migration while this one waited.
        existing = {column[1] for column in db.execute("PRAGMA table_info(experiment_outcomes)")}
        for name, declaration in additions.items():
            if name not in existing:
                db.execute(f"ALTER TABLE experiment_outcomes ADD COLUMN {name} {declaration}")


def save_run(report: dict, path: Path | None = None) -> int:
    with closing(connect(path or database_path())) as db, db:
        cursor = db.execute(
            "INSERT INTO runs (created_at, title, mode, report) VALUES (?, ?, ?, ?)",
            (_now(), report["brief"]["title"],
             report["mode"], json.dumps(report, ensure_ascii=False)),
        )
        return int(cursor.lastrowid)


def recent_runs(path: Path | None = None) -> list[tuple]:
    with closing(connect(path or database_path())) as db:
        return db.execute(
            "SELECT id, created_at, title, mode FROM runs ORDER BY id DESC LIMIT 30"
        ).fetchall()


def load_run(run_id: int, path: Path | None = None) -> dict | None:
    with closing(connect(path or database_path())) as db:
        row = db.execute("SELECT report FROM runs WHERE id = ?", (run_id,)).fetchone()
    return json.loads(row[0]) if row else None


def load_workspace(run_id: int, path: Path | None = None) -> dict:
    """Read the run's evidence reviews, later plan and outcome in one snapshot."""
    with closing(connect(path or database_path())) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        reviews = _load_evidence_reviews(db, run_id)
        outcome = _load_original_outcome(db, run_id)
        plan = _load_founder_plan(db, run_id)
    return {"reviews": reviews, "outcome": outcome, "plan": plan}


def _load_original_outcome(db: sqlite3.Connection, run_id: int) -> dict | None:
    row = db.execute(f"SELECT {OUTCOME_COLUMNS} FROM experiment_outcomes WHERE run_id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    record = dict(row)
    if data := record.pop("scorecard"):
        record["scorecard"] = json.loads(data)
    return record


def _load_evidence_reviews(db, run_id: int) -> list[dict]:
    rows = db.execute(
        """SELECT r.assumption_id, r.source_id, r.verdict, r.note, r.updated_at, s.evidence_fit
           FROM evidence_reviews AS r LEFT JOIN evidence_review_scope AS s USING (run_id, assumption_id, source_id)
           WHERE r.run_id = ? ORDER BY r.assumption_id, r.source_id""", (run_id,),
    )
    reviews = []
    for row in rows:
        item = dict(row)
        if item["evidence_fit"] in (None, "unassessed"):
            item.pop("evidence_fit")
        reviews.append(item)
    return reviews


def _require_report(db: sqlite3.Connection, run_id: int) -> dict:
    row = db.execute("SELECT report FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise ValueError("Save this analysis before adding to its workspace.")
    return json.loads(row[0])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record_activity(db: sqlite3.Connection, run_id: int, kind: str, at: str, detail: dict) -> None:
    db.execute(
        "INSERT INTO workspace_activity (run_id, kind, created_at, detail) VALUES (?, ?, ?, ?)",
        (run_id, kind, at, json.dumps(detail, ensure_ascii=False)),
    )


def _research_round(row: dict) -> dict:
    results = json.loads(row["results"])
    discovery = row.pop("discovery", None)
    result = {**row, "results": results, "result_count": len(results), "source_ids": [source["id"] for source in results]}
    if discovery:
        result["discovery"] = json.loads(discovery)
    return result


def load_research(run_id: int, path: Path | None = None) -> dict:
    """Read additions to the saved analysis, with newest rounds and activity first."""
    with closing(connect(path or database_path())) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        sources = db.execute(
            "SELECT source FROM research_sources WHERE run_id = ? ORDER BY rowid", (run_id,),
        ).fetchall()
        links = db.execute(
            """SELECT assumption_id, source_id, 'context' AS stance, proposed_stance, reason, added_at
               FROM research_links WHERE run_id = ? ORDER BY rowid""", (run_id,),
        ).fetchall()
        rounds = db.execute(
            """SELECT r.id, r.query, r.created_at, r.added_count, r.results, d.detail AS discovery
               FROM research_rounds AS r LEFT JOIN research_discovery AS d ON d.round_id = r.id
               WHERE r.run_id = ? ORDER BY r.id DESC""", (run_id,),
        ).fetchall()
        activity = db.execute(
            """SELECT id, kind, created_at, detail FROM workspace_activity
               WHERE run_id = ? ORDER BY id DESC""", (run_id,),
        ).fetchall()
    return {
        "sources": [json.loads(row["source"]) for row in sources],
        "links": [dict(row) for row in links],
        "rounds": [_research_round(dict(row)) for row in rounds],
        "activity": [{**dict(row), "detail": json.loads(row["detail"])} for row in activity],
    }


def _stored_sources(db: sqlite3.Connection, run_id: int, kind: str) -> dict[str, dict]:
    rows = db.execute(
        "SELECT identity, source FROM research_sources WHERE run_id = ? AND kind = ?", (run_id, kind),
    )
    return {identity: json.loads(source) for identity, source in rows}


def _insert_source(db: sqlite3.Connection, run_id: int, identity: str, source: dict) -> None:
    db.execute(
        "INSERT INTO research_sources (run_id, source_id, identity, kind, source) VALUES (?, ?, ?, ?, ?)",
        (run_id, source["id"], identity, source["kind"], json.dumps(source, ensure_ascii=False)),
    )


def append_research_round(
    run_id: int, query: str, leads: list[dict], path: Path | None = None, *, discovery: dict | None = None,
) -> dict:
    """Record a completed public search and preserve its result list even when it adds no leads."""
    query = _clean_query(query)
    if not isinstance(leads, (list, tuple)) or len(leads) > MAX_HITS:
        raise ValueError(f"A completed search can contain up to {MAX_HITS} discussion leads.")
    created_at = _now()
    leads = _discussion_sources(leads, 0, created_at[:10])
    detail = None
    if discovery is not None:
        detail = json.dumps({key: discovery[key] for key in ("lead_checks", "fallback", "candidates")},
                            ensure_ascii=False)
        if len(detail.encode("utf-8")) > 96_000:
            raise ValueError("Search details exceed the workspace limit.")
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        report = _require_report(db, run_id)
        count = db.execute("SELECT COUNT(*) FROM research_rounds WHERE run_id = ?", (run_id,)).fetchone()[0]
        if count >= MAX_RESEARCH_ROUNDS:
            raise ValueError(f"This analysis already has {MAX_RESEARCH_ROUNDS} public search rounds.")
        known = {
            _source_identity(source["url"]): source["id"] for source in report.get("sources", [])
            if source.get("url") and source.get("kind") != "founder_supplied"
        }
        saved = _stored_sources(db, run_id, "discussion_lead")
        known.update({identity: source["id"] for identity, source in saved.items()})
        results = []
        seen = set()
        added_count = 0
        for lead in leads:
            identity = _source_identity(lead["url"])
            if identity in seen:
                continue
            seen.add(identity)
            if identity not in known:
                added_count += 1
                known[identity] = f"R{len(saved) + added_count}"
                _insert_source(db, run_id, identity, {**lead, "id": known[identity]})
            results.append({**lead, "id": known[identity]})
        cursor = db.execute(
            "INSERT INTO research_rounds (run_id, query, created_at, added_count, results) VALUES (?, ?, ?, ?, ?)",
            (run_id, query, created_at, added_count, json.dumps(results, ensure_ascii=False)),
        )
        round_id = int(cursor.lastrowid)
        if detail is not None:
            db.execute("INSERT INTO research_discovery (round_id, detail) VALUES (?, ?)", (round_id, detail))
        _record_activity(db, run_id, "research_round", created_at,
                         {"round_id": round_id, "result_count": len(results), "added_count": added_count})
    round_ = {
        "id": round_id, "query": query, "created_at": created_at, "added_count": added_count,
        "results": results, "result_count": len(results), "source_ids": [lead["id"] for lead in results],
    }
    if detail is not None:
        round_["discovery"] = json.loads(detail)
    return round_


def _excerpt_identity(url: str, passage: str) -> str:
    return json.dumps([_source_identity(url), _space_normalized(passage)], ensure_ascii=False)


def add_founder_evidence(
    run_id: int, assumption_id: str, title: str, url: str, passage: str, stance: str,
    reason: str = "", path: Path | None = None, *, discovery_ref: str | int | None = None,
) -> dict:
    """Attach an unverified founder excerpt and keep their proposed relationship separate."""
    title = _value(title, "Excerpt title", 160)
    url = _source_url(_value(url, "Excerpt URL", 2_000))
    passage = _value(passage, "Excerpt passage", 1_200)
    stance = _value(stance, "Excerpt relationship", 30).lower()
    reason = _value(reason, "Excerpt note", 350, required=False)
    if not url:
        raise ValueError("Enter a public HTTP or HTTPS source URL.")
    if stance not in STANCES:
        raise ValueError("Choose Supports, Challenges, or Context for the proposed relationship.")
    identity = _excerpt_identity(url, passage)
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.row_factory = sqlite3.Row
        report = _require_report(db, run_id)
        if not any(row["id"] == assumption_id for row in report.get("assumptions", [])):
            raise ValueError("Choose an assumption from this saved analysis.")
        origin = _candidate_origin(db, run_id, report, discovery_ref, url, passage)
        saved = _stored_sources(db, run_id, "founder_supplied")
        source = saved.get(identity) or next((
            row for row in report.get("sources", []) if row.get("kind") == "founder_supplied"
            and _excerpt_identity(row["url"], row["passage"]) == identity
        ), None)
        created_at = _now()
        if source is None:
            if len(saved) >= MAX_FOUNDER_SOURCES:
                raise ValueError(f"This analysis already has {MAX_FOUNDER_SOURCES} added founder excerpts.")
            source = {"id": f"FS{len(saved) + 1}", "title": title, "url": url, "passage": passage,
                      "kind": "founder_supplied", "retrieved_at": created_at[:10]}
            if origin:
                source["discovery_origin"] = origin
            _insert_source(db, run_id, identity, source)
        if any(row["assumption_id"] == assumption_id and row["source_id"] == source["id"]
               for row in report.get("links", [])):
            raise ValueError("This excerpt already appears on that assumption in the original analysis.")
        prior = db.execute(
            """SELECT assumption_id, source_id, 'context' AS stance, proposed_stance, reason, added_at
               FROM research_links WHERE run_id = ? AND assumption_id = ? AND source_id = ?""",
            (run_id, assumption_id, source["id"]),
        ).fetchone()
        if prior:
            return {"source": source, "link": dict(prior), "added": False}
        count = db.execute("SELECT COUNT(*) FROM research_links WHERE run_id = ?", (run_id,)).fetchone()[0]
        if count >= MAX_FOUNDER_LINKS:
            raise ValueError(f"This analysis already has {MAX_FOUNDER_LINKS} added evidence links.")
        link = {"assumption_id": assumption_id, "source_id": source["id"], "stance": "context",
                "proposed_stance": stance, "reason": reason, "added_at": created_at}
        db.execute(
            """INSERT INTO research_links (run_id, assumption_id, source_id, proposed_stance, reason, added_at)
               VALUES (:run_id, :assumption_id, :source_id, :proposed_stance, :reason, :added_at)""",
            {"run_id": run_id, **link},
        )
        _record_activity(db, run_id, "founder_evidence", created_at,
                         {"assumption_id": assumption_id, "source_id": source["id"],
                          "proposed_stance": stance, "discovery_origin": origin})
    return {"source": source, "link": link, "added": True}


def _candidate_origin(db, run_id, report, ref, url, passage) -> dict | None:
    if ref is None:
        return None
    if ref == "intake":
        discovery = report.get("intake_discovery") or {}
    else:
        row = db.execute(
            """SELECT d.detail FROM research_rounds AS r JOIN research_discovery AS d ON r.id = d.round_id
               WHERE r.run_id = ? AND r.id = ?""", (run_id, ref),
        ).fetchone()
        discovery = json.loads(row[0]) if row else {}
    candidate = next((item for item in discovery.get("candidates", []) if _source_url(item["url"]) == url), None)
    if candidate is None:
        raise ValueError("This publisher page does not belong to the recorded search.")
    return {
        "search_round": ref, "provider": candidate.get("provider", "Mwmbl"),
        "fetch_status": candidate.get("fetch_status", "passage" if candidate.get("passage") else "link_only"),
        "passage_origin": "publisher_fetch" if passage == candidate.get("passage") else "founder_checked",
    }


def _load_founder_plan(db: sqlite3.Connection, run_id: int) -> dict | None:
    row = db.execute("SELECT plan FROM experiment_plans WHERE run_id = ?", (run_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_founder_plan(run_id: int, plan: dict, path: Path | None = None) -> dict:
    """Attach a single founder-authored experiment to a run that had none."""
    with closing(connect(path or database_path())) as db, db:
        report = _require_report(db, run_id)
        if report.get("experiment"):
            raise ValueError("This analysis already has an experiment plan.")
        assumptions = report.get("assumptions", [])
        if not assumptions:
            raise ValueError("This analysis needs an assumption before you add an experiment.")
        normalized = _founder_experiment(plan, assumptions)
        if normalized is None:
            raise ValueError("Enter the experiment plan before saving.")
        created_at = _now()
        saved = db.execute(
            """INSERT INTO experiment_plans (run_id, created_at, plan)
               VALUES (?, ?, ?) ON CONFLICT (run_id) DO NOTHING""",
            (run_id, created_at, json.dumps(normalized, ensure_ascii=False)),
        )
        if not saved.rowcount:
            raise ValueError("This analysis already has an experiment plan.")
        _record_activity(db, run_id, "founder_plan", created_at, {"assumption_id": normalized["assumption_id"]})
    return normalized


def _note(value: str, limit: int) -> str:
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError(f"Use at most {limit:,} characters of text for your note.")
    return value.strip()


def save_evidence_review(
    run_id: int, assumption_id: str, source_id: str, verdict: str, note: str = "",
    path: Path | None = None, *, effect: str = "auto", finding: str = "",
    participant_limit: int | None = None, evidence_fit: str = "unassessed",
) -> dict:
    """Save a source judgment and, on acceptance, its experiment recommendation."""
    from .experiment_suggestions import EVIDENCE_EFFECTS, EVIDENCE_FITS, FINDING_LIMIT

    if verdict not in EVIDENCE_VERDICTS:
        raise ValueError("Choose Accept, Question, or Exclude.")
    record = {
        "assumption_id": assumption_id,
        "source_id": source_id,
        "verdict": verdict,
        "note": _note(note, 2_000),
    }
    if verdict == "accept":
        if effect not in EVIDENCE_EFFECTS:
            raise ValueError("Choose how the source affects the test.")
        if evidence_fit not in EVIDENCE_FITS:
            raise ValueError("Choose how closely this evidence matches the test context.")
        finding = _note(finding, FINDING_LIMIT)
        if participant_limit is not None and (type(participant_limit) is not int
                                               or not 1 <= participant_limit <= 1_000_000):
            raise ValueError("Use a positive whole number for the participant limit.")
    else:
        evidence_fit = "unassessed"
    if evidence_fit != "unassessed":
        record["evidence_fit"] = evidence_fit
    inputs = {"effect": effect, "finding": finding, "participant_limit": participant_limit, "evidence_fit": evidence_fit}
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.row_factory = sqlite3.Row
        report = _require_report(db, run_id)
        link = next((row for row in report.get("links", [])
                     if row["assumption_id"] == assumption_id and row["source_id"] == source_id), None)
        stored_link = db.execute(
            """SELECT assumption_id, source_id, 'context' AS stance, proposed_stance, reason
               FROM research_links WHERE run_id = ? AND assumption_id = ? AND source_id = ?""",
            (run_id, assumption_id, source_id),
        ).fetchone() if link is None else None
        if link is None and stored_link is None:
            raise ValueError("This evidence link does not belong to the saved analysis.")
        previous = next((row for row in _load_evidence_reviews(db, run_id)
                         if row["assumption_id"] == assumption_id and row["source_id"] == source_id), None)
        if previous and all(previous.get(key) == value for key, value in record.items()):
            if verdict != "accept":
                return dict(previous)
            last = db.execute(
                """SELECT detail, status FROM experiment_suggestions WHERE run_id = ?
                   AND assumption_id = ? AND source_id = ? ORDER BY id DESC LIMIT 1""",
                (run_id, assumption_id, source_id),
            ).fetchone()
            prior_input = json.loads(last["detail"])["review_input"] if last else {}
            if last and last["status"] != "superseded" and {"evidence_fit": "unassessed", **prior_input} == inputs:
                return dict(previous)
        record["updated_at"] = _now()
        db.execute(
            """INSERT INTO evidence_reviews
               (run_id, assumption_id, source_id, verdict, note, updated_at)
               VALUES (:run_id, :assumption_id, :source_id, :verdict, :note, :updated_at)
               ON CONFLICT (run_id, assumption_id, source_id) DO UPDATE SET
               verdict = excluded.verdict, note = excluded.note, updated_at = excluded.updated_at""",
            {"run_id": run_id, **record},
        )
        db.execute(
            """INSERT INTO evidence_review_scope (run_id, assumption_id, source_id, evidence_fit)
               VALUES (?, ?, ?, ?) ON CONFLICT (run_id, assumption_id, source_id) DO UPDATE
               SET evidence_fit = excluded.evidence_fit""", (run_id, assumption_id, source_id, evidence_fit),
        )
        _record_activity(db, run_id, "evidence_review", record["updated_at"], {
            "assumption_id": assumption_id, "source_id": source_id, "verdict": verdict,
            "previous_verdict": previous["verdict"] if previous else None,
            "note": record["note"], "previous_note": previous["note"] if previous else None,
            "evidence_fit": evidence_fit, "previous_evidence_fit": previous.get("evidence_fit") if previous else None,
        })
        _supersede_experiment_suggestions(db, run_id, "A newer evidence review is available.", record["updated_at"])
        if verdict == "accept":
            _record_experiment_suggestion(db, run_id, report, record, inputs)
    return record


def _active_plan(db: sqlite3.Connection, run_id: int, report: dict) -> tuple[int | None, dict | None, str]:
    latest = db.execute(
        "SELECT id, plan, outcome FROM followup_experiments WHERE run_id = ? ORDER BY id DESC LIMIT 1",
        (run_id,),
    ).fetchone()
    if latest:
        experiment_id, plan, outcome = latest
        return experiment_id, json.loads(plan), (_decode_followup_outcome(outcome) or {}).get("status", "planned")
    outcome = db.execute("SELECT status FROM experiment_outcomes WHERE run_id = ?", (run_id,)).fetchone()
    plan = report.get("experiment") or _load_founder_plan(db, run_id)
    return None, plan, outcome[0] if outcome else "planned"


def _record_experiment_suggestion(db: sqlite3.Connection, run_id: int, report: dict, review: dict, inputs: dict) -> None:
    from .experiment_suggestions import suggest_experiment
    from .priorities import current_assumptions, read_priority_updates

    sources = db.execute("SELECT source FROM research_sources WHERE run_id = ?", (run_id,)).fetchall()
    links = db.execute(
        """SELECT assumption_id, source_id, 'context' AS stance, proposed_stance, reason
           FROM research_links WHERE run_id = ?""", (run_id,),
    ).fetchall()
    current = {**report, "sources": [*report["sources"], *(json.loads(row[0]) for row in sources)],
               "links": [*report["links"], *(dict(row) for row in links)]}
    reviews = _load_evidence_reviews(db, run_id)
    ranked = current_assumptions(current, reviews, read_priority_updates(db, run_id))
    experiment_id, plan, plan_status = _active_plan(db, run_id, report)
    suggestion = suggest_experiment(current, plan, review, plan_status=plan_status, assumptions=ranked, **inputs)
    if suggestion is None:
        return

    status = "kept" if suggestion["action"] == "keep" else "proposed"
    now = review["updated_at"]
    if status == "proposed":
        _founder_experiment(suggestion["after"], ranked)
    detail = {**suggestion, "review_input": inputs}
    cursor = db.execute(
        """INSERT INTO experiment_suggestions
           (run_id, assumption_id, source_id, base_experiment_id, created_at, detail, status)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (run_id, review["assumption_id"], review["source_id"], experiment_id, now,
         json.dumps(detail, ensure_ascii=False), status),
    )
    _record_activity(db, run_id, "experiment_suggestion", now, {
        "suggestion_id": cursor.lastrowid, "assumption_id": review["assumption_id"],
        "source_id": review["source_id"], "action": suggestion["action"], "status": status,
    })


def list_experiment_suggestions(run_id: int, path: Path | None = None) -> list[dict]:
    with closing(connect(path or database_path())) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            """SELECT id, base_experiment_id, created_at, detail, status, followup_id, resolved_at, resolution_reason
               FROM experiment_suggestions WHERE run_id = ? ORDER BY id DESC""", (run_id,),
        ).fetchall()
    suggestions = []
    for row in rows:
        record = dict(row)
        detail = json.loads(record.pop("detail"))
        suggestions.append({**detail, **record})
    return suggestions


def _set_suggestion_resolution(db: sqlite3.Connection, run_id: int, row: sqlite3.Row, status: str,
                               reason: str, now: str, followup_id: int | None = None) -> None:
    db.execute(
        """UPDATE experiment_suggestions SET status = ?, resolution_reason = ?, resolved_at = ?, followup_id = ?
           WHERE run_id = ? AND id = ?""",
        (status, reason, now, followup_id, run_id, row["id"]),
    )
    _record_activity(db, run_id, "suggestion_resolution", now, {
        "suggestion_id": row["id"], "assumption_id": row["assumption_id"], "source_id": row["source_id"],
        "status": status, "reason": reason, "experiment_id": followup_id,
    })


def _supersede_experiment_suggestions(db: sqlite3.Connection, run_id: int, reason: str, now: str) -> None:
    rows = db.execute(
        "SELECT id, assumption_id, source_id FROM experiment_suggestions WHERE run_id = ? AND status = 'proposed'",
        (run_id,),
    )
    for item_id, assumption, source in rows.fetchall():
        _set_suggestion_resolution(db, run_id, {"id": item_id, "assumption_id": assumption, "source_id": source},
                                   "superseded", reason, now)


def resolve_experiment_suggestion(
    run_id: int, suggestion_id: int, decision: str, path: Path | None = None,
) -> dict:
    """Apply a still-current proposal as a new plan, or dismiss it, with history."""
    if decision not in ("apply", "dismiss"):
        raise ValueError("Choose whether to use this suggestion or keep your plan.")
    with closing(connect(path or database_path())) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        report = _require_report(db, run_id)
        row = db.execute(
            "SELECT * FROM experiment_suggestions WHERE run_id = ? AND id = ?", (run_id, suggestion_id),
        ).fetchone()
        if not row or row["status"] != "proposed":
            raise ValueError("This suggestion is no longer available to apply or dismiss.")
        now = _now()
        if decision == "dismiss":
            reason = "Kept the current experiment after reviewing the suggestion."
            _set_suggestion_resolution(db, run_id, row, "dismissed", reason, now)
            return {"status": "dismissed", "followup_id": None}

        detail = json.loads(row["detail"])
        experiment_id, plan, status = _active_plan(db, run_id, report)
        if experiment_id != row["base_experiment_id"] or plan != detail["before"] or status != "planned":
            reason = "The experiment changed after this suggestion was created."
            _set_suggestion_resolution(db, run_id, row, "superseded", reason, now)
            return {"status": "superseded", "followup_id": None}
        followup = _insert_followup_experiment(db, run_id, report, detail["after"], now)
        _set_suggestion_resolution(db, run_id, row, "applied", "Saved as a separate follow-up test.", now, followup["id"])
        _supersede_experiment_suggestions(db, run_id, "An evidence-based follow-up was saved.", now)
        return {"status": "applied", "followup_id": followup["id"]}


def _outcome_values(
    status: str, participants: int | None, qualifying: int | None, notes: str,
    decision: str, provenance: str | None,
) -> dict:
    if status not in OUTCOME_STATUSES or decision not in OUTCOME_DECISIONS:
        raise ValueError("Choose a valid experiment status and decision.")
    if provenance not in (None, "observed", "simulated"):
        raise ValueError(f"Choose {OUTCOME_PROVENANCE_LABELS['observed']} or {OUTCOME_PROVENANCE_LABELS['simulated']}.")
    if (participants, qualifying) != (None, None) and (
        type(participants) is not int or type(qualifying) is not int
        or not 0 <= qualifying <= participants < (1 << 63)
    ):
        raise ValueError("Enter both counts and use whole numbers. Qualifying outcomes cannot exceed total observations.")
    notes = _note(notes, 4_000)
    if status == "completed" and participants is None and not notes:
        raise ValueError("Record the counts or describe the outcome before marking the test complete.")
    return {"status": status, "participants": participants, "qualifying": qualifying, "notes": notes,
            "decision": decision, "provenance": provenance}


def _outcome_record(plan: dict, status: str, participants: int | None, qualifying: int | None,
                    notes: str, decision: str, provenance: str | None, scorecard_csv: bytes | None,
                    previous: dict | None) -> dict:
    card = (previous or {}).get("scorecard")
    if scorecard_csv is not None:
        card = parse_scorecard(plan, scorecard_csv)
        if provenance is None:
            raise ValueError("Label these observations as observed or simulated before saving.")
        if status == "planned":
            raise ValueError("Choose running or completed when saving scorecard observations.")
        participants, qualifying = card["participants"], card["qualifying"]
    elif card and (participants, qualifying, provenance) != (
        card["participants"], card["qualifying"], previous["provenance"]
    ):
        raise ValueError("Upload a corrected scorecard to change its counts or provenance.")
    record = {"assumption_id": plan["assumption_id"],
              **_outcome_values(status, participants, qualifying, notes, decision, provenance)}
    if card:
        if status == "planned":
            raise ValueError("An experiment with saved observations cannot return to Planned.")
        record["scorecard"] = card
    return record


def _outcome_detail(record: dict, previous: dict | None) -> dict:
    details = {key: value for key, value in record.items() if key != "updated_at"}
    return {**details, "previous": previous,
            "previous_status": previous["status"] if previous else None,
            "previous_decision": previous["decision"] if previous else None,
            "previous_provenance": previous.get("provenance") if previous else None}


def save_experiment_outcome(
    run_id: int, status: str, participants: int | None, qualifying: int | None, notes: str = "",
    decision: str = "undecided", path: Path | None = None, *, provenance: str | None = None,
    scorecard_csv: bytes | None = None,
) -> dict:
    """Record labelled results and a founder's decision against the saved test."""
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.row_factory = sqlite3.Row
        report = _require_report(db, run_id)
        experiment = report.get("experiment") or _load_founder_plan(db, run_id)
        if not experiment:
            raise ValueError("This analysis does not have an experiment to track.")
        previous = _load_original_outcome(db, run_id)
        record = _outcome_record(experiment, status, participants, qualifying, notes, decision, provenance,
                                 scorecard_csv, previous)
        if previous and all(previous.get(key) == value for key, value in record.items()):
            return previous
        record["updated_at"] = _now()
        data = json.dumps(record["scorecard"]) if "scorecard" in record else None
        db.execute(
            """INSERT INTO experiment_outcomes
               (run_id, assumption_id, status, participants, qualifying, notes, decision, provenance, updated_at, scorecard)
               VALUES (:run_id, :assumption_id, :status, :participants, :qualifying, :notes, :decision, :provenance, :updated_at, :scorecard)
               ON CONFLICT (run_id) DO UPDATE SET status = excluded.status,
               participants = excluded.participants, qualifying = excluded.qualifying,
               notes = excluded.notes, decision = excluded.decision, provenance = excluded.provenance,
               updated_at = excluded.updated_at, scorecard = excluded.scorecard""",
            {"run_id": run_id, **record, "scorecard": data},
        )
        _record_activity(db, run_id, "experiment_outcome", record["updated_at"], _outcome_detail(record, previous))
        if status != "planned" and _active_plan(db, run_id, report)[0] is None:
            _supersede_experiment_suggestions(db, run_id, "The current experiment has a recorded trial.", record["updated_at"])
    return record


def _decode_followup_outcome(outcome: str | None) -> dict | None:
    return {"provenance": None, **json.loads(outcome)} if outcome else None


def list_followup_experiments(run_id: int, path: Path | None = None) -> list[dict]:
    """Return founder-authored follow-up experiments and their current outcomes, newest first."""
    with closing(connect(path or database_path())) as db:
        rows = db.execute(
            "SELECT id, created_at, plan, outcome FROM followup_experiments WHERE run_id = ? ORDER BY id DESC",
            (run_id,),
        ).fetchall()
    return [{"id": item_id, "created_at": created_at, "plan": json.loads(plan),
             "outcome": _decode_followup_outcome(outcome)} for item_id, created_at, plan, outcome in rows]


def save_followup_experiment(run_id: int, plan: dict, path: Path | None = None) -> dict:
    """Add an independently tracked follow-up with a fixed decision threshold."""
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        created_at = _now()
        result = _insert_followup_experiment(db, run_id, _require_report(db, run_id), plan, created_at)
        _supersede_experiment_suggestions(db, run_id, "A new follow-up test was saved.", created_at)
    return result


def _insert_followup_experiment(db: sqlite3.Connection, run_id: int, report: dict, plan: dict, created_at: str) -> dict:
    assumptions = report.get("assumptions", [])
    if not assumptions:
        raise ValueError("This analysis needs an assumption before you add a follow-up experiment.")
    normalized = _founder_experiment(plan, assumptions)
    if normalized is None:
        raise ValueError("Enter the follow-up plan before saving.")
    count = db.execute("SELECT COUNT(*) FROM followup_experiments WHERE run_id = ?", (run_id,)).fetchone()[0]
    if count >= MAX_FOLLOWUP_EXPERIMENTS:
        raise ValueError(f"This analysis already has {MAX_FOLLOWUP_EXPERIMENTS} follow-up experiments.")
    cursor = db.execute(
        """INSERT INTO followup_experiments (run_id, created_at, plan) VALUES (?, ?, ?)
           ON CONFLICT (run_id, plan) DO NOTHING""",
        (run_id, created_at, json.dumps(normalized, ensure_ascii=False)),
    )
    if not cursor.rowcount:
        raise ValueError("An identical follow-up already exists. Describe what is different about this trial.")
    experiment_id = int(cursor.lastrowid)
    _record_activity(db, run_id, "followup_plan", created_at,
                     {"assumption_id": normalized["assumption_id"], "experiment_id": experiment_id})
    return {"id": experiment_id, "created_at": created_at, "plan": normalized, "outcome": None}


def save_followup_outcome(
    run_id: int, experiment_id: int, status: str, participants: int | None, qualifying: int | None, notes: str = "",
    decision: str = "undecided", path: Path | None = None, *, provenance: str | None = None,
    scorecard_csv: bytes | None = None,
) -> dict:
    """Record observations against the selected follow-up and preserve the original plan."""
    with closing(connect(path or database_path())) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT plan, outcome FROM followup_experiments WHERE run_id = ? AND id = ?", (run_id, experiment_id),
        ).fetchone()
        if row is None:
            raise ValueError("This follow-up experiment does not belong to the saved analysis.")
        plan = json.loads(row[0])
        previous = _decode_followup_outcome(row[1])
        record = _outcome_record(plan, status, participants, qualifying, notes, decision, provenance,
                                 scorecard_csv, previous)
        if previous and all(previous.get(key) == value for key, value in record.items()):
            return previous
        record["updated_at"] = _now()
        db.execute(
            "UPDATE followup_experiments SET outcome = ? WHERE run_id = ? AND id = ?",
            (json.dumps(record, ensure_ascii=False), run_id, experiment_id),
        )
        _record_activity(db, run_id, "followup_outcome", record["updated_at"],
                         {"experiment_id": experiment_id, **_outcome_detail(record, previous)})
        if status != "planned" and _active_plan(db, run_id, _require_report(db, run_id))[0] == experiment_id:
            _supersede_experiment_suggestions(db, run_id, "The current experiment has a recorded trial.", record["updated_at"])
    return record
