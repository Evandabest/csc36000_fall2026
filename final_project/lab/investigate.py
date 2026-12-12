"""Supplied terminal investigations: derive answers from retained, wide records.

Students can change questions after a run. No logging edits, collector, database
server, dashboard account, or application programming are required.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from typing import cast

from .domain import JSON, Record


def read_rows(directory: Path, signal: str) -> list[Record]:
    file = directory / (signal + ".jsonl")
    return [cast(Record, json.loads(line)) for line in file.read_text().splitlines() if line]


def read_record(path: Path) -> Record:
    return cast(Record, json.loads(path.read_text()))


def number(value: JSON, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def percentile(values: list[float], fraction: float) -> float | None:
    values = sorted(values)
    return round(values[int((len(values)-1)*fraction)], 6) if values else None


def matches(row: Record, expression: str) -> bool:
    match = re.fullmatch(r"([\w.]+)(!=|>=|<=|=|>|<)(.*)", expression)
    if match is None:
        raise ValueError("Filters use FIELD=VALUE, !=, >, >=, <, or <=. Quote shell comparisons.")
    field, operator, raw = match.groups()
    actual = row.get(field)
    try:
        expected = cast(JSON, json.loads(raw))
    except ValueError:
        expected = raw
    if operator == "=":
        return actual == expected
    if operator == "!=":
        return actual != expected
    if not isinstance(actual, (float, int)) or not isinstance(expected, (float, int)):
        return False
    return {">": actual > expected, ">=": actual >= expected,
            "<": actual < expected, "<=": actual <= expected}[operator]


def observe(directory: Path, signal: str, where: list[str], groups: list[str],
            fields: bool, limit: int) -> Record:
    rows = read_rows(directory, signal)
    available = sorted({key for row in rows for key in row})
    if fields:
        return {"signal": signal, "fields": [key for key in available]}
    for expression in where:
        key = re.split(r"[=!<>]", expression, maxsplit=1)[0]
        if key not in available:
            raise ValueError(f"Unknown filter field {key!r}; use observe --fields.")
    if any(key not in available for key in groups):
        raise ValueError("Unknown grouping field; use observe --fields.")
    selected = [row for row in rows if all(matches(row, expression) for expression in where)]
    if not groups:
        return {"signal": signal, "matched": len(selected), "shown": min(limit, len(selected)),
                "rows": [row for row in selected[:limit]], "source": "full retained records"}
    buckets: dict[str, list[Record]] = defaultdict(list)
    for row in selected:
        buckets[json.dumps({key: row.get(key) for key in groups}, sort_keys=True)].append(row)
    result: list[JSON] = []
    for key, bucket in sorted(buckets.items()):
        durations = [number(row["elapsed"]) for row in bucket if isinstance(row.get("elapsed"), (int, float))]
        result.append({**cast(Record, json.loads(key)), "count": len(bucket),
                       "statuses": dict(Counter(str(row.get("status", "not_applicable")) for row in bucket)),
                       "elapsed_samples": len(durations), "p50": percentile(durations, .5),
                       "p95": percentile(durations, .95)})
    return {"signal": signal, "matched": len(selected), "groups": result,
            "note": "Percentiles include failed caller outcomes; pending elapsed is time observed so far. Filter status explicitly."}


def trace_report(directory: Path, request: str | None, submission: int | None,
                 trace_id: str | None) -> str:
    spans = read_rows(directory, "spans")
    selected = {str(row["trace_id"]) for row in spans if (
        (request is not None and row.get("request") == request) or
        (submission is not None and row.get("submission") == submission) or
        (trace_id is not None and row.get("trace_id") == trace_id))}
    if not selected:
        raise ValueError("No matching trace. Use observe --signal observations to find an identity.")
    # Include both ends of all asynchronous links, transitively. A request may
    # have several producer, consumer, and duplicate-submission traces.
    changed = True
    while changed:
        changed = False
        for row in spans:
            links = cast(list[Record], row["links"])
            related = {str(row["trace_id"]), *(str(link["trace_id"]) for link in links)}
            if related & selected and not related <= selected:
                selected.update(related)
                changed = True
    rows = sorted((row for row in spans if row["trace_id"] in selected),
                  key=lambda row: (number(row["start"]), -number(row["elapsed"]), str(row["span_id"])))
    lines = ["Simulated seconds. Overlapping/nested durations must not be added together.",
             "Async links identify causation; a parent span may finish before background work."]
    for row in rows:
        links = cast(list[Record], row["links"])
        lines.append(f"{number(row['start']):8.3f}..{number(row['end']):8.3f} {number(row['elapsed']):7.3f}s "
                     f"{row['name']} [{row['status']}] submission={row.get('submission', '-')} reader={row.get('reader', '-')}\n"
                     f"  trace={row['trace_id']} span={row['span_id']} parent={row['parent_span_id']} links={json.dumps(links)}")
    return "\n".join(lines) + "\n"


def slo(directory: Path, within: float, target: float, unit: str, measure: str,
        requirements: list[str], window: float) -> Record:
    """An explicit event-based SLI, never an inferred promise from a mode name.

    The user selects the definition BEFORE comparing configurations. Responses
    and downstream requirements have one common budget from the original arrival.
    Unknown means the evidence window/selected instrumentation cannot decide;
    unknown events stay in the denominator, with lower and upper success bounds.
    """
    rows = read_rows(directory, "observations")
    events = read_rows(directory, "events")
    config = read_record(directory / "config.json")
    summary = read_record(directory / "summary.json")
    messaging = cast(Record, summary["messaging"])
    state = cast(Record, messaging["state"])
    groups: dict[str, list[Record]] = defaultdict(list)
    by_request: dict[str, list[Record]] = defaultdict(list)
    event_groups: dict[str, list[Record]] = defaultdict(list)
    for row in rows:
        groups[str(row["request"] if unit == "request" else row["submission"])].append(row)
        by_request[str(row["request"])].append(row)
    for event in events:
        event_groups[str(event.get("request"))].append(event)
    assessed: list[Record] = []
    for identity, group in groups.items():
        first = min(group, key=lambda row: number(row["arrived"]))
        request = str(first["request"])
        deadline = number(first["arrived"]) + within
        successful = [row for row in group if row["status"] == "completed" or (measure == "response" and row["status"] == "degraded")]
        good_reply = any(number(row.get("finished"), math.inf) <= deadline + 1e-6 for row in successful)
        verdict = "good" if good_reply else (
            "unknown" if any(row["status"] == "pending" for row in group) and number(first["observation_end"]) < deadline else "bad")
        reasons: list[JSON] = [] if good_reply else ["no qualifying response within the budget"]
        related = by_request[request]
        for requirement in requirements:
            ok: bool | None
            repeated = False
            if requirement in ("write-ack", "read-match", "transaction"):
                field = {"write-ack": "write_acknowledged", "read-match": "read_matches_write", "transaction": "transaction_ok"}[requirement]
                # Shared request idempotency can reuse work from another
                # submission. Do not require a duplicate to repeat the write.
                values = [row.get(field) for row in related]
                ok = True if any(value is True for value in values) else (False if any(value is False for value in values) else None)
            elif requirement == "no-partial-effects":
                ok = not any(row.get("partial_effect_seen") for row in related) if any(row.get("transaction_ok") is not None for row in related) else None
            elif requirement == "single-charge":
                usage = cast(Record, state.get("usage", {}))
                ok = str(usage.get(request, "0")) == "1" if "usage" in cast(list[JSON], config["event_uses"]) else None
                receipts = [event for event in event_groups[request] if event.get("event") == "event_processed" and event.get("reader") == "usage"]
                ok = ok and any(number(event["time"]) <= deadline + 1e-6 for event in receipts) if ok is not None else None
                if ok is False and str(usage.get(request, "0")) == "0" and number(first["observation_end"]) < deadline:
                    ok = None  # An unconsumed charge can still arrive within its budget.
            else:
                view = cast(Record, state.get(requirement, {}))
                key = request + ":completed" if requirement in ("archive", "notifications") else str(first["tenant"]) + ":" + str(first["conversation"])
                receipts = [event for event in event_groups[request] if event.get("event") == "event_processed" and event.get("reader") == requirement]
                if requirement not in cast(list[JSON], config["event_uses"]):
                    ok = None
                else:
                    present = key in view
                    if requirement in ("archive", "notifications"):
                        # The envelope carries identity; displayed keys are only
                        # labels. In particular, another event can legitimately
                        # be named "<id>#delivery-2". This also reads evidence
                        # saved using the previous delivery-key convention.
                        matching = 0
                        for name, raw in view.items():
                            try:
                                envelope = json.loads(str(raw))
                            except (TypeError, ValueError):
                                envelope = None
                            if isinstance(envelope, dict) and isinstance(envelope.get("event_id"), str):
                                matching += int(envelope["event_id"] == key)
                            elif str(name) == key or str(name).startswith(key + "#delivery-"):
                                # Older or externally supplied evidence without
                                # envelopes can only be interpreted by its key.
                                matching += 1
                        present = matching > 0
                        repeated = matching > 1
                    ok = present and any(number(event["time"]) <= deadline + 1e-6 for event in receipts)
                    if repeated:
                        ok = False
            if ok is False:
                still_waiting = (not repeated and requirement in ("archive", "notifications", "memory", "knowledge")
                                 and number(first["observation_end"]) < deadline)
                if repeated:
                    verdict = "bad"
                    reasons.append(requirement + " has a repeated record for one event")
                elif still_waiting and verdict != "bad":
                    verdict = "unknown"
                    reasons.append(requirement + " not yet observed; budget still open")
                else:
                    verdict = "bad"
                    reasons.append(requirement + " not satisfied")
            elif ok is None:
                if verdict != "bad":
                    verdict = "unknown"
                reasons.append(requirement + " not observed")
        assessed.append({"identity": identity, "request": request, "tenant": first["tenant"], "arrived": first["arrived"],
                         "window_start": math.floor(number(first["arrived"])/window)*window,
                         "verdict": verdict, "reasons": reasons})
    def aggregate(items: list[Record]) -> Record:
        counts = Counter(str(item["verdict"]) for item in items)
        total = len(items)
        good, bad, unknown = (counts[key] for key in ("good", "bad", "unknown"))
        lower = good/total if total else 0.0
        upper = (good+unknown)/total if total else 0.0
        budget = total*(1-target/100)
        return {"eligible": total, "good": good, "bad": bad, "unknown": unknown,
                "success_lower_percent": round(100*lower, 6), "success_upper_percent": round(100*upper, 6),
                "target_percent": target, "status": "no_data" if not total else "met" if lower*100 >= target else "breached" if upper*100 < target else "inconclusive",
                "allowed_bad_events": round(budget, 6), "observed_bad_events": bad,
                "remaining_budget": round(budget-bad, 6), "burn_rate": round(bad/budget, 6) if budget > 0 else None}
    windows = sorted({number(row["window_start"]) for row in assessed})
    tenants = sorted({str(row["tenant"]) for row in assessed})
    return {"definition": {"unit": unit, "within_seconds": within, "measure": measure,
                           "requirements": [r for r in requirements], "window_seconds": window,
                           "eligibility": "all offered identities; pending and rejected work included"},
            "overall": aggregate(assessed),
            "tenants": {tenant: aggregate([row for row in assessed if row["tenant"] == tenant]) for tenant in tenants},
            "windows": [{"start": start, **aggregate([row for row in assessed if row["window_start"] == start])} for start in windows],
            "assessments": [row for row in assessed],
            "limits": "Arrival-cohort windows from a finite simulation, not a production rolling alert. Requirements check observed storage/views, not AI correctness. Background delivery must occur within the same budget. Live memory/knowledge checks confirm a current key, not historical content correctness. Missing uninstrumented conditions are unknown."}


def sample(directory: Path, output: Path, rate: float, method: str) -> Record:
    """Post-run sampling exercise; full source evidence remains authoritative.

    Decisions use logical request identity so all retries, duplicate submissions,
    async traces, and request events remain together. Fault/system events are
    always kept. This simulates sampling decisions; it does not simulate a collector
    outage or pretend that sampling was performed at ingestion time.
    """
    if not 0 < rate <= 1:
        raise ValueError("Sampling rate must be greater than zero and at most one.")
    metadata = read_record(directory / "telemetry_metadata.json")
    observations = read_rows(directory, "observations")
    tail = {str(row["request"]) for row in observations if row["status"] != "completed"}
    def probability(row: Record) -> float:
        request = row.get("request")
        if request is None or (method == "tail" and str(request) in tail):
            return 1.0
        return rate
    def keep(row: Record) -> bool:
        fraction = int.from_bytes(hashlib.sha256((str(metadata["run_id"]) + ":" + str(row.get("request"))).encode()).digest()[:8], "big") / 2**64
        return fraction < probability(row)
    output.mkdir(parents=True, exist_ok=False)
    counts: Record = {}
    for signal in ("observations", "events", "spans"):
        rows = read_rows(directory, signal)
        selected = [row for row in rows if keep(row)]
        with (output / (signal + ".jsonl")).open("w", encoding="utf-8") as file:
            for row in selected:
                chance = probability(row)
                file.write(json.dumps({**row, "sample_probability": chance, "sample_weight": 1/chance}) + "\n")
        counts[signal] = {"source": len(rows), "retained": len(selected)}
    report: Record = {"method": method, "rate": rate, "counts": counts, "source": str(directory.resolve()),
                      "decision_unit": "logical request, retaining all linked operations",
                      "note": "Offline head/tail decision exercise. Tail keeps non-completed callers, not every kind of business failure. Weights support count estimates, not exact SLOs or unweighted latency percentiles. Use the full source for SLO evaluation."}
    (output / "sampling.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
