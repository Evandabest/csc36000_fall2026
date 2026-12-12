"""General-purpose optional messaging/streaming plugin.

This is an executable classroom simulation, not Kafka. SQLite provides real local
transactions and retained records; the clock simulates delivery and failure time.
DIRECT invokes a registered handler. QUEUE gives work to one matching group.
STREAM gives every matching group an independent partition cursor. Handlers
may dispatch requests to AI workers, retain history, send simulated notifications, maintain
knowledge, calculate metrics, or perform another instructor-registered action.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field, replace
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Callable, Protocol, TypeAlias, cast

from week06.telemetry import Observer, Operation, QuietObserver

# This module lives alongside Week 6 and does not import the AI application.
# Any client can supply a clock, settings, and handlers for its own event kinds.
JSON: TypeAlias = None | bool | int | float | str | list["JSON"] | dict[str, "JSON"]
Record: TypeAlias = dict[str, JSON]
Callback: TypeAlias = Callable[[], None]


@dataclass(frozen=True)
class Event:
    event_id: str
    request_id: str
    tenant: str
    conversation: str
    sequence: int
    occurred: float
    text: str
    kind: str = "answer"
    schema: int = 1
    data: Record = field(default_factory=dict)
    telemetry: Record = field(default_factory=dict)


class Clock(Protocol):
    @property
    def now(self) -> float: ...
    def after(self, delay: float, callback: Callback) -> None: ...


class Settings(Protocol):
    """Read-only interface: the client owns configuration and interpretation."""
    @property
    def messaging(self) -> str: ...
    @property
    def messaging_use(self) -> str: ...
    @property
    def event_uses(self) -> tuple[str, ...]: ...
    @property
    def outbox(self) -> bool: ...
    @property
    def producer_acks(self) -> str: ...
    @property
    def min_in_sync(self) -> int: ...
    @property
    def event_key(self) -> str: ...
    @property
    def partitions(self) -> int: ...
    @property
    def consumers(self) -> int: ...
    @property
    def inbox(self) -> bool: ...
    @property
    def idempotent_consumers(self) -> bool: ...
    @property
    def state_recovery(self) -> str: ...
    @property
    def max_attempts(self) -> int: ...
    @property
    def dead_letter(self) -> bool: ...
    @property
    def time_basis(self) -> str: ...
    @property
    def window_advance(self) -> float: ...
    @property
    def window_size(self) -> float: ...
    @property
    def allowed_lateness(self) -> float: ...
    @property
    def late_policy(self) -> str: ...
    @property
    def retention(self) -> float: ...
    @property
    def compaction(self) -> bool: ...
    @property
    def state_location(self) -> str: ...

EventHandler = Callable[[Event, Callback], None]


class Plugin:
    def __init__(self, settings: Settings, clock: Clock, path: Path,
                 fault_active: Callable[[str], bool], emit: Callable[[str, Record], None],
                 observer: Observer | None = None) -> None:
        self.s = settings
        self.clock = clock
        self.active = fault_active
        self.emit = emit
        self.observer: Observer = observer if observer is not None else QuietObserver()
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE requests(request_id TEXT PRIMARY KEY, result TEXT NOT NULL);
            CREATE TABLE outbox(event_id TEXT PRIMARY KEY, body TEXT NOT NULL, sent INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE events(offset INTEGER PRIMARY KEY AUTOINCREMENT, partition_id INTEGER NOT NULL,
                                event_key TEXT NOT NULL, appended REAL NOT NULL, body TEXT NOT NULL);
            CREATE INDEX partition_offsets ON events(partition_id, offset);
            CREATE TABLE cursors(reader TEXT, partition_id INTEGER, position INTEGER,
                                 PRIMARY KEY(reader, partition_id));
            CREATE TABLE inbox(reader TEXT, event_id TEXT, PRIMARY KEY(reader, event_id));
            CREATE TABLE state(reader TEXT, state_key TEXT, value TEXT, PRIMARY KEY(reader, state_key));
            CREATE TABLE changelog(id INTEGER PRIMARY KEY, reader TEXT, state_key TEXT, value TEXT);
            CREATE TABLE dead_letters(reader TEXT, event_id TEXT, reason TEXT, body TEXT, attempts INTEGER);
        """)
        self.counts: Counter[str] = Counter()
        self.busy: dict[tuple[str, int], int] = {}
        self.attempts: Counter[tuple[str, str]] = Counter()
        self.blocked: set[tuple[str, int]] = set()
        self.publishing: set[str] = set()
        # Count logical message identities, not relay attempts. A refused
        # publication can be retried many times while the broker is down.
        self.late_candidates = 0
        self.late_seen: set[str] = set()
        self.generation = 0
        # A transport knows event kinds and registered readers, not the meaning
        # of an AI request. The application chooses what its handlers do.
        self.handlers: dict[str, tuple[str, EventHandler]] = {}
        self.executing: set[tuple[str, str]] = set()
        self.clock.after(.1, self._tick)

    def rows(self, sql: str, parameters: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        return cast(list[tuple[object, ...]], self.db.execute(sql, parameters).fetchall())

    def integer(self, sql: str, parameters: tuple[object, ...] = ()) -> int:
        return int(cast(int, self.rows(sql, parameters)[0][0]))

    @staticmethod
    def encode(event: Event) -> str:
        return json.dumps(asdict(event), sort_keys=True)

    @staticmethod
    def decode(raw: str) -> Event:
        data = cast(Record, json.loads(raw))
        return Event(str(data["event_id"]), str(data["request_id"]), str(data["tenant"]),
                     str(data["conversation"]), int(str(data["sequence"])), float(str(data["occurred"])),
                     str(data["text"]), str(data["kind"]), int(str(data["schema"])),
                     cast(Record, data.get("data", {})), cast(Record, data.get("telemetry", {})))

    @staticmethod
    def _context(event: Event) -> Record:
        fields: Record = {"request": event.request_id, "tenant": event.tenant,
                          "conversation": event.conversation, "event_id": event.event_id,
                          "message_kind": event.kind}
        if "submission" in event.data:
            fields["submission"] = event.data["submission"]
        return fields

    def register(self, name: str, kind: str, handler: EventHandler) -> None:
        if name in self.handlers or name in self.s.event_uses:
            raise ValueError(f"Reader {name!r} already exists.")
        if self.s.messaging == "QUEUE" and any(existing_kind == kind for existing_kind, _ in self.handlers.values()):
            raise ValueError("A queue destination has one worker group; use STREAM for independent groups.")
        self.handlers[name] = (kind, handler)

    def readers(self) -> tuple[str, ...]:
        return (*self.s.event_uses, *self.handlers)

    def send(self, event: Event, callback: Callable[[bool], None]) -> None:
        """Public producer interface, usable for work or any other event kind."""
        event = replace(event, telemetry=event.telemetry or self.observer.capture())
        if self.s.messaging == "DIRECT":
            matching = [(name, handler) for name, (kind, handler) in self.handlers.items() if kind == event.kind]
            if matching:
                remaining = len(matching)
                def finished() -> None:
                    nonlocal remaining
                    remaining -= 1
                    if remaining == 0:
                        callback(True)
                for _, handler in matching:
                    handler(event, finished)
            else:
                self._direct(event, lambda: callback(True))
        elif self.s.outbox:
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO outbox(event_id,body) VALUES (?,?)",
                                (event.event_id, self.encode(event)))
            callback(True)
        else:
            self.publish(event, callback)

    def pending(self) -> int:
        return self.integer("SELECT COUNT(*) FROM outbox WHERE sent=0")

    def commit(self, event: Event, done: Callback) -> None:
        """The result/outbox boundary is a real single SQLite transaction."""
        operation = self.observer.start("result.commit", self._context(event))
        with operation.activate():
            event = replace(event, telemetry=operation.carrier)
            self._commit(event, done)
        operation.end("completed")

    def _commit(self, event: Event, done: Callback) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO requests VALUES (?,?)", (event.request_id, event.text))
            if self.s.outbox and self.s.messaging_use in ("events", "both"):
                self.db.execute("INSERT OR IGNORE INTO outbox(event_id,body) VALUES (?,?)",
                                (event.event_id, self.encode(event)))
        self.emit("result_committed", {"request": event.request_id, "outbox": self.s.outbox and self.s.messaging_use in ("events", "both")})
        if self.s.messaging == "DIRECT" or self.s.messaging_use == "requests":
            self._direct(event, done)
        else:
            if not self.s.outbox:
                self.publish(event, lambda ok: self._record_unbuffered(ok, event))
            # Stream publication can lag behind the already durable answer.
            done()

    def _record_unbuffered(self, ok: bool, event: Event) -> None:
        if not ok:
            self.counts["unpublished_events"] += 1
            self.emit("event_not_published", {"event_id": event.event_id, "reason": "no outbox"})

    def _direct(self, event: Event, done: Callback) -> None:
        # There is no direct result reader to wait for when no activities were
        # selected. In particular, a slow or failed reader cannot affect a
        # request through an activity that does not exist.
        if not self.s.event_uses:
            done()
            return
        operation = self.observer.start("messaging.direct_wait", self._context(event), event.telemetry)
        delay = 2.0 if self.active("consumer-slow") else .02
        def apply() -> None:
            if self.active("consumer-loss"):
                self.counts["direct_updates_lost"] += 1
                operation.end("lost")
            else:
                operation.end("completed")
                for use in self.s.event_uses:
                    self._apply(use, event, self.clock.now, -1, 0)
            done()
        self.clock.after(delay, apply)

    def publish(self, event: Event, callback: Callable[[bool], None]) -> None:
        # Publication can occur much later in an outbox relay. Link the new
        # operation to its persisted origin rather than inventing a live caller.
        operation = self.observer.start("messaging.publish", self._context(event), event.telemetry, linked=True)
        with operation.activate():
            event = replace(event, telemetry=operation.carrier)
            def finished(ok: bool) -> None:
                operation.end("accepted" if ok else "refused", {"sender_reported_acceptance": ok, "producer_acks": self.s.producer_acks})
                callback(ok)
            self._publish(event, finished)

    def _publish(self, event: Event, callback: Callable[[bool], None]) -> None:
        # Delaying arrival does not rewrite occurrence time: students can compare
        # event, append, and processing-time windows using the same input.
        # The first offer of each distinct identity during this problem counts
        # once, regardless of sequence numbers. Every third identity is delayed
        # on that offer only: a refusal and retry must not restart the delay or
        # make the same logical publication occupy another position. Copies
        # created by duplicate delivery share the original arrival delay.
        delay = 0.0
        if self.active("late-events") and event.event_id not in self.late_seen:
            self.late_seen.add(event.event_id)
            self.late_candidates += 1
            if self.late_candidates % 3 == 0:
                delay = 8.0
        def not_stored() -> None:
            # A delayed attempt that the broker then refuses or loses did not
            # arrive late; its retry is not delayed again. Count it separately
            # so delayed_publications means "actually arrived late".
            if delay:
                self.counts["delayed_attempts_not_stored"] += 1
        def append() -> None:
            if self.active("broker-outage"):
                not_stored()
                if self.s.producer_acks == "0":
                    self.counts["unconfirmed_losses"] += 1
                    self.emit("publication_lost", {**self._context(event), "reason": "broker unavailable; no acknowledgment requested"})
                    callback(True)  # Sender assumes success; nothing was retained.
                else:
                    self.emit("publication_refused", {**self._context(event), "reason": "broker unavailable"})
                    callback(False)
                return
            in_sync = 1 if self.active("replica-lag") else 3
            if self.s.producer_acks == "all" and in_sync < self.s.min_in_sync:
                not_stored()
                self.counts["producer_refusals"] += 1
                callback(False)
                return
            key = f"{event.tenant}:{event.conversation}" if self.s.event_key == "conversation" else event.request_id
            partition = int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big") % self.s.partitions
            copies = 2 if self.active("duplicate-events") else 1
            with self.db:
                for _ in range(copies):
                    self.db.execute("INSERT INTO events(partition_id,event_key,appended,body) VALUES (?,?,?,?)",
                                    (partition, key, self.clock.now, self.encode(event)))
            self.counts["published"] += copies
            if delay:
                # One late message, even when duplicate delivery stored two copies.
                self.counts["delayed_publications"] += 1
            self.counts["peak_retained"] = max(self.counts["peak_retained"], self.integer("SELECT COUNT(*) FROM events"))
            self.emit("event_published", {"event_id": event.event_id, "partition": partition,
                                        "copies": copies, "in_sync": in_sync, "producer_acks": self.s.producer_acks,
                                        "arrival_delay": delay})
            callback(True)
        self.clock.after(delay, append)

    def _relay(self) -> None:
        if not self.s.outbox:
            return
        for row in self.rows("SELECT event_id,body FROM outbox WHERE sent=0 LIMIT 32"):
            event_id, raw = str(row[0]), str(row[1])
            if event_id in self.publishing:
                continue
            self.publishing.add(event_id)
            def confirmed(ok: bool, identity: str = event_id) -> None:
                self.publishing.discard(identity)
                if ok:
                    with self.db:
                        self.db.execute("UPDATE outbox SET sent=1 WHERE event_id=?", (identity,))
            self.publish(self.decode(raw), confirmed)

    def _cursor(self, reader: str, partition: int) -> int:
        rows = self.rows("SELECT position FROM cursors WHERE reader=? AND partition_id=?", (reader, partition))
        return int(cast(int, rows[0][0])) if rows else 0

    def _advance(self, reader: str, partition: int, offset: int) -> None:
        self.db.execute("INSERT INTO cursors VALUES (?,?,?) ON CONFLICT(reader,partition_id) DO UPDATE SET position=excluded.position",
                        (reader, partition, offset))

    def _tick(self) -> None:
        if self.s.messaging != "DIRECT":
            self._relay()
            self._retain()
            if not self.active("broker-outage") and not self.active("consumer-loss"):
                self._poll()
        self.counts["peak_outbox"] = max(self.counts["peak_outbox"], self.pending())
        self.clock.after(.1, self._tick)

    def _poll(self) -> None:
        # Each reader is an independent group. Within it a worker owns p % N.
        # Additional workers beyond the number of partitions remain idle.
        for reader in self.readers():
            for partition in range(self.s.partitions):
                worker = partition % self.s.consumers
                slot = (reader, worker)
                if slot in self.busy or (reader, partition) in self.blocked:
                    continue
                rows = self.rows("SELECT offset,body,appended FROM events WHERE partition_id=? AND offset>? ORDER BY offset LIMIT 1",
                                 (partition, self._cursor(reader, partition)))
                if not rows:
                    continue
                offset = int(cast(int, rows[0][0]))
                event, appended = self.decode(str(rows[0][1])), float(cast(float, rows[0][2]))
                self.busy[slot] = offset
                generation = self.generation
                self.counts["deliveries"] += 1
                operation = self.observer.start("messaging.delivery", {
                    **self._context(event), "reader": reader, "partition": partition,
                    "offset": offset, "broker_wait": round(self.clock.now-appended, 6)}, event.telemetry, linked=True)
                delay = 2.0 if self.active("consumer-slow") else .02
                def finish(group: str = reader, part: int = partition, pos: int = offset,
                           item: Event = event, append_time: float = appended,
                           worker_slot: tuple[str, int] = slot, epoch: int = generation,
                           delivery: Operation = operation) -> None:
                    if epoch != self.generation:
                        delivery.end("reader_lost")
                        return
                    self.busy.pop(worker_slot, None)
                    if self.active("consumer-loss"):
                        delivery.end("reader_lost")
                        return
                    delivery.end("completed")
                    if group in self.handlers:
                        self._handle(group, item, pos, part, worker_slot)
                    elif item.kind == "job":
                        with self.db:
                            self._advance(group, part, pos)
                    else:
                        self._apply(group, item, append_time, pos, part)
                with operation.activate():
                    self.clock.after(delay, finish)

    def _handle(self, reader: str, event: Event, offset: int, partition: int,
                slot: tuple[str, int]) -> None:
        kind, handler = self.handlers[reader]
        if event.kind != kind:
            with self.db:
                self._advance(reader, partition, offset)
            return
        identity = (reader, event.event_id)
        seen = self.rows("SELECT 1 FROM inbox WHERE reader=? AND event_id=?", identity)
        if (self.s.inbox or self.s.idempotent_consumers) and (seen or identity in self.executing):
            if identity in self.executing:
                return
            with self.db:
                self._advance(reader, partition, offset)
                if self.s.messaging == "QUEUE":
                    self.db.execute("DELETE FROM events WHERE offset=?", (offset,))
            self.counts["duplicates_suppressed"] += 1
            return
        operation = self.observer.start("messaging.handler", {**self._context(event), "reader": reader,
                                         "offset": offset, "partition": partition})
        self.busy[slot] = offset
        self.executing.add(identity)
        epoch = self.generation
        def finished() -> None:
            self.executing.discard(identity)
            if epoch != self.generation:
                operation.end("reader_lost")
                return
            operation.end("completed")
            self.busy.pop(slot, None)
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO inbox VALUES (?,?)", identity)
                self._advance(reader, partition, offset)
                if self.s.messaging == "QUEUE":
                    self.db.execute("DELETE FROM events WHERE offset=?", (offset,))
            self.counts["handled_" + reader] += 1
            self.emit("handler_completed", {"reader": reader, "event_id": event.event_id})
        with operation.activate():
            handler(event, finished)

    def _state(self, reader: str, key: str) -> str | None:
        rows = self.rows("SELECT value FROM state WHERE reader=? AND state_key=?", (reader, key))
        return str(rows[0][0]) if rows else None

    @staticmethod
    def _delivery_key(event_id: str, copy: int) -> str:
        """Give each delivery a collision-free internal key for any event ID.

        Ordinary first deliveries retain their familiar key. IDs in the reserved
        namespace are escaped, so even an ID that looks like an internal key
        cannot overwrite another event's delivery.
        """
        prefix = "__delivery_v1__:"
        encoded = event_id.encode("utf-8").hex()
        if copy == 1:
            return prefix + "original:" + encoded if event_id.startswith(prefix) else event_id
        return prefix + "repeat:" + encoded + ":" + str(copy)

    def _put(self, reader: str, key: str, value: str) -> None:
        self.db.execute("INSERT INTO state VALUES (?,?,?) ON CONFLICT(reader,state_key) DO UPDATE SET value=excluded.value",
                        (reader, key, value))
        if self.s.state_recovery == "changelog":
            self.db.execute("INSERT INTO changelog(reader,state_key,value) VALUES (?,?,?)", (reader, key, value))

    def _apply(self, reader: str, event: Event, appended: float, offset: int, partition: int) -> None:
        operation = self.observer.start("messaging.apply", {**self._context(event), "reader": reader,
                                         "partition": partition, "offset": offset}, event.telemetry, linked=True)
        with operation.activate():
            outcome = self._apply_effect(reader, event, appended, offset, partition)
        operation.end(outcome)

    def _apply_effect(self, reader: str, event: Event, appended: float, offset: int, partition: int) -> str:
        identity = (reader, str(offset) if offset >= 0 else event.event_id)
        self.attempts[identity] += 1
        if event.schema != 1:
            self.counts["invalid_deliveries"] += 1
            if self.attempts[identity] >= self.s.max_attempts:
                if self.s.dead_letter:
                    with self.db:
                        self.db.execute("INSERT INTO dead_letters VALUES (?,?,?,?,?)",
                                        (reader, event.event_id, "unsupported schema", self.encode(event), self.attempts[identity]))
                        if offset >= 0:
                            self._advance(reader, partition, offset)
                            if self.s.messaging == "QUEUE":
                                self.db.execute("DELETE FROM events WHERE offset=?", (offset,))
                    self.counts["quarantined"] += 1
                    self.emit("event_quarantined", {**self._context(event), "reader": reader, "reason": "unsupported schema"})
                else:
                    self.blocked.add((reader, partition))
                    self.counts["blocked_partitions"] += 1
            self.emit("invalid_delivery", {**self._context(event), "reader": reader, "attempt": self.attempts[identity]})
            return "invalid"
        deduplicate = self.s.inbox or self.s.idempotent_consumers
        # Receipt identity, materialized effect, and cursor commit together. A
        # delivery is not called processed until this transaction finishes.
        with self.db:
            seen = self.rows("SELECT 1 FROM inbox WHERE reader=? AND event_id=?", (reader, event.event_id))
            if deduplicate and seen:
                self.counts["duplicates_suppressed"] += 1
            else:
                self._effect(reader, event, appended)
                self.counts["processed"] += 1
                if deduplicate:
                    self.db.execute("INSERT OR IGNORE INTO inbox VALUES (?,?)", (reader, event.event_id))
            if offset >= 0:
                self._advance(reader, partition, offset)
                if self.s.messaging == "QUEUE":
                    self.db.execute("DELETE FROM events WHERE offset=?", (offset,))
        self.emit("event_processed", {"reader": reader, "event_id": event.event_id,
                                     "partition": partition, "offset": offset, "attempt": self.attempts[identity],
                                     "effect": "deduplicated" if deduplicate and seen else "applied"})
        return "deduplicated" if deduplicate and seen else "applied"

    def _effect(self, reader: str, event: Event, appended: float) -> None:
        if reader == "metrics":
            timestamp = event.occurred if self.s.time_basis == "event" else (
                appended if self.s.time_basis == "append" else self.clock.now)
            # Watermarks are processing state too. Restore them with the same
            # changelog as window totals; restoring only totals admits stale data.
            saved = self._state("__watermarks", reader)
            high = float(saved) if saved is not None else timestamp
            self._put("__watermarks", reader, str(max(high, timestamp)))
            last_start = math.floor(timestamp / self.s.window_advance) * self.s.window_advance
            start = last_start
            # A hopping window can contain the same event in several windows;
            # summing overlapping window counts is not total useful throughput.
            while start >= 0 and start + self.s.window_size > timestamp:
                end = start + self.s.window_size
                closed = high >= end
                too_late = high >= end + self.s.allowed_lateness
                if closed and (self.s.late_policy == "drop" or too_late):
                    self.counts["late_window_updates_dropped"] += 1
                else:
                    key = f"{event.tenant}:{start:.3f}:{end:.3f}"
                    count = int(self._state(reader, key) or "0") + 1
                    self._put(reader, key, str(count))
                    if closed:
                        self.counts["window_revisions"] += 1
                start -= self.s.window_advance
        elif reader in ("memory", "knowledge"):
            key = f"{event.tenant}:{event.conversation}"
            previous = self._state(reader, key)
            version = -1
            if previous:
                version = int(str(cast(Record, json.loads(previous))["version"]))
            if event.sequence < version:
                self.counts["stale_memory_updates_ignored"] += 1
                return
            # A deletion is retained as a versioned tombstone, so an older
            # answer cannot recreate withdrawn knowledge while it is present.
            reference = str(event.data.get("reference", ""))
            self._put(reader, key, json.dumps({"version": event.sequence, "text": event.text,
                                             "deleted": event.kind == "withdrawal", "reference": reference}))
        elif reader == "usage" and event.kind == "answer":
            key = event.request_id
            self._put(reader, key, str(int(self._state(reader, key) or "0") + 1))
        elif reader in ("archive", "notifications"):
            # Archives retain the complete envelope. Notifications are simulated
            # terminal records, never real email or external messages. Both
            # append one record per processed delivery, like an append-only log
            # or a sender: a repeated delivery becomes a second record unless the
            # inbox suppresses it. Keying by event_id alone would absorb it.
            copy = 1
            key = self._delivery_key(event.event_id, copy)
            while self._state(reader, key) is not None:
                copy += 1
                key = self._delivery_key(event.event_id, copy)
            self._put(reader, key, self.encode(replace(event, telemetry={})))
            self.counts[reader + "_updates"] += 1
            if copy > 1:
                self.counts[reader + "_repeated_records"] += 1

    def _retain(self) -> None:
        if self.s.messaging != "STREAM":
            return
        victims = self.rows("SELECT offset,partition_id FROM events WHERE appended<?",
                            (self.clock.now-self.s.retention,))
        if self.s.compaction:
            victims += self.rows("""SELECT e.offset,e.partition_id FROM events e WHERE EXISTS
                (SELECT 1 FROM events newer WHERE newer.partition_id=e.partition_id
                 AND newer.event_key=e.event_key AND newer.offset>e.offset)""")
        unique = {(int(cast(int, row[0])), int(cast(int, row[1]))) for row in victims}
        with self.db:
            for offset, partition in unique:
                for reader in self.readers():
                    if offset > self._cursor(reader, partition) and offset not in self.busy.values():
                        self.counts["unread_events_removed"] += 1
                self.db.execute("DELETE FROM events WHERE offset=?", (offset,))
        self.counts["records_removed"] += len(unique)

    def reader_crash(self) -> None:
        self.generation += 1
        self.busy.clear()
        if self.s.state_location == "local":
            with self.db:
                self.db.execute("DELETE FROM state")
        self.emit("reader_crashed", {"state_location": self.s.state_location})

    def reader_recover(self) -> None:
        if self.s.state_location == "local" and self.s.state_recovery == "changelog":
            # Restore state without invoking consumers: replaying a changelog
            # must not produce a second usage effect or another AI worker request.
            with self.db:
                for reader, key, value in self.rows("SELECT reader,state_key,value FROM changelog ORDER BY id"):
                    self.db.execute("INSERT INTO state VALUES (?,?,?) ON CONFLICT(reader,state_key) DO UPDATE SET value=excluded.value",
                                    (reader, key, value))
            self.counts["state_restorations"] += 1
        self.emit("reader_recovered", {"recovery": self.s.state_recovery})

    def replay_memory(self) -> Record:
        """An independent reader rebuilds only memory from the retained source."""
        before = self.integer("SELECT COUNT(*) FROM requests")
        reader = "replay-memory"
        rebuilt: dict[str, tuple[int, str, bool]] = {}
        for raw, in self.rows("SELECT body FROM events ORDER BY offset"):
            event = self.decode(str(raw))
            if event.schema != 1 or event.kind == "job":
                continue
            operation = self.observer.start("messaging.replay_record", {
                **self._context(event), "reader": reader, "timing": "replay latency not simulated"},
                event.telemetry, linked=True)
            key = f"{event.tenant}:{event.conversation}"
            previous = rebuilt.get(key)
            applied = previous is None or event.sequence >= previous[0]
            if applied:
                rebuilt[key] = (event.sequence, event.text, event.kind == "withdrawal")
            with operation.activate():
                self.emit("replay_record", {"reader": reader, "effect": "applied" if applied else "older_version_skipped"})
            operation.end("applied" if applied else "skipped")
        with self.db:
            for key, (version, text, deleted) in rebuilt.items():
                self._put(reader, key, json.dumps({"version": version, "text": text, "deleted": deleted}))
        return {"reader": reader, "records": len(rebuilt), "new_requests": self.integer("SELECT COUNT(*) FROM requests")-before,
                "source_complete": self.counts["records_removed"] == 0}

    def snapshot(self) -> Record:
        state: dict[str, JSON] = {}
        for reader in self.s.event_uses:
            rows = self.rows("SELECT state_key,value FROM state WHERE reader=? ORDER BY rowid", (reader,))
            if reader in ("archive", "notifications"):
                # Preserve readable evidence keys, including the familiar
                # #delivery-N suffix. Reserve all actual event IDs first so a
                # literal ID containing that suffix cannot hide a delivery.
                identities = [self.decode(str(value)).event_id for _, value in rows]
                reserved = set(identities)
                displayed: dict[str, JSON] = {}
                seen: Counter[str] = Counter()
                for (_, value), event_id in zip(rows, identities):
                    seen[event_id] += 1
                    key = event_id
                    if seen[event_id] > 1:
                        suffix = seen[event_id]
                        key = f"{event_id}#delivery-{suffix}"
                        while key in reserved or key in displayed:
                            suffix += 1
                            key = f"{event_id}#delivery-{suffix}"
                    displayed[key] = str(value)
                state[reader] = displayed
            else:
                state[reader] = {str(key): str(value) for key, value in rows}
        charges = [int(str(value)) for value, in self.rows("SELECT value FROM state WHERE reader='usage'")]
        lag: list[JSON] = []
        for reader in self.readers():
            for partition in range(self.s.partitions):
                cursor = self._cursor(reader, partition)
                waiting = 0
                for raw, in self.rows("SELECT body FROM events WHERE partition_id=? AND offset>?", (partition, cursor)):
                    event = self.decode(str(raw))
                    matches = event.kind == self.handlers[reader][0] if reader in self.handlers else event.kind != "job"
                    waiting += int(matches)
                lag.append({"reader": reader, "partition": partition, "pending_records": waiting})
        return {"counters": dict(self.counts), "outbox_pending": self.pending(), "reader_lag": lag,
                "retained_events": self.integer("SELECT COUNT(*) FROM events"),
                "stored_results": self.integer("SELECT COUNT(*) FROM requests"),
                "usage_charges": sum(charges), "duplicate_usage_charges": sum(max(0, n-1) for n in charges),
                "state": state, "cursors": [
                    {"reader": str(reader), "partition": int(cast(int, part)), "position": int(cast(int, pos))}
                    for reader, part, pos in self.rows("SELECT reader,partition_id,position FROM cursors ORDER BY reader,partition_id")]}

    def close(self) -> None:
        self.db.close()
