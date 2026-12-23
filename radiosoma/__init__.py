import logging
import time
from collections import defaultdict
from email.utils import parsedate_to_datetime
from typing import Iterable, List, Optional
from xml.etree import cElementTree as ET

import requests

from radiosoma.errors import (AccessDenied, NotFound, SomaFmError, Unavailable, UnreadableReply,
                              refused, request_failed)
from radiosoma.transport import default_session

__all__ = ["AccessDenied", "NotFound", "SomaFmError", "SomaFmStation", "StreamVariant", "TIMEOUT",
           "Unavailable", "UnreadableReply", "default_session", "get_recent_tracks", "get_stations"]

LOG = logging.getLogger(__name__)

#: A 429 that asks for a longer wait than this raises at once.
MAX_RETRY_WAIT = 60.0
_ATTEMPTS = 3


def _etree2dict(t):
    d = {t.tag: {} if t.attrib else None}
    children = list(t)
    if children:
        dd = defaultdict(list)
        for dc in map(_etree2dict, children):
            for k, v in dc.items():
                dd[k].append(v)
        d = {t.tag: {k: v[0] if len(v) == 1 else v for k, v in dd.items()}}
    if t.attrib:
        d[t.tag].update((k, v) for k, v in t.attrib.items())
    if t.text:
        text = t.text.strip()
        if children or t.attrib:
            if text:
                d[t.tag]['text'] = text
        else:
            d[t.tag] = text
    return d


#: Seconds for a request, unless the call or the session sets its own.
TIMEOUT = 30.0


def _retry_after(response) -> Optional[float]:
    """The ``Retry-After`` of *response* in seconds, given as such or as a date."""
    value = (getattr(response, "headers", None) or {}).get("Retry-After")
    if value is None:
        return None
    value = str(value).strip()  # a reply of the caller can hold a number
    if value.isdecimal():
        return float(value)
    try:
        return max(parsedate_to_datetime(value).timestamp() - time.time(), 0.0)
    except (TypeError, ValueError, OverflowError):
        return None


def _feed(session, url: str, root: str, item: str, timeout: Optional[float]) -> list:
    """The *item* entries of the XML feed at *url*."""
    if timeout is None:
        timeout = getattr(session, "timeout", None)
    # a session with its own request() can set a timeout there; an argument
    # from here would override it
    plain = (getattr(type(session), "request", None) is requests.Session.request
             and "request" not in vars(session))
    if timeout is None and plain:
        timeout = TIMEOUT
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            resp = session.get(url) if timeout is None else session.get(url, timeout=timeout)
        except OSError as exc:  # the errors of requests and of curl_cffi
            if isinstance(exc, ValueError):  # a malformed URL or header
                raise
            reply = getattr(exc, "response", None)
            if (getattr(reply, "status_code", None) or 0) >= 400:  # raised by a hook
                raise refused(url, reply, exc, _retry_after(reply), item=root == "songs") from exc
            raise request_failed(url, exc) from exc
        try:
            resp.raise_for_status()
            break
        except OSError as exc:
            status = getattr(resp, "status_code", None)
            wait = _retry_after(resp) if status in (429, 503) else None
            if status != 429 or wait is None or wait > MAX_RETRY_WAIT or attempt == _ATTEMPTS:
                # only a track feed names one channel: a missing channel list is a failure
                raise refused(url, resp, exc, wait, item=root == "songs") from exc
            time.sleep(wait)
    try:
        body = resp.text
    except OSError as exc:  # a streaming session: the body breaks while it is read
        raise request_failed(url, exc) from exc
    message = f"{url} is not a {root} feed: {body[:80]!r}"
    try:
        page = ET.XML(body.replace('xmlns="http://www.w3.org/1999/xhtml"', ""))
    except (ET.ParseError, ValueError, LookupError) as exc:
        raise UnreadableReply(message, response=resp) from exc
    # an empty feed can have attributes on its root; other elements or text in
    # place of the entries make it another page
    if page.tag != root or (page.find(item) is None and (len(page) or (page.text or "").strip())):
        raise UnreadableReply(message, response=resp)
    try:
        entries = [_etree2dict(element)[item] for element in page.findall(item)]
    except RecursionError as exc:
        raise UnreadableReply(message, response=resp) from exc
    records = [entry for entry in entries if isinstance(entry, dict)]
    if len(records) < len(entries):
        if not records:
            raise UnreadableReply(f"{url}: no {item} of the feed is a record", response=resp)
        LOG.warning("%s: skipped %d %s entries that are no records",
                    url, len(entries) - len(records), item)
    return records


def _as_list(value):
    """Normalise a field that can be a single dict or a list of dicts."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


# Per SOMA FM convention the bitrate is embedded in the playlist filename
# (e.g. ``groovesalad130.pls`` → 130 kbps).  Where the playlist has no
# numeric suffix (e.g. ``groovesalad.pls``) SOMA serves the legacy 128 kbps
# MP3 stream.
_LEGACY_MP3_DEFAULT_BITRATE = "128"


def _parse_bitrate_from_url(url: str) -> str:
    """Extract a kbps figure from a SOMA playlist URL."""
    if not url:
        return ""
    # last path component, strip extension
    tail = url.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    digits = ""
    for ch in reversed(tail):
        if ch.isdigit():
            digits = ch + digits
        else:
            break
    return digits or _LEGACY_MP3_DEFAULT_BITRATE


# Map SOMA's ``format`` attribute to canonical codec / container hints.
# ``aac`` is high-bitrate AAC-LC (in ADTS), ``aacp`` is HE-AAC v2 (lower
# bitrate, parametric stereo), ``mp3`` is MPEG-1 Layer 3.
_CODEC_BY_FORMAT = {
    "aac": "aac",
    "aacp": "he-aac",
    "mp3": "mp3",
}
_CONTAINER_BY_FORMAT = {
    "aac": "adts",
    "aacp": "adts",
    "mp3": "mp3",
}


class StreamVariant:
    """A single bitrate/codec offering for a SOMA channel."""

    __slots__ = ("url", "format", "bitrate", "source")

    def __init__(self, url: str, fmt: str, bitrate: str, source: str):
        self.url = url
        self.format = fmt
        self.bitrate = bitrate
        self.source = source  # "highestpls" | "fastpls" | "slowpls"

    @property
    def codec(self) -> str:
        return _CODEC_BY_FORMAT.get(self.format, self.format or "")

    @property
    def container(self) -> str:
        return _CONTAINER_BY_FORMAT.get(self.format, "")

    def __repr__(self) -> str:
        return f"StreamVariant({self.url!r}, {self.format!r}, {self.bitrate!r}kbps)"


class SomaFmStation:
    def __init__(self, raw, session=None):
        self.raw = raw
        self.session = session if session is not None else default_session()

    def _value(self, key: str, default=None):
        """The value of the element *key*; *default* when it holds other elements."""
        value = self.raw.get(key, default)
        return default if isinstance(value, (dict, list)) else value

    @property
    def station_id(self):
        return self._value("id")

    @property
    def title(self):
        return self._value("title") or self._value("id")

    @property
    def image(self):
        return self._value("xlimage") or \
               self._value("largeimage") or \
               self._value("image")

    @property
    def description(self):
        return self._value("description", "")

    @property
    def genre(self):
        value = self.raw.get("genre")
        return None if isinstance(value, dict) else value

    @property
    def dj(self) -> str:
        v = self.raw.get("dj") or ""
        return v if isinstance(v, str) else ""

    @property
    def listeners(self) -> Optional[int]:
        v = self.raw.get("listeners")
        try:
            return int(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def last_playing(self) -> str:
        v = self.raw.get("lastPlaying") or ""
        return v if isinstance(v, str) else ""

    @property
    def updated(self) -> Optional[int]:
        v = self.raw.get("updated")
        try:
            return int(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    def _variants_for(self, key: str) -> List[StreamVariant]:
        out: List[StreamVariant] = []
        for entry in _as_list(self.raw.get(key)):
            if not isinstance(entry, dict):
                continue
            url, fmt = entry.get("text"), entry.get("format")
            if not isinstance(url, str) or not url:
                continue
            fmt = fmt.lower() if isinstance(fmt, str) else ""
            out.append(StreamVariant(
                url=url,
                fmt=fmt,
                bitrate=_parse_bitrate_from_url(url),
                source=key,
            ))
        return out

    @property
    def stream_variants(self) -> List[StreamVariant]:
        """All available stream variants in priority order:
        ``highestpls`` → ``fastpls`` → ``slowpls``."""
        return (
            self._variants_for("highestpls")
            + self._variants_for("fastpls")
            + self._variants_for("slowpls")
        )

    @property
    def streams(self):
        """All stream URLs (legacy API, kept for compatibility)."""
        return [v.url for v in self.stream_variants]

    @property
    def best_stream(self):
        """Highest-quality stream URL (first ``highestpls``, falling
        back to the first ``fastpls`` / ``slowpls``)."""
        variants = self.stream_variants
        return variants[0].url if variants else None

    @property
    def fastest_stream(self):
        """Lowest-latency stream URL (first ``fastpls``, falling back
        to ``highestpls`` / ``slowpls``)."""
        for key in ("fastpls", "highestpls", "slowpls"):
            for v in self._variants_for(key):
                return v.url
        return None

    @property
    def m3u_stream(self):
        return f"http://somafm.com/m3u/{self.station_id}.m3u"

    @property
    def direct_stream(self):
        return f"http://ice2.somafm.com/{self.station_id}-128-mp3"

    @property
    def alt_direct_stream(self):
        return f"http://ice4.somafm.com/{self.station_id}-128-mp3"

    def __str__(self):
        return self.fastest_stream or ""

    def __repr__(self):
        return f"{self.title or ''}:{self}"


def get_stations(session=None, timeout: Optional[float] = None) -> Iterable[SomaFmStation]:
    """Yield the channels of SOMA FM.

    A failure raises a :class:`SomaFmError`, see :mod:`radiosoma.errors`.
    """
    sess = session if session is not None else default_session()
    for channel in _feed(sess, "https://api.somafm.com/channels.xml", "channels", "channel", timeout):
        yield SomaFmStation(channel, session=sess)


def get_recent_tracks(channel_id, session=None, timeout: Optional[float] = None):
    """Fetch the recent-tracks feed for a SOMA FM channel.

    Returns a list of dicts (most recent first) with keys
    ``title``, ``artist``, ``album``, ``albumart``, ``date``. Errors raise as
    in :func:`get_stations`.
    """
    sess = session if session is not None else default_session()
    return _feed(sess, f"https://somafm.com/songs/{channel_id}.xml", "songs", "song", timeout)
