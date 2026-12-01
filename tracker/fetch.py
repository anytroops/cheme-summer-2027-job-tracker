from __future__ import annotations

import json
import time
import urllib.error
import urllib.request


USER_AGENT = "cheme-summer-2027-job-tracker/0.1"


def fetch_text(
    url: str,
    *,
    timeout: int = 25,
    attempts: int = 2,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> str:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    request_headers.update(headers or {})
    request = urllib.request.Request(
        url, data=body, headers=request_headers, method=method
    )
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def fetch_json(url: str, *, timeout: int = 25) -> object:
    return json.loads(fetch_text(url, timeout=timeout))


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: object | None = None,
    timeout: int = 25,
) -> object:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request_headers = dict(headers or {})
    if body is not None:
        request_headers["Content-Type"] = "application/json"
    return json.loads(
        fetch_text(
            url,
            timeout=timeout,
            method=method,
            headers=request_headers,
            body=body,
        )
    )
