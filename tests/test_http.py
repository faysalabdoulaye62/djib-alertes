import pytest
import requests

from bot.sources import REGISTRY, build_sources, load_all
from bot.sources.base import HttpClient, RobotsDisallowed


class Resp:
    def __init__(self, status=200, text=""):
        self.status_code = status
        self.text = text
        self.content = text.encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        import json
        return json.loads(self.text)


class FakeSession:
    def __init__(self, robots="", pages=None):
        self.headers = {}
        self.robots = robots
        self.pages = pages or {}
        self.requested = []

    def get(self, url, timeout=None):
        self.requested.append(url)
        if isinstance(self.robots, int):
            return Resp(self.robots)
        return Resp(200, self.robots)

    def request(self, method, url, timeout=None, **kw):
        self.requested.append(url)
        page = self.pages.get(url)
        if isinstance(page, Exception):
            raise page
        if isinstance(page, list):
            page = page.pop(0)
        return page or Resp(404)


def client(session):
    return HttpClient(session=session, sleep=lambda s: None)


def test_user_agent_set():
    s = FakeSession()
    client(s)
    assert "djib-alertes" in s.headers["User-Agent"]


def test_robots_disallow():
    s = FakeSession("User-agent: *\nDisallow: /prive/\n", {"https://a.dj/ok": Resp(200, "ok")})
    c = client(s)
    assert c.get("https://a.dj/ok").text == "ok"
    with pytest.raises(RobotsDisallowed):
        c.get("https://a.dj/prive/page")
    assert s.requested.count("https://a.dj/robots.txt") == 1  # cache


def test_robots_404_means_allowed():
    s = FakeSession(404, {"https://a.dj/x": Resp(200, "x")})
    assert client(s).get("https://a.dj/x").text == "x"


def test_retry_once_on_503_then_success():
    s = FakeSession("", {"https://a.dj/x": [Resp(503), Resp(200, "ok")]})
    assert client(s).get("https://a.dj/x").text == "ok"


def test_gives_up_after_two_attempts():
    s = FakeSession("", {"https://a.dj/x": [Resp(503), Resp(503), Resp(200)]})
    with pytest.raises(requests.HTTPError):
        client(s).get("https://a.dj/x")


def test_connection_error_raised_after_retries():
    s = FakeSession("", {"https://a.dj/x": requests.ConnectionError("down")})
    with pytest.raises(requests.ConnectionError):
        client(s).get("https://a.dj/x")
    assert s.requested.count("https://a.dj/x") == 2


def test_registry_and_build_sources():
    load_all()
    assert "demo" in REGISTRY
    http = client(FakeSession())
    assert build_sources({"sources": {"demo": {"enabled": False}}}, http) == []
    srcs = build_sources({"sources": {"demo": {"enabled": True}}}, http)
    assert [s.name for s in srcs] == ["demo"]
    assert len(srcs[0].fetch()) == 4
    with pytest.raises(SystemExit):
        build_sources({}, http, only=["inexistante"])
