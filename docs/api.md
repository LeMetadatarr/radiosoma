# Stations and tracks
<!-- agent-hint
covers: get_stations, get_recent_tracks, SomaFmStation, StreamVariant, errors and sessions
source: radiosoma/__init__.py, radiosoma/transport.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: mediavocab.md
-->

## Calls

| Call | Request | Result |
| :--- | :--- | :--- |
| `get_stations(session=None)` | `https://api.somafm.com/channels.xml` | A generator of `SomaFmStation`. The request starts when you read the first item. |
| `get_recent_tracks(channel_id, session=None)` | `https://somafm.com/songs/<channel_id>.xml` | A list of dicts, the newest first. An unknown channel gives `[]`. |

Each track dict holds what the feed sends: `title`, `artist`, `album`, `albumart` and `date` (Unix time, as a string). An empty element gives `None`.

```python
import requests
from radiosoma import get_recent_tracks

XML = """<songs>
  <song><title>One</title><artist>A</artist><album>X</album><albumart/><date>1700000000</date></song>
  <song><title>Two</title><artist>B</artist><album>Y</album><albumart/><date>1699999000</date></song>
</songs>"""


class SampleSession(requests.Session):
    def get(self, url, **kwargs):
        response = requests.Response()
        response.status_code, response._content = 200, XML.encode()
        return response


for song in get_recent_tracks("demo", session=SampleSession()):
    print(song["artist"], "-", song["title"], song["albumart"])
```

```text
A - One None
B - Two None
```

## Station fields

| Property | Value |
| :--- | :--- |
| `station_id` | Short id, for example `groovesalad` |
| `title` | Name. The id when the name is empty. |
| `description` | Text |
| `genre` | Text as SomaFM sends it, for example `ambient\|electronic` |
| `image` | URL of the largest image in the record, or `None` |
| `dj` | Name, or `""` |
| `listeners` | `int` or `None` |
| `last_playing` | Text of the last track, or `""` |
| `updated` | Unix time as `int`, or `None` |
| `raw` | The parsed record |
| `stream_variants` | List of `StreamVariant`: the `highestpls`, then `fastpls`, then `slowpls` entries |
| `streams` | The URLs of `stream_variants` |
| `best_stream` | The first URL of `streams`, or `None` |
| `fastest_stream` | The first `fastpls` URL, else `highestpls`, else `slowpls`, or `None` |
| `m3u_stream` | `http://somafm.com/m3u/<id>.m3u`, built from the id |
| `direct_stream`, `alt_direct_stream` | `http://ice2.somafm.com/<id>-128-mp3` and the same on `ice4`, built from the id |

`streams`, `best_stream` and `fastest_stream` are URLs of `.pls` playlists, not of audio. The library does not check the URLs that it builds from the id. `str(station)` gives `fastest_stream`.

A `StreamVariant` has `url`, `format` (`aac`, `aacp` or `mp3`), `bitrate`, `codec`, `container` and `source`. `bitrate` is the number at the end of the file name, as a string, and `128` when the name has none. `codec` is `he-aac` for `aacp`. `container` is `adts` for `aac` and `aacp`.

```python
from radiosoma import SomaFmStation

station = SomaFmStation({
    "id": "demo",
    "highestpls": {"format": "aac", "text": "https://example.org/demo130.pls"},
    "slowpls": {"format": "aacp", "text": "https://example.org/demo32.pls"},
})
for variant in station.stream_variants:
    print(variant.source, variant.codec, variant.bitrate)
print(station.direct_stream)
```

```text
highestpls aac 130
slowpls he-aac 32
http://ice2.somafm.com/demo-128-mp3
```

## Errors and timeouts

A network error raises a `requests` exception. An HTTP error status raises nothing: the result is empty, as if there were no data ([issue 27](https://github.com/LeMetadatarr/radiosoma/issues/27)). No request has a timeout ([issue 28](https://github.com/LeMetadatarr/radiosoma/issues/28)).

To get an exception for an error status, and a timeout, give your own session. With it, an unknown channel raises `requests.HTTPError`. A response with status 200 that is not XML still gives an empty result.

```python
import requests
from radiosoma import get_stations


class Session(requests.Session):
    def request(self, *args, **kwargs):
        kwargs.setdefault("timeout", 20)
        response = super().request(*args, **kwargs)
        response.raise_for_status()
        return response


stations = get_stations(session=Session())  # no request before you read it
```

## Sessions and proxies

Each call makes a new `requests.Session` when you give none. A session that you give is used for the call, and each station keeps it in `station.session`. Set headers and proxies on it. A `requests.Session` also honours `HTTP_PROXY` and `HTTPS_PROXY`.

The extra `stealth` installs `curl_cffi`. With the variable `RADIOSOMA_TRANSPORT=curl_cffi`, a call without a session uses a `curl_cffi` session that imitates Chrome. Network errors are then `curl_cffi.requests.exceptions` classes, not `requests` classes. SomaFM does not require it for these two calls.

---
[← Prev](index.md) · [Home](index.md) · [Next →](mediavocab.md)
