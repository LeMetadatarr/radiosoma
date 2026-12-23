"""An error raises, an empty list means nothing, and each request has a timeout. No network."""
import pytest
import requests

import radiosoma
from radiosoma import SomaFmError, get_recent_tracks, get_stations


class Session(requests.Session):
    def __init__(self, body, status=200):
        super().__init__()
        self.body, self.status, self.timeouts = body, status, []

    def send(self, request, **kwargs):
        self.timeouts.append(kwargs.get("timeout"))
        resp = requests.Response()
        resp.status_code, resp._content, resp.encoding = self.status, self.body.encode(), "utf-8"
        return resp


CALLS = {"stations": lambda **kw: list(get_stations(**kw)), "tracks": lambda **kw: get_recent_tracks("x", **kw)}
EMPTY = {"stations": "<channels></channels>", "tracks": "<songs/>"}


@pytest.mark.parametrize("status", [404, 500])
@pytest.mark.parametrize("call", CALLS)
def test_an_http_error_raises(call, status):
    with pytest.raises(requests.HTTPError):
        CALLS[call](session=Session(EMPTY[call], status))


@pytest.mark.parametrize("body", ["<html><body>down</body></html>", "<not xml", "",
                                  "<channels><station/></channels>", '<songs id="x"><track/></songs>',
                                  '<songs id="x">down</songs>'],
                         ids=["html", "cut", "blank", "layout", "layout with attribute", "text"])
@pytest.mark.parametrize("call", CALLS)
def test_another_page_raises(call, body):
    with pytest.raises(SomaFmError):
        CALLS[call](session=Session(body))


# the root that the site sends, with its attribute
REAL_ROOT = {"stations": '<channels id="all">\n</channels>', "tracks": '<songs id="groovesalad">\n</songs>'}


@pytest.mark.parametrize("feeds", [EMPTY, REAL_ROOT], ids=["bare", "attribute"])
@pytest.mark.parametrize("call", CALLS)
def test_an_empty_feed_is_an_empty_list(call, feeds):
    assert CALLS[call](session=Session(feeds[call])) == []


@pytest.mark.parametrize("call", CALLS)
def test_the_timeout(call, monkeypatch):
    session = Session(EMPTY[call])
    CALLS[call](session=session)
    monkeypatch.setattr(radiosoma, "TIMEOUT", 5)
    CALLS[call](session=session)
    session.timeout = 7
    CALLS[call](session=session)
    CALLS[call](session=session, timeout=2)
    assert session.timeouts == [30, 5, 7, 2]


@pytest.mark.parametrize("call", CALLS)
def test_a_timeout_set_in_the_request_of_the_session_stands(call):
    class Own(Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault("timeout", 20)
            return super().request(*args, **kwargs)

    session = Own(EMPTY[call])
    CALLS[call](session=session)
    assert session.timeouts == [20]
