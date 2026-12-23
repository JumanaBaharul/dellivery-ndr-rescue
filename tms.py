"""Transport adapter. One rolling budget per credential in a single process."""
import collections
import functools
import http.client
import json
import random
import threading
import time
import urllib.error
import urllib.request

BASE = "https://d2fx6o52qv8n2b.cloudfront.net/v1/"


class Rejected(Exception):
    """Definitive failure. Never retry the same payload automatically."""


@functools.lru_cache(None)
def budget(key):
    return threading.Lock(), collections.deque()


def limit(key):
    mutex, times = budget(key)
    with mutex:
        while len(times) >= 30:
            delay = times[0] + 60.2 - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            times.popleft()
        times.append(time.monotonic())


def call(key, path, data=None, token=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    if token:
        headers["Idempotency-Key"] = token
    body = None if data is None else json.dumps(data).encode()
    request = urllib.request.Request(BASE + path, body, headers)
    for attempt in range(5):
        limit(key)
        delay = .4 * 2**attempt + random.random() * .25
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            if error.code == 429:
                delay = max(delay, float(error.headers.get("Retry-After", "5")))
            elif error.code < 500 and error.code != 408:
                raise Rejected(error.code) from None
        except (OSError, http.client.HTTPException, ValueError):
            pass
        if attempt < 4:
            time.sleep(delay)
    raise TimeoutError("TMS unavailable")


def pages(key):
    page = 1
    while page:
        result = call(key, f"ndr?status=open&page={page}&per_page=50")
        yield result["data"]
        page = result["next_page"]
