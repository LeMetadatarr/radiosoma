"""The error classes of the client contract. No network."""
import copy
import gzip
import logging
import pickle
import random
from pathlib import Path

import pytest
import requests
import yaml

import radiosoma.errors
from radiosoma import (AccessDenied, NotFound, SomaFmError, SomaFmStation, Unavailable, UnreadableReply,
                       converters, get_recent_tracks, get_stations)

CALLS = {"stations": lambda s: list(get_stations(session=s)),
         "tracks": lambda s: get_recent_tracks("x", session=s)}
FEED = {"stations": '<channels><channel id="a"><title>A</title></channel></channels>',
        "tracks": "<songs><song><title>One</title></song></songs>"}


class Session(requests.Session):
    """Gives one answer after the other; the last one stays."""

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.sent = list(answers), 0

    def get(self, url, **kwargs):
        self.sent += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer


def reply(status=200, body="", headers=None):
    response = requests.Response()
    response.status_code, response.encoding = status, "utf-8"
    response._content = body.encode() if isinstance(body, str) else body
    response.headers.update(headers or {})
    return response


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr("time.sleep", slept.append)
    return slept


def raised(call, session):
    with pytest.raises(SomaFmError) as caught:
        CALLS[call](session)
    return caught.value


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("status, kind", [(500, Unavailable), (503, Unavailable), (429, Unavailable),
                                          (400, Unavailable), (401, AccessDenied), (403, AccessDenied)])
def test_an_http_error(call, status, kind):
    answer = reply(status)
    error = raised(call, Session(answer))
    assert isinstance(error, kind) and isinstance(error, requests.HTTPError)
    assert (error.status, error.retry_after, error.response) == (status, None, answer)


def test_an_unknown_channel_is_not_found():
    error = raised("tracks", Session(reply(404)))
    assert isinstance(error, NotFound) and isinstance(error, requests.HTTPError)
    assert "/songs/x.xml" in str(error)


def test_a_missing_channel_list_is_not_a_miss():
    error = raised("stations", Session(reply(404)))
    assert isinstance(error, Unavailable) and error.status == 404


@pytest.mark.parametrize("call", CALLS)
def test_a_block_page_is_unavailable(call):
    error = raised(call, Session(reply(403, "<html/>", {"Content-Type": "text/html"})))
    assert isinstance(error, Unavailable) and not isinstance(error, AccessDenied)


class CurlError(Exception):
    def __init__(self, msg, code=0, *args):
        super().__init__(msg, *args)
        self.code = code


class CurlTimeout(CurlError, OSError):  # the layout of the curl_cffi errors
    def __init__(self, msg, code=0, response=None):
        super().__init__(msg, code)
        self.response = response


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("cause", [requests.ConnectionError, requests.ConnectTimeout, requests.ReadTimeout,
                                   requests.exceptions.ProxyError, TimeoutError, CurlTimeout,
                                   requests.exceptions.ChunkedEncodingError, requests.exceptions.SSLError,
                                   requests.exceptions.ContentDecodingError, requests.TooManyRedirects])
def test_a_network_error_is_still_that_error(call, cause):
    first = cause("down")
    error = raised(call, Session(first))
    assert isinstance(error, Unavailable) and isinstance(error, cause)
    assert error.__cause__ is first and error.status is None
    if cause is not CurlTimeout:
        _copies(error)


def _copies(error):
    assert str(error) == error.args[0]
    for other in (pickle.loads(pickle.dumps(error)), copy.copy(error), copy.deepcopy(error)):
        assert type(other) is type(error) and str(other) == str(error) and other.status == error.status


@pytest.mark.parametrize("cause", [requests.exceptions.InvalidURL, requests.exceptions.InvalidHeader])
def test_a_malformed_request_is_not_unavailable(cause):
    first = cause("bad")
    with pytest.raises(cause) as caught:
        get_recent_tracks("x", session=Session(first))
    assert caught.value is first


@pytest.mark.parametrize("status, value, seconds", [
    (408, None, None), (503, "120", 120.0), (503, "nan", None), (503, "soon", None), (503, "1.5", None), (503, "1e3", None),
    (503, "Wed, 21 Oct 2015 07:28:00 GMT", 0.0), (429, "inf", None)])
def test_the_attributes_of_a_refusal(status, value, seconds):
    error = raised("tracks", Session(reply(status, headers={"Retry-After": value} if value else {})))
    assert isinstance(error, Unavailable) and (error.status, error.retry_after) == (status, seconds)
    assert isinstance(error.__cause__, requests.HTTPError)
    _copies(error)


def test_not_found_and_unreadable_have_the_attributes():
    missing = raised("tracks", Session(reply(404)))
    assert (missing.status, missing.retry_after) == (404, None)
    other = raised("tracks", Session(reply(200, "<a/>")))
    assert (other.status, other.retry_after, other.response.status_code) == (200, None, 200)
    _copies(missing)
    _copies(other)


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("body", ["<html><body>down</body></html>", "<not xml", "", '<songs id="x">down</songs>'])
def test_another_page_is_unreadable(call, body):
    error = raised(call, Session(reply(200, body)))
    assert isinstance(error, UnreadableReply) and isinstance(error, RuntimeError)
    if body in ("<not xml", ""):
        assert error.__cause__ is not None


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("seconds", ["0", "2", "60"])
def test_a_429_with_a_short_wait_is_asked_again(call, seconds, waits):
    session = Session(reply(429, headers={"Retry-After": seconds}), reply(200, FEED[call]))
    assert len(CALLS[call](session)) == 1
    assert session.sent == 2 and waits == [float(seconds)]


@pytest.mark.parametrize("call", CALLS)
def test_a_429_with_a_long_wait_raises_at_once(call, waits):
    error = raised(call, Session(reply(429, headers={"Retry-After": "61"})))
    assert (error.status, error.retry_after, waits) == (429, 61.0, [])


@pytest.mark.parametrize("call", CALLS)
def test_a_429_that_stays_raises(call, waits):
    session = Session(reply(429, headers={"Retry-After": "1"}))
    assert raised(call, session).status == 429
    assert session.sent == 3 and waits == [1.0, 1.0]


@pytest.mark.parametrize("call, body", [
    ("stations", '<channels><channel/><channel id="a"/><channel>text</channel></channels>'),
    ("tracks", "<songs><song/><song><title>One</title></song></songs>")])
def test_a_bad_item_is_skipped_with_a_warning(call, body, caplog):
    assert len(CALLS[call](Session(reply(200, body)))) == 1
    assert [r.levelno for r in caplog.records].count(logging.WARNING) >= 1


@pytest.mark.parametrize("call, body", [("stations", "<channels><channel/></channels>"),
                                        ("tracks", "<songs><song>x</song></songs>")])
def test_a_feed_of_bad_items_only_is_unreadable(call, body):
    assert isinstance(raised(call, Session(reply(200, body))), UnreadableReply)


def _recorded():
    found = set()
    for path in Path(__file__).parent.glob("cassettes/*/*.yaml"):
        for one in yaml.safe_load(path.read_text())["interactions"]:
            body = one["response"]["body"]["string"]
            body = body if isinstance(body, bytes) else body.encode()
            if body[:2] == b"\x1f\x8b":
                body = gzip.decompress(body)
            for kind, root in (("stations", b"<channels"), ("tracks", b"<songs")):
                if root in body[:200]:
                    found.add((kind, body))
    return sorted(found)


def _mutate(body, rng):
    for _ in range(rng.randint(1, 4)):
        start = rng.randrange(len(body) + 1)
        end = start + rng.randint(1, 200)
        body = rng.choice([
            body[:start],
            body[:start] + body[end:],
            body[:start] + body[start:end] * 2 + body[end:],
            body[:start] + rng.choice([b"<a/>", b"<title><x/></title>", b"<title/>", b"<genre><x/></genre>",
                                       b"</channel><channel>", b"</song><song>", b"&", b"<", b"\xff",
                                       b'<dj a="1">b</dj>', b"<date>x</date>"]) + body[start:],
        ])
    return body


def _use(station):
    """Read each public property and build the records of a station."""
    for name in dir(station):
        if not name.startswith("_"):
            getattr(station, name)
    str(station), repr(station)
    converters.station_to_releases(station)


def test_damaged_replies_give_a_result_or_an_error_of_the_package():
    recorded = _recorded()
    assert {kind for kind, _ in recorded} == {"stations", "tracks"}
    rng = random.Random(20261223)
    for number in range(600):
        kind, body = recorded[number % len(recorded)]
        damaged = _mutate(body, rng)
        try:
            found = CALLS[kind](Session(reply(200, damaged)))
            if kind == "stations":
                for item in found:
                    _use(item)
            else:
                converters.recent_tracks_to_works(found, SomaFmStation({"id": "x"}))
        except SomaFmError:
            pass
        except Exception as exc:
            raise AssertionError(f"reply {number} ({kind}): {exc!r}: {damaged[:300]!r}") from exc


class CurlHTTPError(CurlError, OSError):
    def __init__(self, msg, code=0, response=None):
        super().__init__(msg, code)
        self.response = response


@pytest.mark.parametrize("status", [404, 403, 500])
def test_a_refusal_keeps_the_code_of_curl(status):
    class Refused(requests.Response):
        def raise_for_status(self):
            raise CurlHTTPError("refused", 22, self)

    response = Refused()
    response.status_code = status
    assert raised("tracks", Session(response)).code == 22


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("cause", [requests.exceptions.ChunkedEncodingError, requests.ConnectionError, CurlTimeout])
def test_a_body_that_breaks_is_unavailable(call, cause):
    first = cause("cut")

    class Cut(requests.Response):
        @property
        def text(self):
            raise first

    response = Cut()
    response.status_code = 200
    error = raised(call, Session(response))
    assert isinstance(error, Unavailable) and isinstance(error, cause) and error.__cause__ is first


def test_a_base_that_python_cannot_join_is_left_out():
    cls = radiosoma.errors.also(Unavailable, UnicodeDecodeError)
    assert cls is Unavailable


def test_a_station_without_title_and_id():
    station = SomaFmStation({})
    assert station.title is None and repr(station) == ":"


def test_the_star_import():
    names = {}
    exec("from radiosoma import *", names)
    assert {"default_session", "TIMEOUT", "get_stations", "SomaFmError"} <= set(names)


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("status", [0, 200])
def test_a_transport_error_with_a_reply_below_400_has_no_status(call, status):
    reply_of_curl = requests.Response()
    reply_of_curl.status_code = status

    class Refused(requests.Response):
        def raise_for_status(self):
            raise CurlHTTPError("cut", 18, reply_of_curl)

    response = Refused()
    response.status_code = status
    for answer in (CurlHTTPError("cut", 18, reply_of_curl), response):
        error = raised(call, Session(answer))
        assert isinstance(error, Unavailable) and error.status is None and f"HTTP {status}" not in str(error)


def reply_of(status, headers=True):
    response = requests.Response()
    response.status_code = status
    if not headers:
        response.headers = None
    return response


@pytest.mark.parametrize("call", CALLS)
def test_a_session_that_raises_a_package_error_gives_one_that_pickles(call):
    first = radiosoma.errors.also(Unavailable, requests.Timeout)("inner")
    error = raised(call, Session(first))
    assert isinstance(error, requests.Timeout)
    assert type(pickle.loads(pickle.dumps(error))) is type(error)


@pytest.mark.parametrize("call", CALLS)
def test_errno_is_kept(call):
    error = raised(call, Session(ConnectionResetError(104, "reset")))
    assert isinstance(error, ConnectionResetError) and error.errno == 104 and error.strerror == "reset"


@pytest.mark.parametrize("call", CALLS)
@pytest.mark.parametrize("status,kind", [(302, Unavailable), (401, AccessDenied), (500, Unavailable)])
def test_an_error_of_get_that_carries_a_reply_keeps_it(call, status, kind):
    reply_held = reply_of(status)
    error = raised(call, Session(requests.HTTPError("hook", response=reply_held)))
    assert isinstance(error, kind) and error.status == status and error.response is reply_held


@pytest.mark.parametrize("call", CALLS)
def test_a_reply_without_headers(call):
    class Bare(requests.Response):
        def raise_for_status(self):
            raise requests.HTTPError("refused", response=self)

    response = Bare()
    response.status_code, response.headers = 429, None
    error = raised(call, Session(response))
    assert isinstance(error, Unavailable) and error.status == 429


@pytest.mark.parametrize("call", CALLS)
def test_a_reply_without_headers_and_status_code(call):
    class Bare:
        def raise_for_status(self):
            raise requests.HTTPError("refused", response=self)

    error = raised(call, Session(Bare()))
    assert isinstance(error, Unavailable) and error.status is None


def test_a_retry_after_that_is_a_number():
    class Waits(requests.Response):
        def raise_for_status(self):
            raise requests.HTTPError("slow down", response=self)

    held = Waits()
    held.status_code, held.headers = 429, {"Retry-After": 99}
    assert raised("tracks", Session(held)).retry_after == 99.0


@pytest.mark.parametrize("call", CALLS)
def test_errno_passes_through_copies(call):
    error = raised(call, Session(ConnectionResetError(104, "reset")))
    for other in (pickle.loads(pickle.dumps(error)), copy.copy(error), copy.deepcopy(error)):
        assert (other.errno, other.strerror, str(other)) == (104, "reset", str(error))
