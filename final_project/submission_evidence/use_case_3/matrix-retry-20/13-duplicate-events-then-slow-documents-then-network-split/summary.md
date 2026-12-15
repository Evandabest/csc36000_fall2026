# Experiment: AI wildlife labeling

This is a deterministic classroom simulation using the supplied storage and coordination plugins.
Times and capacity are simulated, not measurements of a production AI service.

- Use case: 3
- Protection order: ['deadline', 'queue', 'retry']
- Fault order: ['duplicate-events', 'slow-documents', 'network-split']
- Exploratory run: no
- Simulated stopping time: 60.0 seconds
- Submissions offered: 60
- Completed responses: 60
- Reduced responses: 0
- Responses refused due to overload: 0
- Responses timed out: 0
- Dependency errors: 0
- Invalid requests: 0
- Circuit-open responses: 0
- Requests still pending at the stopping point: 0
- AI worker starts: 60; retries: 13
- Pending outbox records: 0
- Duplicate fictional credit effects: 0
- 95th-percentile response time: 8.287384 simulated seconds
  (This includes failed responses; pending requests are listed separately.)

## Submissions by customer group

- alpha: 32 offered; 32 completed; 0 reduced
- beta: 28 offered; 28 completed; 0 reduced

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
