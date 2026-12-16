# Experiment: Department AI policy assistants

This is a deterministic classroom simulation using the supplied storage and coordination plugins.
Times and capacity are simulated, not measurements of a production AI service.

- Use case: 7
- Protection order: ['deadline', 'degrade', 'bulkhead', 'attempt-timeout', 'retry']
- Fault order: ['surge', 'slow-documents', 'ai-worker-unavailable']
- Exploratory run: no
- Simulated stopping time: 60.0 seconds
- Submissions offered: 150
- Completed responses: 80
- Reduced responses: 70
- Responses refused due to overload: 0
- Responses timed out: 0
- Dependency errors: 0
- Invalid requests: 0
- Circuit-open responses: 0
- Requests still pending at the stopping point: 0
- AI worker starts: 108; retries: 12
- Pending outbox records: 0
- Duplicate fictional credit effects: 0
- 95th-percentile response time: 1.0 simulated seconds
  (This includes failed responses; pending requests are listed separately.)

## Submissions by customer group

- alpha: 124 offered; 64 completed; 60 reduced
- beta: 26 offered; 16 completed; 10 reduced

These totals do not check every requirement in your case. Compare them with
the individual request outcomes and saved application state before recording a verdict.

Inspect summary.json for counts and state, requests.jsonl for caller outcomes,
events.jsonl for contextual events,
observations.jsonl for all offered work, and state.sqlite3 for application state.
In config.json, repository_commit is the HEAD of the checkout used for this run.
It may be the group repository's commit, and it does not record uncommitted changes.
Compare the saved settings and results with your predictions and case requirements.
A timed-out caller does not prove that remote work or a storage change did not occur.

Acks and mode names inherit the teaching implementation's limitations.
Report observed mismatches and partial transactions rather than claiming guarantees from a flag.
