# Errors
<!-- agent-hint
covers: the error classes of radiosoma and what each call raises, by version
source: radiosoma/errors.py, radiosoma/__init__.py
generated: no
verify: python ../.github/scripts/check_examples.py
see: api.md
-->

An empty result means that SomaFM answered and the feed has no entry. A failure raises a subclass of `radiosoma.SomaFmError`, which is a subclass of `RuntimeError`.

## Classes

| Class | When | Attributes | Also caught as |
| :--- | :--- | :--- | :--- |
| `NotFound` | 404 for a track feed, also with a web page: the channel does not exist | `status`, `retry_after`, `response` | `requests.HTTPError` |
| `Unavailable` | Time limit, connection, 429, 5xx, a block page, any other error status | `status`, `retry_after`, `response` | The class of the transport |
| `AccessDenied` | 401 or 403 that is not a web page. Subclass of `Unavailable` | As `Unavailable` | `requests.HTTPError` |
| `UnreadableReply` | A page that is not the feed, or a feed without one readable entry | `status`, `response` | `RuntimeError` |

"The class of the transport" is the error that `requests` or `curl_cffi` raised, such as `requests.Timeout` or `requests.HTTPError`. It is also the `__cause__` of the error. `status` is `None` when there is no reply. With `curl_cffi`, `Unavailable` is also a `requests.RequestException`, and `except requests.HTTPError` does not catch its errors.

A missing channel list (404) is a failure, so `get_stations` raises `Unavailable` for it.

A malformed URL or header raises the error of the transport, such as `requests.exceptions.InvalidURL`, and not an error of this package.

A call waits up to 60 seconds after a 429 with a `Retry-After`, and asks again, three attempts in total. A 429 that a hook of the session raises is not sent again.

## By version

| Case | 0.0.4a1 and earlier | 0.0.5a1 and 0.0.5a2 | 0.0.5a3 and later |
| :--- | :--- | :--- | :--- |
| Unknown channel (404) | `[]` | `requests.HTTPError` | `NotFound` |
| Other error status | Empty result | `requests.HTTPError` | `Unavailable` or `AccessDenied` |
| Another page with status 200 | Empty result | `SomaFmError` | `UnreadableReply` |
| Network failure or time limit | `requests` error, no time limit by default | `requests` error | `Unavailable` |
| 429 with `Retry-After` of 60 s or less | Empty result | `requests.HTTPError` | Waits and asks again, three attempts in total |
| Entry that is not a record | In the result | In the result | Skipped with a warning; only such entries raise `UnreadableReply` |

## Example

```python
import requests
from radiosoma import NotFound, Unavailable, get_recent_tracks


class Missing(requests.Session):
    def get(self, url, **kwargs):
        response = requests.Response()
        response.status_code = 404
        return response


try:
    get_recent_tracks("nochannel", session=Missing())
except NotFound as error:
    print("no such channel", error.response.status_code)
except Unavailable as error:
    print("try later", error.status)
```

```text
no such channel 404
```

---
[← Prev](api.md) · [Home](index.md) · [Next →](mediavocab.md)
