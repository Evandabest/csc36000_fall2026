# Optional messaging/streaming plugin

`messaging_streaming.py` is an additional, reusable client-side plugin. It does not change the original ten plugins, their mode strings, their RPC protocol, or the Week 6 assignment. The final project's `distributed_ai_lab.py` imports it alongside an adapter to the existing reference policies.

The client chooses DIRECT, QUEUE, or STREAM and decides what the messages mean. AI jobs, notifications, retained history, knowledge updates, metrics, conversation memory, and usage are examples. A typed `Event` envelope also accepts other kinds and structured data. `Plugin.register(name, kind, handler)` registers a client handler; `Plugin.send(event, confirmed)` submits an envelope. A handler receives an acknowledgment callback and calls it when its work finishes. The event activities supplied for the final project are optional.

The settings and clock are structural, read-only interfaces. This module imports no AI application code. QUEUE removes finished work; STREAM retains records and uses a separate cursor per reader group and partition. For one queue destination, register one group for that kind and scale its workers; use a stream for multiple independent groups. This is a deterministic SQLite-backed teaching model, not a network broker.

See [the final project instructions](../final_project/README.md#choose-what-messaging-is-for) for executable examples and the distinction between publication, delivery, and completed processing. Students choose their use and configuration through flags; they do not write handlers for this assignment.

## Optional instrumentation for clients

The optional `observer` constructor argument implements the small typed interface
in `week06/telemetry.py`. Without it, the plugin works without OpenTelemetry.
The AI lab supplies a real SDK observer. `Event.telemetry` carries W3C trace
context and request metadata through retained messages and the outbox. Publication
and independent processing use linked operations rather than extending a caller
span indefinitely. This is separate from selecting an application metrics reader.
