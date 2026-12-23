"""The errors of this package.

Each error is also the error that a caller caught before: that of the
transport for no reply or an error status, and ``RuntimeError`` for a page
that cannot be read.
"""
from functools import lru_cache
from typing import Optional

import requests


class SomaFmError(RuntimeError):
    """Base class of every error that this package raises."""


class NotFound(SomaFmError, requests.HTTPError):
    """SomaFM answered that the item does not exist."""

    status, retry_after = 404, None

    def __init__(self, message: str, *, response=None):
        # before Python 3.14 RuntimeError.__init__ takes no keyword
        Exception.__init__(self, message)
        self.response, self.request = response, getattr(response, "request", None)


class Unavailable(SomaFmError, requests.RequestException):
    """No usable answer: time limit, connection, 429, 5xx or a block page."""

    def __init__(self, message: str, *, status: Optional[int] = None,
                 retry_after: Optional[float] = None, response=None, request=None):
        # no super(): the classes mixed in by also() take other arguments
        Exception.__init__(self, message)
        self.status, self.retry_after = status, retry_after
        self.response = response
        self.request = getattr(response, "request", None) if request is None else request


class AccessDenied(Unavailable):
    """HTTP 401 or 403 without a block page."""


class UnreadableReply(SomaFmError):
    """The page is not the feed that the call expects."""

    status, retry_after = None, None

    def __init__(self, message: str, *, response=None):
        Exception.__init__(self, message)
        self.response, self.request = response, getattr(response, "request", None)
        # a session of the caller can give a reply without a status
        self.status = getattr(response, "status_code", None)

    def __str__(self) -> str:
        # not the quoted text of a KeyError that is mixed in
        return self.args[0]


def _restore(kind: type, error: type, args: tuple) -> BaseException:
    """An unpickled error of the class that :func:`also` makes."""
    return also(kind, error)(*args)


@lru_cache(maxsize=None)
def also(kind: type, error: type) -> type:
    """*kind* as a subclass of *error* too, so ``except error`` catches it."""
    # a class made here is not joined a second time: it could not be pickled
    if "_joined" in error.__dict__:
        return also(kind, error.__dict__["_joined"])

    def reduce(self):
        state = dict(self.__dict__)
        for name in ("errno", "strerror"):  # not in __dict__
            if getattr(self, name, None) is not None:
                state[name] = getattr(self, name)
        return _restore, (kind, error, self.args), state

    try:
        return type(kind.__name__, (kind, error), {"__reduce__": reduce, "_joined": error})
    except TypeError:  # Python cannot join the two classes
        return kind


def request_failed(url: str, exc: OSError) -> Unavailable:
    """The error for a request that got no usable reply."""
    reply = getattr(exc, "response", None)
    status = getattr(reply, "status_code", None)
    # curl_cffi gives 0 for no reply and 200 for a reply that was cut
    error = also(Unavailable, type(exc))(
        f"{url}: {type(exc).__name__}", request=getattr(exc, "request", None), response=reply,
        status=status if isinstance(status, int) and status >= 300 else None)
    for name in ("errno", "strerror", "code"):
        if getattr(exc, name, None) is not None:
            setattr(error, name, getattr(exc, name))
    return error


def refused(url: str, response, exc: OSError, retry_after: Optional[float],
            item: bool) -> SomaFmError:
    """The error for an HTTP error status. A 404 for *item* says that the
    item does not exist."""
    status = getattr(response, "status_code", None)
    # curl_cffi: 0 for no reply, 200 for a reply that was cut
    if isinstance(status, int) and status < 400:
        return request_failed(url, exc)
    message = f"{url}: HTTP {status}"
    if status == 404 and item:
        error = also(NotFound, type(exc))(message, response=response)
    else:
        denied = status in (401, 403) and "html" not in (getattr(response, "headers", None) or {}).get("Content-Type", "")
        error = also(AccessDenied if denied else Unavailable, type(exc))(
            message, status=status, response=response, retry_after=retry_after)
    if hasattr(exc, "code"):  # curl_cffi
        error.code = exc.code
    return error
