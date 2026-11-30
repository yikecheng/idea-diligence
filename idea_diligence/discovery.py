"""Find public discussions, and look for publisher pages when coverage is weak."""

from concurrent.futures import ThreadPoolExecutor
import json
from queue import Empty, Queue
import re
from threading import Lock, Thread
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import Request, build_opener

from .engine import _source_url
from .public_search import PublicSearchError, _RejectRedirects, _clean_query, search_discussions
from .source_evidence import fetch_source_excerpt


WEB_URL = "https://api.mwmbl.org/api/v2/search/"
WEB_PROVIDER = "Mwmbl"
WEB_BUDGET_SECONDS = 11.0
MAX_CANDIDATES = 4
MAX_WEB_HITS = 22
MAX_BODY_BYTES = 400_000
_RATE_LOCK = Lock()
_NEXT_REQUEST = 0.0
_STOPWORDS = {"about", "and", "best", "compare", "docs", "during", "for", "from", "how", "in", "of",
              "official", "on", "or", "our", "the", "this", "to", "use", "using", "with", "your"}
_EXCLUDED_HOSTS = ("news.ycombinator.com", "reddit.com", "wikipedia.org", "medium.com",
                   "substack.com", "quora.com", "g2.com", "capterra.com", "docs.google.com",
                   "drive.google.com", "forms.gle", "dropbox.com", "sharepoint.com",
                   "notion.site", "pastebin.com", "storage.googleapis.com")
_QUERY_MODIFIERS = {
    "app", "automatic", "data", "documentation", "map", "monitoring", "online", "platform",
    "software", "system", "tracking", "website",
}
# Expand only common alternate names for the same subject. A publisher label
# never lets a result skip the topic check.
_TOPIC_ALIASES = (
    ("alteration", "repair", "tailoring", "mending"),
    ("borrow", "borrowing", "lend", "lending", "loan"),
    ("caption", "subtitle", "transcript", "transcription"),
    ("clothing", "clothes", "garment", "apparel"),
    ("closure", "closed"),
    ("course", "teaching", "classroom", "instructor", "semester", "assignment", "student"),
    ("energy", "electricity", "power", "watt", "kwh"),
    ("refrigeration", "refrigerator", "fridge"),
    ("restaurant", "dining", "cafeteria", "canteen", "cafe", "café"),
    ("sensor", "meter", "logger", "probe"),
    ("street", "road", "roadway"),
)
_CONCEPTS = {word: group[0] for group in _TOPIC_ALIASES for word in group}
_SEARCH_ALTERNATIVES = {
    "alteration": "alterations", "borrow": "borrow", "caption": "transcripts",
    "course": "course", "energy": "power", "refrigeration": "refrigerator",
    "restaurant": "dining", "sensor": "meter",
}
_TOPIC_PHRASES = {
    r"\bnew york city\b": "nyc", r"\bteaching assistants?\b": "teaching",
}
_WEB_VARIANT_LIMIT = 4
_PAGE_TIME_RESERVE = 2.5
_RESOURCE_PATH = re.compile(r"/(?:products?|solutions?|services?|support|resources|learn|manuals?|policies|accessibility)(?:[/_.-]|$)", re.I)

FALLBACK_REASONS = {
    "no_discussion_results": "Hacker News returned no discussions.",
    "low_discussion_relevance": "The returned discussion titles missed the main topic.",
    "discussion_unavailable": "Hacker News search was unavailable.",
    "relevant_discussion_present": "A discussion title matched the main topic.",
}


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _keywords(text: str) -> list[str]:
    for pattern, replacement in _TOPIC_PHRASES.items():
        text = re.sub(pattern, replacement, text, flags=re.I)
    return list(dict.fromkeys(word for word in re.findall(r"[^\W_]+", text.casefold())
                              if len(word) >= 2 and word not in _STOPWORDS))


def _concept(word: str) -> str:
    # Handle group spellings such as "clothes" before plural normalization.
    singular = _stem(word)
    return _CONCEPTS.get(word, _CONCEPTS.get(singular, singular))


def _focus(terms: list[str]) -> list[str]:
    subjects = [term for term in terms if _stem(term) not in _QUERY_MODIFIERS]
    representatives = {}
    for term in subjects if len(subjects) > 1 else terms:
        representatives.setdefault(_concept(term), term)
    return list(representatives.values())


def _matches(text: str, terms: list[str]) -> list[str]:
    available = {_concept(word) for word in _keywords(text)}
    return [term for term in terms if _concept(term) in available]


def _on_topic(matched: list[str], focus: list[str]) -> bool:
    if not focus:
        return False
    # Preserve both ends of a compound topic. For longer searches, tolerate
    # one missing qualifier while keeping those endpoints.
    coverage = len(set(focus).intersection(matched))
    minimum = len(focus) if len(focus) <= 4 else len(focus) - 1
    return coverage >= minimum and focus[0] in matched and focus[-1] in matched


def _web_queries(search: str, focus: list[str]) -> list[str]:
    if len(focus) < 2:
        return [search]
    # Keep the specialty or audience terms when removing descriptive wording.
    # Search alternative terms separately rather than stuffing the query.
    alternative = [_SEARCH_ALTERNATIVES.get(_concept(term), term) for term in focus]
    variants = [search, " ".join(focus), " ".join(alternative)]
    if len(focus) > 2:
        variants.append(" ".join((focus[0], focus[-1])))
    if len(focus) == 2:
        variants.append(" ".join(reversed(alternative)))
    variants.append(" ".join([*focus, "documentation"]))
    unique = {}
    for variant in variants:
        unique.setdefault(variant.casefold(), variant)
    return list(unique.values())[:_WEB_VARIANT_LIMIT]


def _check_discussions(leads: list[dict], terms: list[str]) -> list[dict]:
    focus = _focus(terms)
    checks = []
    for lead in leads:
        matched = _matches(lead["title"], terms)
        direct = _on_topic(matched, focus)
        relevance = "topic_match" if direct else "adjacent" if matched else "off_topic"
        checks.append({"url": lead["url"], "relevance": relevance, "matched": matched})
    return checks


def _reserve_request(deadline: float) -> None:
    global _NEXT_REQUEST
    if not _RATE_LOCK.acquire(timeout=max(0.0, deadline - monotonic())):
        raise PublicSearchError("The public web search queue reached its time limit.")
    try:
        wait = max(0.0, _NEXT_REQUEST - monotonic())
        if monotonic() + wait >= deadline:
            raise PublicSearchError("The public web search queue reached its time limit.")
        if wait:
            sleep(wait)
        _NEXT_REQUEST = monotonic() + 1.05
    finally:
        _RATE_LOCK.release()


def _web_hits(query: str, timeout: float) -> list[dict]:
    if timeout <= 0:
        raise PublicSearchError("The public web lookup reached its time limit.")
    deadline = monotonic() + timeout
    output: Queue = Queue(maxsize=1)

    def search() -> None:
        try:
            _reserve_request(deadline)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise PublicSearchError("The public web lookup reached its time limit.")
            request = Request(WEB_URL + "?" + urlencode({"q": query}),
                              headers={"Accept": "application/json", "User-Agent": "IdeaDiligence/1.1"})
            with build_opener(_RejectRedirects).open(request, timeout=remaining) as response:
                raw = response.read(MAX_BODY_BYTES + 1)
            if len(raw) > MAX_BODY_BYTES:
                raise PublicSearchError("The web provider returned a response beyond the workspace limit.")
            payload = json.loads(raw)
            if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                raise PublicSearchError("The web provider returned an unexpected result format.")
            output.put([hit for hit in payload["results"][:MAX_WEB_HITS] if isinstance(hit, dict)])
        except PublicSearchError as error:
            output.put(error)
        except HTTPError as error:
            status = error.code
            error.close()
            message = ("Mwmbl reached its public rate or usage limit (HTTP 429)." if status == 429
                       else f"Mwmbl returned HTTP {status}.")
            output.put(PublicSearchError(message))
        except (OSError, URLError, ValueError, RecursionError):
            output.put(PublicSearchError("The public web search provider could not be reached or read."))

    Thread(target=search, daemon=True).start()
    try:
        reply = output.get(timeout=timeout)
    except Empty:
        raise PublicSearchError("The public web lookup reached its time limit.") from None
    if isinstance(reply, PublicSearchError):
        raise reply
    return reply


def publisher_hint(url: str) -> str | None:
    """Classify a candidate surface without claiming the publisher's identity."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.username is not None or parts.port not in (None, 443):
            return None
    except (TypeError, ValueError):
        return None
    if not host or any(host == blocked or host.endswith("." + blocked) for blocked in _EXCLUDED_HOSTS):
        return None
    if host.endswith((".gov", ".gov.uk", ".gov.au", ".gouv.fr")) or host == "nyc.gov":
        return "Government website"
    if host.endswith((".edu", ".edu.au", ".ac.uk", ".ac.jp")):
        return "University website"
    if (host.startswith(("docs.", "help.", "support.", "developers.", "developer.")) or host.endswith(".readthedocs.io")
            or re.search(r"/(?:docs|documentation|help|support|developers|faq)(?:/|$)", parts.path, re.I)):
        return "Documentation or support"
    if host in ("github.com", "gitlab.com", "codeberg.org"):
        return "Project repository"
    return "Publisher website candidate"


def _rank_web_hits(hits: list[dict], terms: list[str]) -> list[dict]:
    focus = _focus(terms)
    candidates = {}
    for hit in hits:
        url, title = hit.get("url"), hit.get("title")
        if not isinstance(title, str) or not isinstance(url, str) or len(url) > 2000:
            continue
        url = _source_url(url)
        if not url:
            continue
        label = publisher_hint(url)
        if not label:
            continue
        snippet = hit.get("content")
        snippet = snippet[:650] if isinstance(snippet, str) else ""
        parts = urlsplit(url)
        # URLs help distinguish real operator pages when the index omits the
        # snippet. Split search delimiters and CamelCase brand components.
        location = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", unquote(parts.netloc + parts.path))
        keywords = _matches(f"{title} {snippet} {location}", terms)
        if not _on_topic(keywords, focus):
            continue
        host = parts.hostname.removeprefix("www.")
        if label == "Publisher website candidate":
            # Shared files, dated editorial stories and generic landing pages are
            # poor defaults. Prefer a publisher's named site or product resources.
            brand = host.split(".")[0].replace("-", "")
            title_text = re.sub(r"[^\w]", "", title.casefold())
            named_site = len(brand) >= 4 and brand in title_text and host not in title.casefold()
            resource = _RESOURCE_PATH.search(parts.path) is not None
            if not (named_site or resource) or re.search(r"/20\d{2}(?:/|[-_])", parts.path):
                continue
        identity = (host, parts.path.rstrip("/"), parts.query)
        title_matches = _matches(title, focus)
        rank = (_on_topic(title_matches, focus), len(title_matches), label != "Publisher website candidate",
                len(set(focus).intersection(keywords)), len(keywords))
        if identity not in candidates or rank > candidates[identity]["rank"]:
            candidates[identity] = {"url": url, "title": " ".join(title.split())[:160], "rank": rank,
                                    "matched": keywords, "publisher_hint": label, "snippet": snippet}
    ranked = sorted(candidates.values(), key=lambda row: row["rank"], reverse=True)
    preferred, deferred = [], []
    domains = set()
    for candidate in ranked:
        host = urlsplit(candidate["url"]).hostname.removeprefix("www.")
        (deferred if host in domains else preferred).append(candidate)
        domains.add(host)
    return [*preferred, *deferred][:MAX_CANDIDATES]


def _collect_pages(hits: list[dict], query: str, deadline: float) -> list[dict]:
    if not hits or monotonic() >= deadline:
        return []

    def inspect(hit: dict) -> dict:
        remaining = min(3.5, max(0.0, deadline - monotonic()))
        try:
            page = fetch_source_excerpt(hit["url"], query, timeout=remaining) if remaining else None
        except (OSError, ValueError):
            page = None
        fields = {"publisher_hint": hit["publisher_hint"], "matched": hit["matched"], "provider": WEB_PROVIDER}
        if page:
            return {**page, **fields, "fetch_status": "passage"}
        return {
            "kind": "primary_source_candidate", "url": hit["url"], "title": hit["title"],
            "passage": "", "search_snippet": hit["snippet"], "fetch_status": "link_only", **fields,
        }

    with ThreadPoolExecutor(max_workers=len(hits)) as pool:
        return list(pool.map(inspect, hits))


def discover_public_sources(query: str, *, discussion_results: list[dict] | None = None) -> dict:
    """Use public keywords only. Search candidates require founder review."""
    search = _clean_query(query)
    terms = _keywords(search)
    discussion_error = None
    try:
        leads = search_discussions(search) if discussion_results is None else discussion_results
    except PublicSearchError as error:
        discussion_error = str(error)
        leads = []
    checks = _check_discussions(leads, terms)
    result = {"query": search, "leads": leads, "lead_checks": checks, "candidates": []}
    fallback = {"triggered": False, "reason": "relevant_discussion_present", "attempts": [],
                "discussion_error": discussion_error}
    result["fallback"] = fallback
    if any(check["relevance"] == "topic_match" for check in checks):
        return result
    reason = "discussion_unavailable" if discussion_error else "low_discussion_relevance" if leads else "no_discussion_results"
    fallback.update(triggered=True, reason=reason)
    deadline = monotonic() + WEB_BUDGET_SECONDS
    hits = []
    ranked = []
    for variant in _web_queries(search, _focus(terms)):
        began = monotonic()
        remaining = deadline - _PAGE_TIME_RESERVE - began
        if remaining <= 0:
            break
        try:
            batch = _web_hits(variant, min(4.0, remaining))
        except PublicSearchError as error:
            fallback["attempts"].append({"provider": WEB_PROVIDER, "query": variant, "error": str(error),
                                         "elapsed_seconds": round(monotonic() - began, 3)})
            if "HTTP 429" in str(error):
                break
        else:
            hits.extend(batch)
            ranked = _rank_web_hits(hits, terms)
            fallback["attempts"].append({"provider": WEB_PROVIDER, "query": variant, "returned": len(batch),
                                         "retained": len(ranked), "elapsed_seconds": round(monotonic() - began, 3)})
            if len({urlsplit(row["url"]).hostname.removeprefix("www.") for row in ranked}) >= 2:
                break
    result["candidates"] = _collect_pages(ranked, search, deadline)
    return result
