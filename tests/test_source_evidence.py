from email.message import Message
import socket
from threading import Event

import pytest

from idea_diligence import source_evidence as evidence


URL = "https://docs.example.org/features"
QUERY = "power alerts"
PAGE = """<!doctype html>
<html>
  <head>
    <title>Features | Example</title>
    <meta property="og:site_name" content="Example Manuals">
  </head>
  <body>
    <main>
      <h1>Power monitoring</h1>
      <nav><p>Power alerts navigation only and should never be quoted.</p></nav>
      <div aria-hidden="true"><p>Power alerts in inaccessible boilerplate.</p></div>
      <p>Enable <strong>power alerts</strong> to get a notification when readings are interrupted &amp; resume.</p>
    </main>
  </body>
</html>"""


def address(ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    endpoint = (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443)
    return family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", endpoint


def test_excerpt_uses_page_quote_and_public_provenance():
    actual = evidence.extract_source_excerpt(PAGE, URL + "#alerts", QUERY)
    assert actual["url"] == URL
    assert actual["title"] == "Power monitoring"
    assert actual["publisher_hint"] == "Example Manuals"
    assert actual["kind"] == "primary_source_candidate"
    assert actual["passage"] == "Enable power alerts to get a notification when readings are interrupted & resume."
    assert actual["retrieved_at"]
    assert evidence.extract_source_excerpt(PAGE, URL, "community tool library") is None


def test_excerpt_is_a_short_contiguous_piece_of_a_long_paragraph():
    paragraph = " ".join(["installation"] * 24 + ["power", "alerts"] + ["settings"] * 24)
    html = f"<title>Manual</title><p>{paragraph}.</p>"
    result = evidence.extract_source_excerpt(html, URL, QUERY)
    assert len(result["passage"].split()) <= evidence.MAX_EXCERPT_WORDS
    assert "power alerts" in result["passage"]
    assert result["passage"] in paragraph


def test_portal_question_isnt_a_quote_for_office_hours_queue():
    portal = "<title>Remote Office Hours Queue</title><p>New to the Remote Office Hours Queue?</p>"
    queue = "https://officehours.it.umich.edu/"
    query = "office hours queue teaching assistants"
    assert evidence.extract_source_excerpt(portal, queue, query) is None

    factual_sentence = "Students wait in a virtual queue until a teaching assistant is available."
    result = evidence.extract_source_excerpt(portal + f"<p>{factual_sentence}</p>", queue, query)
    assert result["passage"] == factual_sentence


@pytest.mark.parametrize("restriction", [
    '<meta name="robots" content="nosnippet">',
    '<meta itemprop="isAccessibleForFree" content="false">',
    '<script type="application/ld+json">{"isAccessibleForFree": false}</script>',
])
def test_page_restrictions_are_respected(restriction):
    assert evidence.extract_source_excerpt(PAGE.replace("</head>", restriction + "</head>"), URL, QUERY) is None


def test_sign_in_page_is_not_a_source():
    assert evidence.extract_source_excerpt(PAGE.replace("Features | Example", "Sign in to Example"), URL, QUERY) is None


@pytest.mark.parametrize("invalid", [
    "http://docs.example.org/features",
    "https://localhost/alerts",
    "https://docs.example.org.internal/features",
    "https://127.0.0.1/features",
    "https://docs.example.org:8080/features",
    "https://login.example.org/features",
    "https://docs.example.org/sign-in?next=features",
    "https://docs.example.org/features?token=login",
])
def test_invalid_source_never_starts_a_network_call(monkeypatch, invalid):
    monkeypatch.setattr(evidence, "_fetch", lambda *_: pytest.fail("Unsafe URL reached downloader"))
    assert evidence.fetch_source_excerpt(invalid, QUERY) is None


@pytest.mark.parametrize("unsafe_ip", ["10.0.0.1", "169.254.169.254", "ff02::1", "fec0::1", "::ffff:127.0.0.1", "64:ff9b::a00:1"])
def test_dns_lookup_rejects_mixed_public_and_nonpublic_answers(monkeypatch, unsafe_ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_a, **_kw: [address("93.184.216.34"), address(unsafe_ip)])
    monkeypatch.setattr(socket, "socket", lambda *_: pytest.fail("Unsafe DNS response reached a socket"))
    assert evidence.fetch_source_excerpt(URL, QUERY) is None


def test_tls_is_bound_to_public_resolved_address_and_requested_hostname(monkeypatch):
    recorded = []

    class FakeSocket:
        def settimeout(self, timeout):
            assert 0 < timeout <= 3.5

        def connect(self, endpoint):
            recorded.append(endpoint)

    class FakeSSL:
        def wrap_socket(self, raw, *, server_hostname):
            recorded.append(server_hostname)
            return raw

    def resolve(host, port, **_kwargs):
        recorded.append((host, port))
        return [address("93.184.216.34")]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "socket", lambda *_: FakeSocket())
    monkeypatch.setattr(evidence.ssl, "create_default_context", FakeSSL)
    evidence._connect("docs.example.org", evidence.monotonic() + 2.0)
    assert recorded == [("docs.example.org", 443), ("93.184.216.34", 443), "docs.example.org"]


def test_resolving_a_domain_cannot_extend_the_call_deadline(monkeypatch):
    release_dns, resolver_finished = Event(), Event()

    def resolve(*_arguments, **_kwargs):
        release_dns.wait(1)
        resolver_finished.set()
        raise OSError

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    try:
        assert evidence.fetch_source_excerpt(URL, QUERY, timeout=0.02) is None
        assert not resolver_finished.is_set()
    finally:
        release_dns.set()
        assert resolver_finished.wait(1)


@pytest.mark.parametrize("destination", ["/login", "http://docs.example.org/features", "https://example.net/features"])
def test_redirect_to_another_host_or_restricted_url_stops(monkeypatch, destination):
    calls = []

    def request(url, _deadline):
        calls.append(url)
        return "", destination

    monkeypatch.setattr(evidence, "_request_page", request)
    assert evidence.fetch_source_excerpt(URL, QUERY) is None
    assert calls == [URL]


def test_excerpt_reports_final_same_host_url(monkeypatch):
    def request(url, _deadline):
        return ("", "/docs/power") if url == URL else (PAGE, "")

    monkeypatch.setattr(evidence, "_request_page", request)
    found = evidence.fetch_source_excerpt(URL, QUERY)
    assert found["url"] == "https://docs.example.org/docs/power"


def test_downloader_limits_read_and_ignores_compressed_body(monkeypatch):
    fetched = []

    class FakeSocket:
        def close(self):
            pass

    class Response:
        status = 200

        def __init__(self):
            self.headers = Message()
            self.headers["Content-Type"] = "text/html; charset=utf-8"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def getheader(self, name, default):
            return self.headers.get(name, default)

        def read(self, limit):
            fetched.append(limit)
            return PAGE.encode()

    response = Response()

    class Client:
        def __init__(self, _host):
            self.sock = None

        def request(self, method, target, headers):
            assert method == "GET" and target == "/features"
            assert headers["Accept-Encoding"] == "identity"

        def getresponse(self):
            return response

        def close(self):
            pass

    monkeypatch.setattr(evidence, "_connect", lambda *_: FakeSocket())
    monkeypatch.setattr(evidence.http.client, "HTTPConnection", Client)
    html, _ = evidence._request_page(URL, evidence.monotonic() + 1.0)
    assert html == PAGE
    response.headers["Content-Encoding"] = "gzip"
    assert evidence._request_page(URL, evidence.monotonic() + 1.0) == ("", "")
    assert fetched == [evidence.MAX_PAGE_BYTES]
