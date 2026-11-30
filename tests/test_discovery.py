from idea_diligence import discovery
from idea_diligence.engine import load_demo_brief, run_analysis
from idea_diligence.public_search import PublicSearchError
from idea_diligence.storage import append_research_round, load_research, save_run


def _lead(title, item=1):
    return {"title": title, "url": f"https://news.ycombinator.com/item?id={item}", "passage": "Hacker News",
            "kind": "discussion_lead", "retrieved_at": "2026-11-30"}


def test_matching_discussions_stay_in_discussion_search(monkeypatch):
    def unexpected_call(*_args):
        raise AssertionError("A matching discussion should skip fallback.")

    monkeypatch.setattr(discovery, "_web_hits", unexpected_call)
    result = discovery.discover_public_sources("invoice reminders freelancers", discussion_results=[
        _lead("Show HN: Invoice reminders for freelancers"),
        _lead("Cloud terminal sandbox", 2),
    ])
    assert not result["fallback"]["triggered"]
    assert [row["relevance"] for row in result["lead_checks"]] == ["topic_match", "off_topic"]


def test_poor_hit_triggers_fallback_broadens_and_preserves_fetched_and_link_only(monkeypatch, tmp_path):
    requests = []
    topic = "tool library lending software"
    available = "https://library.example.org/docs/tool-lending"
    link_only = "https://tools.example.edu/tool-library"

    def web_hits(query, _timeout):
        requests.append(query)
        if query == topic:
            return [{"title": "Mortgage lending software", "url": "https://company.example.com/lending"}]
        return [
            {"title": "Tool library lending instructions", "url": available},
            {"title": "Tool Library borrowing catalog", "url": link_only, "content": "Provider snippet only"},
            {"title": "Tool Library", "url": "https://127.0.0.1/"},
            {"title": "Tool library lending instructions", "url": available + "#top"},
        ]

    def fetch_page(url, _query, *, timeout):
        if url == available:
            return {"title": "Tool library lending", "url": url, "kind": "primary_source_candidate",
                    "passage": "Reserve a tool and collect it during staffed hours.", "retrieved_at": "2026-11-30"}
        return None

    monkeypatch.setattr(discovery, "_web_hits", web_hits)
    monkeypatch.setattr(discovery, "fetch_source_excerpt", fetch_page)
    result = discovery.discover_public_sources(topic, discussion_results=[
        _lead("Launch HN: A collaboration tool for software teams"),
    ])
    assert requests == [topic, "tool library lending"]
    assert result["fallback"]["reason"] == "low_discussion_relevance"
    assert [page["fetch_status"] for page in result["candidates"]] == ["passage", "link_only"]
    assert not result["candidates"][1]["passage"]

    db = tmp_path / "run.sqlite3"
    run_id = save_run(run_analysis(load_demo_brief()), db)
    recorded = append_research_round(run_id, topic, result["leads"], db, discovery=result)
    reread = load_research(run_id, db)["rounds"][0]
    assert reread == recorded
    assert reread["discovery"]["candidates"] == result["candidates"]
    assert "links" not in reread


def test_search_keeps_the_specific_context_for_discussions_and_publisher_pages(monkeypatch):
    museum = "https://www.voorlinden.nl/visit/accessibility/"

    def web_hits(query, _timeout):
        if "museum" not in query:
            return []
        return [
            {"title": "For-Hire Vehicle (FHV) Wheelchair Accessibility",
             "url": "https://www.nyc.gov/site/tlc/about/fhv-accessibility.page"},
            {"title": "Accessibility | Voorlinden", "url": museum,
             "content": "The entire museum is accessible for visitors using a wheelchair."},
        ]

    monkeypatch.setattr(discovery, "_web_hits", web_hits)
    monkeypatch.setattr(discovery, "fetch_source_excerpt", lambda *_args, **_kwargs: None)
    result = discovery.discover_public_sources("wheelchair accessibility museum maps", discussion_results=[
        _lead("Wheelchair accessibility at taxicab stands"),
    ])
    assert result["lead_checks"][0]["relevance"] == "adjacent"
    assert result["fallback"]["reason"] == "low_discussion_relevance"
    assert [candidate["url"] for candidate in result["candidates"]] == [museum]
    assert result["fallback"]["attempts"][0]["retained"] == 1


def test_refinement_uses_a_term_a_publisher_would_use_and_tracks_empty_results(monkeypatch):
    queries = []
    topic = "automatic captions transcription podcast"
    apple = "https://podcasters.apple.com/support/5316-transcripts-on-apple-podcasts"

    def web_hits(query, _timeout):
        queries.append(query)
        if query == "podcast transcripts":
            return [{"title": "Transcripts on Apple Podcasts", "url": apple}]
        return []

    monkeypatch.setattr(discovery, "_web_hits", web_hits)
    monkeypatch.setattr(discovery, "fetch_source_excerpt", lambda *_args, **_kwargs: None)
    result = discovery.discover_public_sources(topic, discussion_results=[])
    assert result["fallback"]["reason"] == "no_discussion_results"
    assert queries == [topic, "captions podcast", "transcripts podcast", "podcast transcripts"]
    assert [attempt["returned"] for attempt in result["fallback"]["attempts"]] == [0, 0, 0, 1]
    assert [attempt["retained"] for attempt in result["fallback"]["attempts"]] == [0, 0, 0, 1]
    assert [candidate["url"] for candidate in result["candidates"]] == [apple]


def test_refrigeration_catalog_requires_a_component_and_an_energy_measurement():
    topic = "refrigeration energy monitoring sensor"
    hits = [
        {"title": "Industrial Refrigeration Energy Conservation -- Application Data",
         "url": "https://scholarsmine.mst.edu/umr-mec/206/"},
        {"title": "Refrigerator Temperature Sensor", "url": "https://docs.example.com/fridge-sensor"},
        {"title": "Power meters for refrigeration", "url": "https://docs.example.com/fridge-power-meter"},
    ]
    ranked = discovery._rank_web_hits(hits, discovery._keywords(topic))
    assert [candidate["url"] for candidate in ranked] == [hits[-1]["url"]]


def test_provider_limit_leaves_clear_trace_and_never_retries_429(monkeypatch):
    def unavailable(_query):
        raise PublicSearchError("Temporary HN issue.")

    calls = []

    def rate_limit(query, _timeout):
        calls.append(query)
        raise PublicSearchError("Mwmbl reached its limit (HTTP 429).")

    monkeypatch.setattr(discovery, "search_discussions", unavailable)
    monkeypatch.setattr(discovery, "_web_hits", rate_limit)
    result = discovery.discover_public_sources("cafe food waste")
    assert result["fallback"]["reason"] == "discussion_unavailable"
    assert result["fallback"]["discussion_error"] == "Temporary HN issue."
    assert "429" in result["fallback"]["attempts"][0]["error"]
    assert calls == ["cafe food waste"]
    assert not result["candidates"]
