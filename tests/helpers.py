"""Test helpers: a fake urlopen that answers Apify API calls from a script, no network."""

from __future__ import annotations

import io
import json
import urllib.error
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

TOKEN = "test-token-not-a-real-apify-token"

OK_ROW = {
    "video_id": "jNQXAC9IVRw",
    "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
    "title": "Me at the zoo",
    "channel_name": "jawed",
    "language": "en",
    "transcript": "All right, so here we are, in front of the elephants",
    "segments": [{"start": 1.2, "duration": 2.16, "text": "All right, so here we are, in front of the elephants"}],
    "srt": "1\n00:00:01,200 --> 00:00:03,360\nAll right, so here we are, in front of the elephants\n",
    "vtt": None,
    "status": "ok",
    "status_text": "transcript delivered",
    "error": None,
}

NO_CAPTIONS_ROW = {
    "video_id": "_4ELeWAgMwo",
    "url": "https://www.youtube.com/watch?v=_4ELeWAgMwo",
    "title": "ASMR iPhone Duo Unboxing",
    "transcript": None,
    "segments": None,
    "srt": None,
    "vtt": None,
    "status": "no_captions",
    "status_text": "no captions on this video",
    "error": "the video has no captions",
}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class Call:
    def __init__(self, request, timeout):
        self.method = request.get_method()
        self.url = request.full_url
        parsed = urlparse(self.url)
        self.path = parsed.path
        self.query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
        self.headers = {key.lower(): value for key, value in request.header_items()}
        self.body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.timeout = timeout


def http_error(url: str, code: int, message: str = "nope", headers: Optional[Dict[str, str]] = None):
    body = json.dumps({"error": {"type": "test-error", "message": message}}).encode("utf-8")
    return urllib.error.HTTPError(url, code, message, headers or {}, io.BytesIO(body))


class FakeApi:
    """Answers each request with the next scripted reply for its (method, path prefix).

    A reply is a JSON-able object, an Exception to raise, or a callable(call) -> either.
    """

    def __init__(self):
        self.calls: List[Call] = []
        self.routes: List[Tuple[str, str, List[Any]]] = []

    def on(self, method: str, path_prefix: str, *replies: Any) -> "FakeApi":
        self.routes.append((method, path_prefix, list(replies)))
        return self

    def __call__(self, request, timeout=None):
        call = Call(request, timeout)
        self.calls.append(call)
        for method, prefix, replies in self.routes:
            if call.method == method and call.path.startswith(prefix) and replies:
                reply = replies.pop(0) if len(replies) > 1 else replies[0]
                if callable(reply) and not isinstance(reply, Exception):
                    reply = reply(call)
                if isinstance(reply, Exception):
                    raise reply
                return FakeResponse(json.dumps(reply).encode("utf-8"))
        raise AssertionError(f"unexpected request {call.method} {call.path}")


def run_object(status: str = "SUCCEEDED", message: Optional[str] = "Done: 1 transcript") -> Dict[str, Any]:
    return {"data": {"id": "RUN123", "status": status, "statusMessage": message,
                     "defaultDatasetId": "DS123", "defaultKeyValueStoreId": "KV123"}}


def no_sleep(_seconds: float) -> None:
    return None


Sleeper = Callable[[float], None]
