"""Plain-English evidence summaries and an individual Markdown report template."""
from __future__ import annotations

from pathlib import Path
from typing import cast

from .domain import Case, Record


def case_description(case: Case) -> str:
    """Display the student's full case file, regardless of the working directory."""
    case_file = Path(__file__).resolve().parents[1] / "use_cases" / f"use_case_{case.number}.md"
    description = case_file.read_text(encoding="utf-8").rstrip()
    return (description + "\n\nAlso follow the shared experiment rules, resource limits, and permitted"
            " problems in final_project/README.md. All measured times are simulated.\n")


def report_template(case: Case) -> str:
    """Fill the shared, human-readable report template with the student's case."""
    path = Path(__file__).resolve().parents[1] / "REPORT_TEMPLATE.md"
    template = path.read_text(encoding="utf-8")
    return (template.replace("{{CASE_NUMBER}}", str(case.number))
            .replace("{{CASE_TITLE}}", case.title))


def summary_markdown(summary: Record) -> str:
    # These are caller outcomes, not a case-specific acceptance check. For
    # example, a completed response alone does not prove that every required
    # distributed copy or downstream activity is correct.
    counts = cast(Record, summary["counts"])
    latency = cast(Record, summary["latency"])
    messaging = cast(Record, summary["messaging"])
    tenant_counts = cast(dict[str, Record], summary["tenant_counts"])
    lines = [
        f"# Experiment: {summary['title']}",
        "",
        "This is a deterministic classroom simulation using the supplied storage and coordination plugins.",
        "Times and capacity are simulated, not measurements of a production AI service.",
        "",
        f"- Use case: {summary['case']}",
        f"- Protection order: {summary['mitigation_order']}",
        f"- Fault order: {summary['fault_order']}",
        f"- Exploratory run: {'yes' if summary.get('exploratory', False) else 'no'}",
        f"- Simulated stopping time: {summary['simulated_seconds']} seconds",
        f"- Submissions offered: {counts.get('offered', 0)}",
        f"- Completed responses: {counts.get('completed', 0)}",
        f"- Reduced responses: {counts.get('degraded', 0)}",
        f"- Responses refused due to overload: {counts.get('overloaded', 0)}",
        f"- Responses timed out: {counts.get('timed-out', 0)}",
        f"- Dependency errors: {counts.get('dependency-error', 0)}",
        f"- Invalid requests: {counts.get('invalid-request', 0)}",
        f"- Circuit-open responses: {counts.get('circuit-open', 0)}",
        f"- Requests still pending at the stopping point: {summary['pending_requests']}",
        f"- AI worker starts: {counts.get('ai_worker_starts', 0)}; retries: {counts.get('retries', 0)}",
        f"- Pending outbox records: {messaging.get('outbox_pending', 0)}",
        f"- Duplicate fictional credit effects: {messaging.get('duplicate_usage_charges', 0)}",
        f"- 95th-percentile response time: {latency.get('p95')} simulated seconds",
        "  (This includes failed responses; pending requests are listed separately.)",
        "",
        "## Submissions by customer group",
        "",
    ]
    for name, outcomes in sorted(tenant_counts.items()):
        lines.append(f"- {name}: {outcomes.get('offered', 0)} offered; "
                     f"{outcomes.get('completed', 0)} completed; {outcomes.get('degraded', 0)} reduced")
    lines.extend([
        "",
        "These totals do not check every requirement in your case. Compare them with",
        "the individual request outcomes and saved application state before recording a verdict.",
        "",
        "Inspect summary.json for counts and state, requests.jsonl for caller outcomes,",
        "events.jsonl for contextual events,",
        "observations.jsonl for all offered work, and state.sqlite3 for application state.",
        "In config.json, repository_commit is the HEAD of the checkout used for this run.",
        "It may be the group repository's commit, and it does not record uncommitted changes.",
        "Compare the saved settings and results with your predictions and case requirements.",
        "A timed-out caller does not prove that remote work or a storage change did not occur.",
        "",
        "Acks and mode names inherit the teaching implementation's limitations.",
        "Report observed mismatches and partial transactions rather than claiming guarantees from a flag.",
        "",
    ])
    return "\n".join(lines)
