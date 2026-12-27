"""Adapt only the desk and chat endpoints to the in-browser Python runtime."""
from email.message import Message
from io import BytesIO
import json
import time

from rescue import api, desk, tms


def offline(*args, **kwargs):
    raise RuntimeError("Sandbox requests are disabled in this demo")


tms.call = offline
desk.DB = "/tmp/demo.db"
desk.KEY = ""
desk.SPACE = "demo"
api.EVAL = False
last_check = 0


class BrowserRequest(api.Handler):
    def __init__(self, path, payload):
        self.path = path
        self.command = "POST" if payload else "GET"
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"
        self.headers["Content-Length"] = str(len(payload))
        self.rfile = BytesIO(payload)

    def send(self, obj, status=200, **kwargs):
        self.result = (status, obj)


def exchange(path, data, fresh):
    global last_check
    if fresh or not hasattr(desk, "salt") or not hasattr(desk, "_loaded"):
        desk._loaded=True
        desk.init()
    if fresh:
        desk.demo()
    if time.time() - last_check > 5:
        desk.maintenance()
        last_check = time.time()
    if not path.startswith(("/api/ops", "/api/chat/")):
        return "[404,{}]"
    request = BrowserRequest(path, data.encode())
    request.do_GET()
    return json.dumps(request.result)
