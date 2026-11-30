"""Buttondown at the HTTP level, over the in-memory provider (qa/fake_provider.py), for the rehearsal
scripts/note-replay.py: the real adapter (sender/buttondown.py) gets `Opener(fake)` as its opener, so the rehearsal runs
the adapter's own reads (the listing, then each subscriber by id) and not only deliver's guard chain.

It answers as the live account does where that is known: the subscriber listing holds every row with `tags: []`, and
only the read by id carries the tags (sender/listing-tags-empty, seen 2026-11-29). Pages are {results, next, count}.
It opens no connection and holds only what the Fake holds: made-up subscribers and the emails created on it."""
from __future__ import annotations

import copy
import json
import re
from email.message import Message
from urllib.parse import parse_qs, urlencode, urlsplit

HOST = "api.buttondown.com"
BASE = f"https://{HOST}/v1"


class Resp:
    """A response as urllib's https handler returns one (no error processor: every status comes back)."""

    def __init__(self, status: int = 200, data=None):
        self.status = status
        self.body = b"" if data is None else json.dumps(data).encode("utf-8")
        self.headers = Message()
        if self.body:
            self.headers["Content-Type"] = "application/json"

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Opener:
    """`open(request, timeout)` over a qa.fake_provider.Fake. `page_size`: rows a listing page holds."""

    def __init__(self, fake, page_size: int = 50):
        self.fake, self.page_size = fake, page_size
        self.requests = []          # (method, route)
        self._snap = {}             # listing path -> its rows, taken at page 1 (later pages page through that answer)

    @staticmethod
    def route(path: str) -> str:
        path = path[len("/v1"):]
        path = re.sub(r"^/emails/[^/]+/send-draft$", "/emails/{id}/send-draft", path)
        return re.sub(r"^/(subscribers|emails)/[^/]+$", r"/\1/{id}", path)

    def _page(self, rows: list, path: str, query: str) -> Resp:
        q = parse_qs(query)
        page = int(q.get("page", ["1"])[0])
        n = self.page_size
        q["page"] = [str(page + 1)]
        nxt = f"{BASE}{path}?{urlencode(q, doseq=True)}" if page * n < len(rows) else None
        return Resp(200, {"results": rows[(page - 1) * n: page * n], "next": nxt, "previous": None,
                          "count": len(rows)})

    def open(self, req, timeout=None):
        u = urlsplit(req.full_url)
        assert u.scheme == "https" and u.netloc == HOST, "the adapter left the pinned host"
        method, route = req.get_method(), self.route(u.path)
        ident = u.path.rstrip("/").split("/")
        body = json.loads(req.data) if req.data else None
        key = req.get_header("X-idempotency-key")
        self.requests.append((method, route))
        f = self.fake
        first = "page" not in parse_qs(u.query)
        if (method, route) == ("GET", "/subscribers"):
            if first:
                self._snap[route] = [{**r, "tags": []} for r in f.subscribers()]
            return self._page(self._snap[route], route, u.query)
        if (method, route) == ("GET", "/subscribers/{id}"):
            row = f.subscriber(ident[-1])
            return Resp(200, row) if row else Resp(404, {"detail": "Not found."})
        if (method, route) == ("PATCH", "/subscribers/{id}"):
            f.set_metadata(ident[-1], body["metadata"], key)
            return Resp(200, copy.deepcopy(f.subs[ident[-1]]))
        if (method, route) == ("GET", "/emails"):
            if first:
                self._snap[route] = f.emails(parse_qs(u.query).get("creation_date__start", [None])[0])
            return self._page(self._snap[route], route, u.query)
        if (method, route) == ("POST", "/emails"):
            return Resp(201, f.create_email(body, key))
        if (method, route) == ("PATCH", "/emails/{id}"):
            row = f.unschedule(ident[-1], key)
            return Resp(200, row) if row else Resp(404, {"detail": "Not found."})
        if (method, route) == ("POST", "/emails/{id}/send-draft"):
            f.send_draft(ident[-2], body["subscribers"], key)
            return Resp(200)
        return Resp(404, {"detail": "Not found."})
