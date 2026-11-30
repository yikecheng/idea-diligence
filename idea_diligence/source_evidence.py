"""Read short, attributable excerpts from public HTTPS pages."""

from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
import http.client
import ipaddress
import math
from queue import Empty, Queue
import re
import socket
import ssl
from threading import BoundedSemaphore, Thread, Timer
from time import monotonic
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit

from .engine import _source_url


MAX_PAGE_BYTES = 512 * 1024
MAX_TIMEOUT_SECONDS = 6.0
MAX_EXCERPT_WORDS = 24
_FETCH_SLOTS = BoundedSemaphore(8)
_SKIP_TAGS = {
    "aside", "dialog", "footer", "form", "header", "iframe", "nav", "noscript",
    "script", "style", "svg", "template", "textarea",
}
_VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
_PASSAGE_TAGS = {"p", "li", "dd", "blockquote", "td"}
_LOGIN_PATH = re.compile(r"(?:^|/)(?:log[-_]?in|sign[-_]?in|auth|oauth2?|sso|checkout)(?:[./]|$)", re.I)
_LOGIN_TITLE = re.compile(r"^(?:log\s*in|sign\s*in|access denied|just a moment|verify (?:that )?you are human)\b", re.I)
_PAYWALL = re.compile(r'"isAccessibleForFree"\s*:\s*(?:false|"false")', re.I)
_NAVIGATION_COPY = re.compile(
    r"^(?:click here\b|learn more(?: about)?\b|read more(?: about)?\b|new to\b|"
    r"(?:sign|log) in(?: to| here| now)?\b|(?:ready to )?get started\b|view (?:all|details)\b)", re.I,
)
_NAT64_NETWORKS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
_PRIVATE_PARAMS = {"access_token", "api_key", "apikey", "credential", "password", "session", "signature", "token"}
_STOP_WORDS = set(
    "about after and are can could documentation find for from guide have how into official of page product "
    "software support than that the their these this those through to using with would your".split()
)


def _public_https_url(url: str) -> str:
    if not isinstance(url, str) or len(url) > 2_000 or not _source_url(url):
        return ""
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii")
    if parts.scheme != "https" or parts.port not in (None, 443):
        return ""
    if host.split(".")[0] in {"account", "accounts", "auth", "login", "signin", "sso"}:
        return ""
    if _LOGIN_PATH.search(unquote(parts.path)):
        return ""
    if _PRIVATE_PARAMS.intersection(key.casefold() for key, _ in parse_qsl(parts.query, keep_blank_values=True)):
        return ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return urlunsplit(("https", host, parts.path or "/", parts.query, ""))
    return ""


def _public_addresses(host: str) -> list[tuple]:
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    if not addresses:
        raise OSError("No addresses for this hostname.")
    for family, _, _, _, endpoint in addresses:
        if family not in (socket.AF_INET, socket.AF_INET6):
            raise OSError("Unsupported address family.")
        ip = ipaddress.ip_address(endpoint[0])
        if isinstance(ip, ipaddress.IPv6Address):
            if (ip.is_site_local or ip.teredo or any(ip in network for network in _NAT64_NETWORKS)
                    or (ip.sixtofour and not ip.sixtofour.is_global)):
                raise OSError("Local or translated hostname address.")
            if ip.ipv4_mapped:
                ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise OSError("Hostname must resolve only to public addresses.")
    return sorted(addresses, key=lambda address: address[0] != socket.AF_INET)


def _remaining(deadline: float) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError("Page request time limit reached.")
    return seconds


def _connect(host: str, deadline: float) -> ssl.SSLSocket:
    addresses = _public_addresses(host)
    context = ssl.create_default_context()
    for family, kind, protocol, _, endpoint in addresses[:3]:
        raw = socket.socket(family, kind, protocol)
        try:
            raw.settimeout(min(1.4, _remaining(deadline)))
            raw.connect(endpoint)
            raw.settimeout(_remaining(deadline))
            # No second resolution occurs; the TLS peer still proves the original hostname.
            return context.wrap_socket(raw, server_hostname=host)
        except OSError:
            raw.close()
    raise OSError("Public HTTPS connection failed.")


def _shutdown(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _request_page(url: str, deadline: float) -> tuple[str, str]:
    """Return the HTML or a redirect destination, with at most one outbound request."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    tls = _connect(host, deadline)
    client = http.client.HTTPConnection(host)
    client.sock = tls
    timer = Timer(max(0.0, deadline - monotonic()), _shutdown, args=(tls,))
    timer.daemon = True
    timer.start()
    try:
        target = quote(urlunsplit(("", "", parts.path, parts.query, "")), safe="/%?=&-._~!$'()*+,;:@[]")
        client.request("GET", target, headers={
            "Host": host, "Accept": "text/html, application/xhtml+xml", "Accept-Encoding": "identity",
            "Connection": "close", "User-Agent": "IdeaDiligence/1.0 public-document research",
        })
        with client.getresponse() as response:
            if response.status in (301, 302, 303, 307, 308):
                return "", response.getheader("Location", "")
            if response.status != 200:
                return "", ""
            if {"noindex", "nosnippet"}.intersection(re.findall(r"[a-z]+", response.getheader("X-Robots-Tag", "").lower())):
                return "", ""
            mime = response.headers.get_content_type()
            if mime not in ("text/html", "application/xhtml+xml") or response.getheader("Content-Encoding", "identity").lower() != "identity":
                return "", ""
            # Complete paragraphs read within the size limit remain quotable.
            body = response.read(MAX_PAGE_BYTES)
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                return body.decode(charset, errors="replace"), ""
            except LookupError:
                return body.decode("utf-8", errors="replace"), ""
    finally:
        timer.cancel()
        client.close()
        tls.close()


def _fetch(url: str, query: str, deadline: float) -> dict[str, str] | None:
    original = urlsplit(url).hostname or ""
    seen = set()
    for _ in range(3):
        if url in seen:
            break
        seen.add(url)
        html, location = _request_page(url, deadline)
        if html:
            return extract_source_excerpt(html, url, query)
        if not location:
            break
        destination = _public_https_url(urljoin(url, location))
        host = (urlsplit(destination).hostname or "").removeprefix("www.")
        if not destination or host != original.removeprefix("www."):
            break
        url = destination
    return None


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden: list[str] = []
        self.tag = ""
        self.text: list[str] = []
        self.title = ""
        self.heading = ""
        self.publisher = ""
        self.restricted = False
        self.passages: list[str] = []

    def handle_starttag(self, tag, attrs):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.append(tag)
            return
        values = dict(attrs)
        hidden = "hidden" in values or (values.get("aria-hidden") or "").lower() == "true"
        inline_style = re.sub(r"\s+", "", values.get("style") or "").lower()
        if tag not in _VOID_TAGS and (tag in _SKIP_TAGS or hidden or "display:none" in inline_style or "visibility:hidden" in inline_style):
            self.hidden.append(tag)
            return
        if tag == "meta":
            content = values.get("content") or ""
            if values.get("property") == "og:site_name":
                self.publisher = content
            if (values.get("name") or "").lower() == "robots":
                self.restricted |= bool({"noindex", "nosnippet"}.intersection(re.findall(r"[a-z]+", content.lower())))
            if (values.get("itemprop") or "").lower() == "isaccessibleforfree" and content.lower() == "false":
                self.restricted = True
            return
        if tag == "br" and self.tag:
            self.text.append(" ")
        elif tag in _PASSAGE_TAGS or tag in ("title", "h1"):
            self._save()
            self.tag = tag

    def handle_data(self, data):
        if self.tag and not self.hidden:
            self.text.append(data)

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag == self.tag:
            self._save()

    def _save(self):
        value = " ".join("".join(self.text).split())
        if self.tag == "title" and not self.title:
            self.title = value
        elif self.tag == "h1" and not self.heading:
            self.heading = value
        elif 32 <= len(value) <= 2_500 and "\ufffd" not in value:
            self.passages.append(value)
        self.tag = ""
        self.text.clear()


def _topic_tokens(value: str) -> set[str]:
    tokens = re.findall(r"[^\W_]+", value.casefold())
    return {
        word[:-3] + "y" if word.endswith("ies") else word.removesuffix("s")
        for word in tokens if len(word) >= 3 and word not in _STOP_WORDS
    }


def _best_excerpt(passages: list[str], query: str) -> str:
    terms = _topic_tokens(query)
    if not terms:
        return ""
    best, best_score = "", (0, 0, 0)
    for paragraph in passages:
        if not _topic_tokens(paragraph).intersection(terms):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
            words = sentence.split()
            if len(words) < 6 or sentence.endswith("?") or _NAVIGATION_COPY.search(sentence):
                continue
            complete = sentence.endswith((".", "!")) and len(words) <= MAX_EXCERPT_WORDS
            if not complete and len(words) < 10:
                continue
            starts = range(1 + max(0, len(words) - MAX_EXCERPT_WORDS))
            for start in starts:
                excerpt = " ".join(words[start:start + MAX_EXCERPT_WORDS])
                if len(excerpt) < 32:
                    continue
                hits = len(_topic_tokens(excerpt).intersection(terms))
                score = (hits, complete, min(16, len(words)) if complete else 0)
                if hits and score > best_score:
                    best, best_score = excerpt, score
    return best


def extract_source_excerpt(html: str, url: str, query: str) -> dict[str, str] | None:
    """Extract a whitespace-normalized, contiguous quote from page text."""
    public_url = _public_https_url(url)
    if not public_url or _PAYWALL.search(html):
        return None
    page = _Page()
    page.feed(html)
    page.close()
    title = page.heading or page.title
    if not title or page.restricted or any(_LOGIN_TITLE.search(value) for value in (title, page.title)):
        return None
    passage = _best_excerpt(page.passages, query)
    if not passage:
        return None
    return {
        "url": public_url, "title": title[:160], "passage": passage,
        "kind": "primary_source_candidate", "retrieved_at": datetime.now(timezone.utc).date().isoformat(),
        "publisher_hint": " ".join(page.publisher.split())[:100] or (urlsplit(public_url).hostname or ""),
    }


def fetch_source_excerpt(url: str, query: str, *, timeout: float = 3.5) -> dict[str, str] | None:
    """Fetch a public page directly, including the time spent on DNS in the deadline."""
    public_url = _public_https_url(url)
    if not public_url or not _topic_tokens(query) or not math.isfinite(timeout) or timeout <= 0:
        return None
    if not _FETCH_SLOTS.acquire(blocking=False):
        return None
    deadline = monotonic() + min(timeout, MAX_TIMEOUT_SECONDS)
    result: Queue[dict[str, str] | None] = Queue(maxsize=1)

    def read() -> None:
        try:
            result.put(_fetch(public_url, query, deadline))
        except (http.client.HTTPException, OSError, ValueError, RecursionError):
            result.put(None)
        finally:
            _FETCH_SLOTS.release()

    Thread(target=read, daemon=True).start()
    try:
        return result.get(timeout=_remaining(deadline))
    except (Empty, TimeoutError):
        return None
