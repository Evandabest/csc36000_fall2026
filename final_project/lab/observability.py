"""Instructor-provided OpenTelemetry instrumentation and local evidence pipeline.

All times describe the deterministic simulation. SDK timestamps use a fixed
synthetic epoch, never the machine's execution time. Full events are retained;
query-time metrics therefore keep their original denominator and context.
"""
from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sqlite3
from typing import Callable, TextIO, cast
import uuid

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Link, Span, StatusCode

from .domain import JSON, Record, Settings

# Version 2 names service activity ai_worker_* and ai_worker.compute. Older
# saved evidence keeps its original field names and remains queryable as saved.
SCHEMA = "distributed-ai-observability/2"
# An artificial origin makes SDK durations correct without implying that the
# experiment took place on this date. The origin is declared in metadata.json.
EPOCH_NS = 1_700_000_000_000_000_000
_CONTEXT: ContextVar[Record] = ContextVar("lab_event_context", default={})
PRIVATE_FIELDS = frozenset(("prompt", "answer", "text", "observed", "value", "value_b", "result"))


def sanitized(fields: Record) -> Record:
    """Keep operational facts, not prompts, answers, or full stored documents."""
    return {key: value for key, value in fields.items() if key not in PRIVATE_FIELDS}


class SDKExporter(SpanExporter):
    """Standard SDK span JSON, one object per line; this is not OTLP wire JSON."""
    def __init__(self, file: TextIO) -> None:
        self.file = file
        self.count = 0
        self.error: str | None = None

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            for span in spans:
                self.file.write(span.to_json(indent=None) + "\n")
                self.count += 1
        except OSError as exc:
            self.error = str(exc)
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        self.file.flush()


class TimedOperation:
    def __init__(self, owner: Telemetry, name: str, fields: Record,
                 parent: Context, links: list[Link]) -> None:
        self.owner = owner
        self.fields = sanitized(fields)
        self.started = owner.now()
        self.ended = False
        self.name = name
        self.links = links
        self.span: Span = owner.tracer.start_span(
            name, context=parent, links=links, start_time=owner.timestamp())
        self.span.set_attribute("lab.clock", "simulated")
        self.span.set_attribute("lab.run_id", owner.run_id)
        for key, value in self.fields.items():
            if isinstance(value, (str, bool, int, float)):
                self.span.set_attribute("lab." + key, value)
        context = self.span.get_span_context()
        self.trace_id = trace.format_trace_id(context.trace_id)
        self.span_id = trace.format_span_id(context.span_id)
        ancestor = trace.get_current_span(parent).get_span_context()
        self.parent_id = trace.format_span_id(ancestor.span_id) if ancestor.is_valid else None
        owner.open_operations.append(self)

    @property
    def carrier(self) -> Record:
        # W3C propagation travels with the durable event, surviving outbox delay
        # and reader recovery. Business fields let readers add useful context.
        headers: dict[str, str] = {}
        inject(headers, context=trace.set_span_in_context(self.span))
        return {**self.fields, **headers}

    @contextmanager
    def activate(self) -> Iterator[None]:
        token = _CONTEXT.set(self.fields)
        try:
            with trace.use_span(self.span, end_on_exit=False):
                yield
        finally:
            _CONTEXT.reset(token)

    def end(self, outcome: str, fields: Record | None = None) -> None:
        if self.ended:
            return
        self.ended = True
        self.span.set_attribute("lab.outcome", outcome)
        if outcome in ("completed", "accepted", "applied", "deduplicated", "skipped"):
            self.span.set_status(StatusCode.OK)
        elif outcome != "incomplete":
            self.span.set_status(StatusCode.ERROR)
        self.span.end(end_time=self.owner.timestamp())
        self.owner.write("spans", {
            **self.fields, **sanitized(fields or {}), "name": self.name,
            "trace_id": self.trace_id, "span_id": self.span_id, "parent_span_id": self.parent_id,
            "links": [{"trace_id": trace.format_trace_id(link.context.trace_id),
                       "span_id": trace.format_span_id(link.context.span_id)} for link in self.links],
            "start": round(self.started, 6), "end": round(self.owner.now(), 6),
            "elapsed": round(self.owner.now() - self.started, 6), "status": outcome,
        })


class Telemetry:
    def __init__(self, directory: Path, settings: Settings, now: Callable[[], float],
                 resources: Callable[[], Record]) -> None:
        self.directory = directory
        self.now = now
        self.resources = resources
        self.run_id = uuid.uuid4().hex
        configuration = asdict(settings)
        self.configuration_hash = hashlib.sha256(json.dumps(configuration, sort_keys=True).encode()).hexdigest()
        saved = directory / "config.json"
        provenance = cast(Record, json.loads(saved.read_text())) if saved.exists() else {}
        self.base: Record = {
            "schema_version": SCHEMA, "run_id": self.run_id, "use_case": settings.case.number,
            "configuration_hash": self.configuration_hash, "seed": settings.seed,
            "service": "distributed-ai-lab", "environment": "classroom-simulation",
            "instructor_commit": provenance.get("instructor_commit", "unrecorded-test"),
            "repository_commit": provenance.get("repository_commit", provenance.get("instructor_commit", "unrecorded-test")),
            "clock": "simulated_seconds", "sample_probability": 1.0,
            "messaging": settings.messaging, "messaging_use": settings.messaging_use,
            "mitigation_order": list(settings.mitigations),
            "fixture_version": "fixed-responses-v1", "ai_quality": "not_evaluated",
        }
        self.files = {signal: (directory / (signal + ".jsonl")).open("w", encoding="utf-8")
                      for signal in ("events", "spans", "observations")}
        self.sdk_file = (directory / "otel_spans.jsonl").open("w", encoding="utf-8")
        self.db = sqlite3.connect(directory / "telemetry.sqlite3")
        for signal in self.files:
            self.db.execute(f"CREATE TABLE {signal}(record TEXT NOT NULL)")
        self.provider = TracerProvider(sampler=ALWAYS_ON, resource=Resource.create({
            "service.name": "distributed-ai-lab", "service.version": str(self.base["instructor_commit"]),
            "deployment.environment.name": "classroom-simulation", "lab.run_id": self.run_id,
        }), shutdown_on_exit=False)
        self.exporter = SDKExporter(self.sdk_file)
        self.provider.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.tracer = self.provider.get_tracer("csc360.distributed_ai_lab", "1")
        self.open_operations: list[TimedOperation] = []
        self.events: list[Record] = []
        self.rows_written: dict[str, int] = {signal: 0 for signal in self.files}
        (directory / "telemetry_metadata.json").write_text(json.dumps({
            **self.base, "synthetic_epoch_ns": EPOCH_NS, "opentelemetry_sdk_version": version("opentelemetry-sdk"), "retention": "all records for this finite run",
            "owner": "supplied instrumentation; diagnostic queries are optional",
            "export": "OpenTelemetry SDK span JSON (not OTLP wire JSON)",
            "pipeline": "context enrichment -> content exclusion -> JSONL and local SQLite",
            "unavailable": ["real inference", "tokens", "monetary cost", "AI answer quality", "OS CPU or RAM", "RPC wall latency"],
        }, indent=2) + "\n", encoding="utf-8")

    def timestamp(self) -> int:
        return EPOCH_NS + round(self.now() * 1_000_000_000)

    def capture(self) -> Record:
        headers: dict[str, str] = {}
        inject(headers)
        return {**_CONTEXT.get(), **headers}

    def start(self, name: str, fields: Record | None = None,
              carrier: Record | None = None, linked: bool = False) -> TimedOperation:
        inherited = sanitized(carrier if carrier is not None else _CONTEXT.get())
        inherited.pop("traceparent", None)
        inherited.pop("tracestate", None)
        parent = extract({key: str(value) for key, value in carrier.items()}) if carrier else trace.set_span_in_context(trace.get_current_span())
        ancestor = trace.get_current_span(parent).get_span_context()
        links = [Link(ancestor)] if linked and ancestor.is_valid else []
        return TimedOperation(self, name, {**inherited, **(fields or {})}, Context() if linked else parent, links)

    def context(self) -> Record:
        current = trace.get_current_span().get_span_context()
        return {**_CONTEXT.get(), "trace_id": trace.format_trace_id(current.trace_id) if current.is_valid else None,
                "span_id": trace.format_span_id(current.span_id) if current.is_valid else None}

    def emit(self, name: str, fields: Record) -> None:
        row = {**self.context(), **self.resources(), "time": round(self.now(), 6),
               "event": name, **sanitized(fields)}
        self.events.append(row)
        self.write("events", row)

    def write(self, signal: str, row: Record) -> None:
        record = json.dumps({**self.base, **sanitized(row)}, sort_keys=True)
        self.files[signal].write(record + "\n")
        # signal is chosen by instructor code, never interpolated from a query.
        self.db.execute(f"INSERT INTO {signal} VALUES (?)", (record,))
        self.rows_written[signal] += 1

    def close(self) -> None:
        for operation in self.open_operations:
            operation.end("incomplete", {"stop_reason": "observation window ended"})
        self.provider.shutdown()
        self.sdk_file.close()
        for file in self.files.values():
            file.close()
        self.db.commit()
        self.db.close()
        if self.exporter.error is not None or self.exporter.count != self.rows_written["spans"]:
            raise RuntimeError("OpenTelemetry export incomplete: " + str(self.exporter.error))
        # Export failure raises and leaves ERROR.txt; never silently pretend that
        # a partial pipeline is complete. Counts allow a quick integrity check.
        (self.directory / "telemetry_health.json").write_text(json.dumps({
            "schema_version": SCHEMA, "rows_written": self.rows_written,
            "dropped": 0, "sdk_spans_exported": self.exporter.count, "sampling": "full", "export_completed": True,
        }, indent=2) + "\n", encoding="utf-8")
