"""Records what happens during a run so the front end (or CLI) can replay it.

Events are plain dicts, so they convert straight to JSON:
    {"kind": "begin" | "sql" | "note" | "commit" | "rollback" | "step" | "check",
     "session": "A" | "B" | ... | None,
     "text": "...", ...extra fields}
"""


class EventLog:
    def __init__(self):
        self.events = []

    def add(self, kind, text, session=None, **extra):
        self.events.append({"kind": kind, "session": session, "text": text, **extra})

    def step(self, text):
        """A narrative heading, e.g. 'Session A renames p1 but does not commit'."""
        self.add("step", text)

    def check(self, text, ok):
        """The result of a verification query, shown as pass/fail."""
        self.add("check", text, ok=bool(ok))

    def session(self, name):
        return SessionLog(self, name)


class SessionLog:
    """The logger `db.run_transaction()` writes to, for one session."""

    def __init__(self, log, name):
        self._log = log
        self.name = name

    def begin(self, txid, isolation, attempt):
        retry = f" · attempt {attempt}" if attempt > 1 else ""
        self._log.add("begin", f"BEGIN  · txid {txid} · {isolation}{retry}", self.name,
                      txid=txid, attempt=attempt)

    def sql(self, statement, rowcount, result=None):
        self._log.add("sql", " ".join(statement.split()), self.name, rowcount=rowcount,
                      result=None if result is None else str(result))

    def note(self, message):
        self._log.add("note", message, self.name)

    def commit(self):
        self._log.add("commit", "COMMIT", self.name)

    def rollback(self, exc, will_retry):
        message = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
        reason = f"{type(exc).__name__}: {message}" if message else type(exc).__name__
        self._log.add("rollback", f"ROLLBACK · {reason}", self.name, will_retry=will_retry)
