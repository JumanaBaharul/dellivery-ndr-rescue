"""Server-only encryption, invitation checks and bounded HTTP admission."""
import base64
import collections
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path

cipher = None
log = logging.getLogger("rescue")


def fault(component, exc):
    # Never interpolate exception messages, headers, URL paths or input.
    log.warning(json.dumps(dict(component=component, error=type(exc).__name__,
                                incident=secrets.token_hex(5))))


def enable_storage(path, live):
    global cipher
    from cryptography.fernet import Fernet
    secret = os.getenv('DATA_KEY', '')
    if secret:
        if len(secret) < 32:
            raise SystemExit('DATA_KEY must be a random secret of at least 32 characters')
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    elif live:
        raise SystemExit('Live polling requires DATA_KEY')
    else:
        # Local/demo fallback survives a process restart on the same volume.
        keyfile = Path(str(path)+'.key')
        if not keyfile.exists():
            with os.fdopen(os.open(keyfile, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600),'wb') as f:
                f.write(Fernet.generate_key())
        key = keyfile.read_bytes()
    cipher = Fernet(key)


def encode(value):
    raw = json.dumps(value, ensure_ascii=False)
    return cipher.encrypt(raw.encode()) if cipher else raw


def decode(raw):
    if isinstance(raw,bytes):
        if not cipher:
            raise RuntimeError('Encrypted DB requires configured storage')
        raw = cipher.decrypt(raw)
    return json.loads(raw)


def invite(i, expiry):
    secret = os.environ.get('CUSTOMER_SECRET','')
    if len(secret)<32:
        raise RuntimeError('CUSTOMER_SECRET is required')
    return hmac.new(secret.encode(),f'chat:{i}:{expiry}'.encode(),'sha256').hexdigest()


def valid_invite(i, value):
    expiry, _, signature = value.partition('.')
    if not expiry.isascii() or not expiry.isdigit() or len(expiry)>11:
        return False
    if not time.time()<int(expiry)<=time.time()+86400:
        return False
    return hmac.compare_digest(invite(i,expiry).encode(),signature.encode())


class Admission:
    def __init__(self):
        self.lock = threading.Lock()
        self.buckets = collections.OrderedDict()
        self.limited = 0

    def accept(self, ip, group, maximum):
        with self.lock:
            now = time.monotonic()
            for key, cap in [((group,'all'),maximum*10), ((group,ip),maximum)]:
                q = self.buckets.setdefault(key,collections.deque())
                self.buckets.move_to_end(key)
                if len(self.buckets)>4096:
                    self.buckets.popitem(last=False)
                while q and now-q[0]>=60:
                    q.popleft()
                if len(q)>=cap:
                    self.limited += 1
                    return False
            self.buckets[group,'all'].append(now)
            self.buckets[group,ip].append(now)
            return True


traffic = Admission()
workers = {}
started = time.time()