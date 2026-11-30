"""The in-memory mail provider the morning note's deliver tests use (tests/test_morning_sender_deliver.py) and the
rehearsal scripts/note-replay.py runs the full deliver guard chain against. It opens no connection and holds only
what the caller gives it: made-up subscribers and the emails created on it."""
from __future__ import annotations

import copy

from sender import deliver


class Fake(deliver.Provider):
    """An in-memory provider. `fail`: {method name: exception or [exceptions, then success]}."""

    def __init__(self, subscribers=(), emails=(), fail=None, echo=None):
        self.echo = echo        # echo(stored row) -> what create_email returns: a provider that stored something else
        self.stuck = False      # unschedule() answers but the email stays scheduled
        self.after_listing = None
        self.unscheduled = []
        self.subs = {s["id"]: copy.deepcopy(s) for s in subscribers}
        self.email_rows = [copy.deepcopy(e) for e in emails]
        self.fail = {k: (list(v) if isinstance(v, list) else v) for k, v in (fail or {}).items()}
        self.calls, self.created, self.sent_drafts, self.keys = [], [], [], []

    def _hit(self, name):
        self.calls.append(name)
        f = self.fail.get(name)
        if isinstance(f, list):
            if f:
                e = f.pop(0)
                if e is not None:
                    raise e
        elif f is not None:
            raise f

    def emails(self, since):
        self._hit("emails")
        self.since = since
        return copy.deepcopy(self.email_rows)

    def subscribers(self):
        self._hit("subscribers")
        rows = copy.deepcopy(list(self.subs.values()))
        if self.after_listing:
            self.after_listing(self.subs)       # what subscribers change between the listing and the writes
        return rows

    def subscriber(self, subscriber_id):
        self._hit("subscriber")
        return copy.deepcopy(self.subs.get(subscriber_id))

    def set_metadata(self, subscriber_id, metadata, idempotency_key):
        self._hit("set_metadata")
        self.keys.append(idempotency_key)
        self.subs[subscriber_id]["metadata"] = copy.deepcopy(metadata)

    def create_email(self, payload, idempotency_key):
        self._hit("create_email")
        self.keys.append(idempotency_key)
        row = {"id": f"em-{len(self.email_rows) + 1}", "status": payload["status"],
               "metadata": copy.deepcopy(payload["metadata"]), "archival_mode": payload["archival_mode"]}
        if "slug" in payload:
            row["slug"] = payload["slug"]
        if "filters" in payload:
            row["filters"] = copy.deepcopy(payload["filters"])
        self.email_rows.append(row)
        self.created.append(copy.deepcopy(payload))
        return self.echo(copy.deepcopy(row)) if self.echo else copy.deepcopy(row)

    def unschedule(self, email_id, idempotency_key):
        self._hit("unschedule")
        self.keys.append(idempotency_key)
        self.unscheduled.append(email_id)
        for row in self.email_rows:
            if row["id"] == email_id:
                if not self.stuck:
                    row["status"] = "draft"
                return copy.deepcopy(row)
        return None

    def send_draft(self, email_id, subscriber_ids, idempotency_key):
        self._hit("send_draft")
        self.keys.append(idempotency_key)
        self.sent_drafts.append((email_id, list(subscriber_ids)))

    def audience(self, payload) -> set:
        """Who a created `stamp` email reaches, as the provider would work it out from its filter."""
        rules = payload["filters"]["filters"]
        assert payload["filters"]["predicate"] == "and" and payload["filters"]["groups"] == [] and len(rules) == 1
        r = rules[0]
        assert r["field"] == "subscriber.metadata.note_edition" and r["operator"] == "equals"
        return {s["id"] for s in self.subs.values() if s["metadata"].get("note_edition") == r["value"]}
