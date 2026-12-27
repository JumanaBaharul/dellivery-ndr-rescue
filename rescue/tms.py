"""Transport adapter. One rolling budget per credential in a single process."""
import collections
import functools
import hashlib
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


_stats = collections.Counter()
_stats_lock = threading.Lock()


def health(key):
    mutex, times = budget(key)
    with mutex, _stats_lock:
        return dict(requests=_stats['requests'], retries=_stats['retries'],
                    failures=_stats['failures'], writes=_stats['writes'],
                    used=sum(t>time.monotonic()-60 for t in times),
                    lastSuccess=_stats['lastSuccess'] or None)


def budget(key):
    return _bucket(hashlib.sha256(key.encode()).digest())


@functools.lru_cache(maxsize=2048)
def _bucket(fingerprint):
    return threading.Lock(), collections.deque()


def limit(key):
    mutex, times = budget(key)
    while True:
        with mutex:
            if len(times) < 30:
                times.append(time.monotonic())
                return
            delay = times[0] + 60.2 - time.monotonic()
            if delay<=0:
                times.popleft()
                continue
        time.sleep(delay)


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
        with _stats_lock:
            _stats['requests'] += 1
            _stats['retries'] += int(attempt>0)
        delay = .4 * 2**attempt + random.random() * .25
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                value = json.loads(response.read() or b"{}")
                with _stats_lock:
                    _stats['lastSuccess'] = int(time.time())
                    _stats['writes'] += int(bool(token))
                return value
        except urllib.error.HTTPError as error:
            if error.code == 429:
                delay = max(delay, float(error.headers.get("Retry-After", "5")))
            elif error.code < 500 and error.code != 408:
                with _stats_lock: _stats['failures'] += 1
                raise Rejected(error.code) from None
        except (OSError, http.client.HTTPException, ValueError):
            pass
        if attempt < 4:
            time.sleep(delay)
    with _stats_lock: _stats['failures'] += 1
    raise TimeoutError("TMS unavailable")


def pages(key):
    page = 1
    while page:
        result = call(key, f"ndr?status=open&page={page}&per_page=50")
        yield result["data"]
        page = result["next_page"]
