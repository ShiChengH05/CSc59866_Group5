# Recovering Lost Events in a Distributed Pipeline for Monitoring Student-AI Interactions

**Author:** Jason Zhao

**Course:** CSC 59866

**Selected project and option:** 
Orchestrating Generative AI-based Agents for Personalized and Scalable Computing Education 

**Current assignment:** 6

**Submission deadline:** Monday, December 14, 2026, at 6:30 p.m. New York time

**Monday presentation:** December 14, 2026, at 6:30 p.m. New York time

**Last updated:** 12/14/2026

**Document status:** Final for Semester I

## Progress note

Assignment 6 completes the Semester I design and prototype. The crash test T5 now passes on real RabbitMQ: a worker that died between saving and acknowledging had its message redelivered and ignored, leaving one record and the correct flags. A failing event no longer loops forever; it is retried five times and shown as `stuck` (T11). Baseline A was built and measured: with heavy analysis its intake 95th-percentile time was 96.8 ms against 7.6 ms for design B, and an analysis crash made A fail 50 of 100 requests while B failed none ([Section 10](#10-testing-and-verification)). All 15 tests pass locally and on GitHub Actions, and the five-container Compose deployment passes its CI check. Every section now labels behavior as proposed, implemented, observed, blocked, or deferred. No Assignment 5 feedback was received ([record](#feedback-received-and-incorporated)). Still open: confirming the instructor need (A1).

## Contents

- [1 Problem research and scope](#1-problem-research-and-scope)
- [2 Requirements and system specification](#2-requirements-and-system-specification)
- [3 Alternatives and selected solution](#3-alternatives-and-selected-solution)
- [4 Architectural design](#4-architectural-design)
- [5 Component design and interfaces](#5-component-design-and-interfaces)
- [6 Data structure design](#6-data-structure-design)
- [7 Algorithm design and execution](#7-algorithm-design-and-execution)
- [8 Failures and security](#8-failures-and-security)
- [9 Implementation and feasibility](#9-implementation-and-feasibility)
- [10 Testing and verification](#10-testing-and-verification)
- [11 Operation maintenance and future work](#11-operation-maintenance-and-future-work)
- [12 Revision history and references](#12-revision-history-and-references)
- [Appendix A: Experiments E1 and E2 code and evidence](#appendix-a-experiments-e1-and-e2-code-and-evidence)

## 1 Problem research and scope
 
**Problem and affected people:** In a large introductory Python course, an instructor cannot read every student's conversations with an AI tutor. A simple rule can point the instructor to interactions worth reading, for example "three full-solution requests within ten minutes." That rule is only right if the records behind it are complete. In a system of separate services, an event can be accepted and saved, and then its message can be lost on the way to analysis. My engineering question is therefore narrow:
 
> When an accepted event is lost between intake and analysis, can the system detect the loss and retrieve the event from its saved record, so that every accepted event is eventually analyzed and shown on the instructor dashboard exactly once?
 
Retrieval means sending a lost event again, which creates a second risk: the "lost" message may only have been late and arrive twice. So the design must also make repeated deliveries harmless.
 
This is a question about **recovering lost data in a distributed system**, not about whether the tutor teaches well, whether a flag correctly identifies a struggling student, or whether students learn more.
 
| Affected people | Need | Status |
|---|---|---|
| Instructor or teaching assistant (TA) | See which students a stated rule flagged in the last day, and read the history behind each flag | **Assumed (A1), deferred.** Not confirmed with an instructor this semester; milestone S2-1 shows one instructor or TA the rule and dashboard and revises from their answer. |
| Student | Keep working while analysis runs in the background; an accepted request is never rejected because analysis is down | Design goal (Q3) |
| Course and institution | A flag is information for review, never an automatic judgment of cheating or struggling | Constraint C1 |
 
**Current workflow:**
 
1. A student asks the AI tutor for help with an assignment.
2. The interaction is recorded as an event.
3. An analysis step applies a review rule to the student's events.
4. The instructor opens a dashboard and reads the history behind each flag.
 
The difficulty is between steps 2 and 4. Recording, analysis, and the dashboard are separate parts that can fail independently, which is called **partial failure**.

![Problem workflow. 1, a student asks the AI tutor for help; 2, the request is recorded as an event; 3, analysis applies the review rule; 4, the instructor reviews flags on the dashboard. A dotted orange path from step 2 shows that if an event is lost or counted twice, a flag is missed or false and no error is reported, and the instructor sees the wrong result.](assets/problem_workflow.png)

*Figure 1. Current workflow and where it goes wrong. Steps 1–4 are the intended path; the orange path is the failure this project addresses.*
 
*Concrete scenario.* Fictional student G-S1 asks for a full solution three times in eight minutes. All three requests are accepted and saved, but the queue message for the third one (G003) is lost. The worker never sees G003, so G-S1 is never flagged, and the dashboard shows G003 as `pending analysis` forever. Nothing reports an error. The fix is a **reconciliation sweep**: a periodic check of the saved records that finds G003 has no analysis result and sends it again. If the original G003 message was only delayed and arrives later, it must be ignored rather than counted twice.
 
| Delivery failure | Effect on the rule | Effect on the instructor at step 4 |
|---|---|---|
| Accepted event's message is lost | Event never analyzed; flag missed | A student the rule should surface is not shown, and nothing reports an error |
| Event counted twice | Count too high; false flag | Time spent on a student who did not meet the rule |
| Analysis down and nothing kept | Dashboard blank or stale | Cannot tell "nothing happened" from "nothing analyzed" |
 
**Evidence:**
 
- **Documented.** Qian, Liu, and Zhu (2026) rated AI feedback in an introductory Python course at an average of 1.84 out of 5, with more than 40 percent at the lowest rating, and students receiving it did worse on debugging and the final exam than students receiving data-driven feedback ([Humanities and Social Sciences Communications](https://www.nature.com/articles/s41599-026-07920-7)). Heickal and Lan (2026), with 215 students and 6,693 submissions, found natural-language hints helped completion, while generated test cases helped only when valid ([PMLR](https://proceedings.mlr.press/v339/heickal26a.html)). Both support giving instructors records to review. Neither measures lost or duplicated events.
- **Documented, existing approaches.** Moodle supports rule-based analytics over course activity but does not interpret AI-tutor conversations ([Moodle](https://docs.moodle.org/502/en/Using_analytics)). OpenAI's [function calling](https://developers.openai.com/api/docs/guides/function-calling) and [agent orchestration](https://developers.openai.com/api/docs/guides/agents/orchestration) are building blocks, not durable delivery to an instructor view. The NSF award ([2540315](https://www.nsf.gov/awardsearch/show-award/?AWD_ID=2540315)) covers tutoring agents, instructor analytics, and orchestration; this project studies one small slice of it.
- **Observed.** In experiment E2 (Section 9), with 10 of 100 queue messages lost, a queue-only design left 10 events unanalyzed and silently missed 2 of 5 flags in 10 of 10 trials. Adding the reconciliation sweep recovered all 100 events and all 5 flags in 10 of 10 trials. In E1, a worker that counted messages instead of saved events created false flags whenever a message was repeated after a crash. The built prototype then showed the same harm and the same fix on real RabbitMQ (T10, T5 in Section 10).
- **Assumed.** That instructors want this review task (A1). It is still unconfirmed.
 
**Six-week contribution:** One working path and one reliability property. A simulator sends a fictional event to an intake service, which stores it and returns a fixed tutor reply. A queue carries it to one analysis worker that applies rule R1. A minimal dashboard shows each event, whether it was analyzed, and any flag with its reason. A reconciliation sweep re-sends any accepted event that has not been analyzed. The property: every accepted event is eventually analyzed and appears on the dashboard exactly once, even when its message is lost, delayed, or repeated.
 
| Week | Deliverable | Evidence | Status at the end of Semester I |
|---|---|---|---|
| 1 | Event contract, rule R1, fixtures, feasibility experiments E1 and E2 | Section 2 fixtures; E1 and E2 results | **Observed** (E1, E2) |
| 2 | Intake service stores events and returns fixed replies | T1, T8 pass | **Observed** (T1, T8) |
| 3 | Outbox publisher, queue, duplicate-safe worker, and reconciliation sweep | T2, T3, T10 pass | **Observed** (T2, T3, T10) |
| 4 | Dashboard shows records, status, and flags | T1, T9 pass | **Observed** (T1, T9, T11) |
| 5 | Worker outage and crash tests | T4, T5 pass | **Observed** (T4, T5) |
| 6 | 100-event reconciliation and timing | T6, T7 recorded | **Observed** (T6, T7 with baseline A) |
 
**Semester II scope (deferred):** confirming the instructor task (A1), larger load tests on more than one machine, per-student authentication and rate limiting, and, optionally, an LLM-based analyzer added as a second consumer of the same events (Section 11). Two items first planned for Semester II were finished early in Semester I: two workers on one queue (T2) and the measured comparison with the single-application baseline (T7).
 
**Exclusions:** LLM tutoring or analysis in Semester I; code execution; judging whether a student has learned or is struggling; comparing rule-based with LLM analysis; real authentication; real student data; and failure of the database or queue themselves. Learning-effect questions would need real classroom data and privacy review.
 
## 2 Requirements and system specification
 
**Key terms and labels used in this document:**

| Term or label | Meaning |
|---|---|
| F1–F6, C1–C2, Q1–Q5 | Requirement IDs: **F** = function the system must perform, **C** = correctness rule that must always hold, **Q** = quality target with a number |
| Proposed, Implemented, Observed, Blocked, Deferred | Status labels used throughout. **Proposed:** designed or set as a target but not built or not measured. **Implemented:** built in the prototype. **Observed:** seen in a recorded test or measurement, with a date and an evidence link. **Blocked:** could not be done for an outside reason. **Deferred:** moved to Semester II on purpose. |
| T1–T11 | Test IDs (Section 10). T11 was added in Assignment 6 |
| A1–A7 | Assumptions (listed below), each with how it is checked |
| X1–X7, M1–M2 | Failure scenarios and misuse cases (Section 8). Renamed from A1–A6 in Assignment 6 so they no longer share names with the assumptions |
| F-A to F-J | Test fixtures: fixed sets of fictional events with known expected results |
| E1–E3 (experiments) | Feasibility experiments in Section 9; not the same as events E1, E2, E3 in fixture F-A |
| R1 | The flag rule: 3 or more full-solution requests within 600 seconds |
| Event, accepted | One student request; it is **accepted** once intake has saved it and replied 202 |
| LLM | Large language model, the kind of AI that powers the tutor |
| TA | Teaching assistant |
| HTTP, 202, 200, 4xx, 503 | The web protocol and its reply codes: 202 accepted, 200 already accepted, 4xx rejected request, 503 service unavailable |
| SQL | The language used to read and write the PostgreSQL database |
| RabbitMQ, queue, AMQP | The message queue that carries events to the worker, and the protocol it uses |
| ack (acknowledgement) | The worker telling the queue it finished a message; unacknowledged messages are delivered again |
| Outbox | A table recording which saved events still need to be sent to the queue |
| Reconciler, sweep | A check every 10 s that re-sends any saved event not yet analyzed |
| 95th percentile | The value that 95% of measurements are at or below |
| UTC, ISO 8601 | Universal time and the standard date-time format, e.g. `2026-01-15T10:08:00Z` |

| ID | Required behavior and conditions | Acceptance check | Design and test reference |
|---|---|---|---|
| F1 | A valid event sent to the intake service is stored once and answered with HTTP 202 and a fixed tutoring reply. | Send fixture event E1. Expect 202, one row in `events`. | Section 5 `POST /events`; T1 |
| F2 | Every accepted event is delivered to the analysis worker and marked analyzed. | After fixture F-A, `processed_events` has 3 rows for S1 within 5 seconds. | Section 7 `PROCESS_MESSAGE`; T1 |
| F3 | The worker applies rule R1 exactly as defined below. | Fixtures F-A to F-E produce exactly the expected flag counts in the fixture table below. | Section 7 `PROCESS_MESSAGE` (two-sided R1 window); T2 |
| F4 | The dashboard shows every accepted event with status `pending analysis` or `analyzed`, and each flag with its reason text. | For fixture F-A: 3 event rows, all `analyzed`, 1 flag with reason. | Section 5 Dashboard; T1 |
| F5 | Invalid events are rejected with HTTP 400 and leave no stored data. | Send events missing `event_id`, with a bad `event_type`, and with `text` over 2,000 characters. Expect 3 rejections and 0 new rows. | Section 5 `POST /events` errors; T8 |
| F6 | **Lost-event retrieval.** Any accepted event that has not been analyzed 30 seconds after it was last sent is found by a reconciliation sweep, which reads the saved `events` records and sends the event again. | Drop the queue message for G003 (fixture F-J). Within 60 seconds the sweep finds G003, G003 is analyzed, and G-S1 is flagged. **Observed** in T10. | Reconciler (Sections 4, 5); T10; E2 |
| C1 | A flag is information for review. No page, field, or log may say a student cheated or is struggling. | Every flag reason contains the exact sentence "Review suggested. This is not a finding of misconduct." The dashboard source and database schema contain no field or label named cheating, struggling, or similar. | Section 5 Dashboard; T9 |
| C2 | Sending the same `event_id` repeatedly never creates more than one stored event, one processed record, or one flag. | Retry E2 five times. `events` still has 3 rows for S1 and the flag count is still 1. | Section 6 uniqueness rules; T3; E1 |
| Q1 | For a set of 100 known accepted events, the dashboard shows each exactly once: 0 missing and 0 repeated. **Observed** 12/14/2026 in T6: 100 of 100 analyzed once, 0 missing, 0 repeated, with 3 worker stops and 1 intake kill. | Reconcile the submitted ID list against dashboard rows (fixture F-G). | T6 |
| Q2 | When the worker is stopped, accepted events are kept. After the worker restarts, every kept event reaches `analyzed` within 60 seconds with no loss. **Observed** 12/14/2026 in T4: 3 kept as `pending analysis`, then all 3 `analyzed` and 1 flag within 1.5 s of restart. | Fixture F-A while the worker is stopped: 3 accepted, dashboard shows 3 `pending analysis` and 0 flags. After restart, within 60 seconds: 3 `analyzed` and 1 flag. | T4 |
| Q3 | Intake keeps accepting events while the worker is stopped. 95th-percentile response time is at most 500 ms with 10 concurrent simulated clients sending 100 events. Normal-path delay from acceptance to `analyzed` is at most 5 seconds at the 95th percentile. **Observed** 12/14/2026 (Section 10): intake answered every request with the worker stopped, 95th percentile 47.4 ms in a burst of 100; acceptance-to-analyzed 95th percentile at most 1.2 s. Met at this load on one machine. | Time each request and each acceptance-to-analyzed interval in fixture F-G. | T7 |
| Q5 | **Recovery from lost messages.** With 10 of 100 queue messages lost and 5 delayed, all 100 accepted events are analyzed within 60 seconds of the last acceptance, with 0 duplicate records and exactly the 5 expected flags. **Observed** 12/07/2026 and again 12/14/2026 in T10 with real RabbitMQ: all 10 lost events analyzed 33.8–37.0 s after first being sent, 5 flags, 0 duplicate rows. The planned 5 delayed messages were replaced by one late duplicate of G003. | Fixture F-J: compare accepted, analyzed, and flagged students against the expected lists. | T10; E2 |
| Q4 | If analysis stops after saving its result but before reporting that it finished, repeating that event's analysis changes nothing. | Fixtures F-H and F-I: stop the worker at that point and restart. F-H: exactly one E17 entry and one flag. F-I: two entries and no flag. | T5 (**observed** 12/14/2026 on real RabbitMQ); E1 |
 
**Tests referenced above.** These names tie each requirement to a test. Setups, expected results, and observed results are in Section 10.
 
| Test | Checks | Fixture |
|---|---|---|
| T1 | Normal path: events accepted, analyzed, and shown | F-A |
| T2 | Rule R1 flag counts, including both window boundaries | F-A to F-E |
| T3 | Retry after a lost reply returns the saved outcome; no extra record or flag | F-F, G003 |
| T4 | Worker stopped: events kept, analyzed after restart | F-A |
| T5 | Worker crash after commit, before acknowledgement | F-H, F-I |
| T6 | 100-event reconciliation: 0 missing, 0 repeated | F-G |
| T7 | Response time and acceptance-to-analyzed delay | F-G |
| T8 | Invalid input rejected with no stored data | Invalid events (F5) |
| T9 | Flag wording and dashboard access | F-A |
| T10 | Lost messages found and recovered by the sweep; delayed duplicates ignored | F-J |
| T11 | An event whose analysis always fails is retried 5 times, then shown as `stuck` (added in Assignment 6) | F-A |
 
**Inputs and outputs:**
 
*Ordinary example.* Fictional student S1 sends three full-solution requests within ten minutes (fixture F-A). Each is accepted with HTTP 202 and a fixed tutor reply. The worker processes all three and creates one review flag for S1. The dashboard shows 3 `analyzed` events and 1 flag reading "Review suggested. This is not a finding of misconduct. Rule R1: 3 or more full-solution requests within 600 seconds."
 
*Unsuccessful examples.* (1) An event missing `event_id` is rejected with HTTP 400 and nothing is stored. (2) A student who asks five ordinary questions (fixture F-C) must **not** be flagged; flagging them would be a false positive. (3) If the worker crashes after saving S7's second request and the message is redelivered (fixture F-I), a naive design flags S7 for three requests when only two were made. The required behavior is no flag.
 
The event format, the exact rule, and all fixtures follow.
 
### Event contract
 
Every event is one JSON object submitted by the simulator or student interface.
 
| Field | Type and allowed values | Meaning | Example |
|---|---|---|---|
| `event_id` | string, UUID or fixed fixture ID, 1 to 64 characters | Unique key chosen by the sender. Reusing it means "this is a retry." | `"E2"` |
| `student_id` | string, 1 to 32 characters | Fictional student identifier | `"S1"` |
| `session_id` | string, 1 to 32 characters | One working session | `"sess-1"` |
| `occurred_at` | ISO 8601 UTC timestamp, whole seconds | When the student sent the request | `"2026-01-15T10:04:00Z"` |
| `event_type` | `"question"` or `"full_solution_request"` | Label supplied by the simulator. The prototype does not classify text. | `"full_solution_request"` |
| `text` | string, 1 to 2,000 characters | The student's message | `"Write the whole function for me"` |
 
**Accepted** means the intake service returned HTTP 202 after the event row and its outbox row were committed in one database transaction. Everything in this document that says "accepted event" uses this definition.
 
### Rule R1 (the exact meaning of "repeated")
 
> For a student and a session, raise a **review flag** when at least **3 distinct** events with `event_type = "full_solution_request"` have `occurred_at` values within a window of **600 seconds, inclusive** (last timestamp minus first timestamp is 600 or less). At most one R1 flag exists per `(student_id, session_id)`.
 
Two implementers following this text must give the same result on every fixture below. The rule uses `occurred_at`, not arrival time, so retries and delays do not change the result. Events of type `question` are never counted. The threshold and window are placeholders that make the rule testable; they are not an educational finding and may change after the instructor interview (A1).
 
### Fixtures and exact expected results
 
All timestamps below are on 2026-01-15 UTC. "Full" means `full_solution_request`.
 
| Fixture | Students and events | Expected flags | Expected stored events |
|---|---|---|---|
| F-A ordinary flag | S1: E1 10:00:00, E2 10:04:00, E3 10:08:00, all Full | 1 flag for S1 | 3 |
| F-B below threshold | S2: E4 10:00:00 and E5 10:05:00 Full, E6 10:11:00 Full (E4 to E6 spans 660 s, so only 2 within any 600 s window) | 0 flags | 3 |
| F-C genuine learner (the unsuccessful-flag case) | S3: five events E7 to E11 of type `question` within 10 minutes | 0 flags | 5 |
| F-D boundary included | S4: E12 10:00:00, E13 10:05:00, E14 10:10:00, all Full (span exactly 600 s) | 1 flag for S4 | 3 |
| F-E boundary excluded | S5: E15 10:00:00, E16 10:05:00, E18 10:10:01, all Full (span 601 s) | 0 flags | 3 |
| F-F duplicate retry | Run F-A, then resend E2 five times unchanged | 1 flag for S1 | 3 (not 8) |
| F-H crash point | S6: E19 10:00:00, E20 10:04:00, E17 10:08:00, all Full, sent in that order so E17 is processed last and triggers the flag. The worker is stopped right after committing E17's result and before acknowledging it. | 1 flag for S6 | 3, with exactly one E17 entry |
| F-I crash on a non-triggering event | S7: E21 10:00:00 and E22 10:04:00, both Full. The worker is stopped right after committing E22's result and before acknowledging it. A correct system must **not** flag S7, who made only two requests. | 0 flags | 2 |
| F-J lost and delayed messages | F-G's 100 events. Ten queue messages are dropped and never delivered, including the flag-triggering third request of G-S1 (G003) and G-S2 (G008). Five other messages are delayed until after the sweep has run, so each arrives twice. | 5 flags (G-S1 to G-S5) | 100, all analyzed once |
| F-G reconciliation set | 20 students, 5 events each, 100 distinct IDs (`G001` to `G100`). Students G-S1 to G-S5 each have 3 Full events in a 600 s window plus 2 `question` events. The other 15 students have only `question` events. Ten randomly chosen IDs are resent. | 5 flags | 100 |
 
Event IDs are labels, not sequence numbers. E17 is reserved for the crash fixture F-H because that is the event named in earlier feedback and in test T5.
 
**Assumptions:**
 
| ID | Condition I rely on | How it is checked |
|---|---|---|
| A1 | Instructors want to review R1 flags and the history behind them | Interview one instructor or TA with the dashboard mock-up |
| A2 | The sender reuses `event_id` when it retries, so `event_id` works as the duplicate key | T3 resends one event five times; T6 resends 10 (**observed**: all returned 200, no new rows) |
| A3 | PostgreSQL and RabbitMQ stay available during tests, except where a test makes one unavailable on purpose | Health checks before each test; CI service containers have health checks |
| A4 | Fixed tutor replies are enough for testing delivery | Not checked; tutor quality is outside the question (Exclusions) |
| A5 | Simulator labels (`event_type`) are correct | Fixture files are reviewed by hand; labeling real text is excluded |
| A7 | 30 seconds is longer than normal processing takes, so the sweep rarely re-sends events that are merely slow | **Observed** at 20 events per second: normal delay 95th percentile at most 1.2 s (T7, benchmark), and T1, T4, T6 needed no re-sends. Not checked under heavy load |
| A6 | Real RabbitMQ redelivers an unacknowledged message after a worker crash, as E1 simulated | **Observed** 12/14/2026 in T5: the unacknowledged message was waiting in the queue after the crash and was redelivered on restart |
 
**Constraints:**
 
- **Time:** six weeks for the working path, as one student.
- **Tools:** Python, PostgreSQL, RabbitMQ, and a small web dashboard. The five-container Docker Compose deployment is implemented and checked in CI; on my development machine Docker images could not be downloaded, so the same programs ran as ordinary processes (**blocked** locally).
- **Data:** fictional records only. No real student data.
- **Resources:** one machine; no paid services; no LLM calls in Semester I.
- **Evaluation:** fixtures test delivery behavior and rule correctness. They cannot show that flags identify real learning difficulty or improve outcomes.
 
## 3 Alternatives and selected solution
 
Both approaches are judged against the same requirements (F1 to F6, C1, C2, Q1 to Q5) and fixtures (F-A to F-J). Both were built: B is the prototype, and A (`baseline_a.py`) reuses B's intake, analysis, and dashboard code so that only the placement of analysis differs.
 
| Approach and source | Useful behavior | Limitation | Evidence or assumption |
|---|---|---|---|
| **Simple baseline: A. Single application.** One Python app does intake, rule analysis, and the dashboard. It saves each event as `pending`, runs R1 in a background thread, and rescans `pending` rows every 10 s. Basis: rule-based analytics as in [Moodle](https://docs.moodle.org/502/en/Using_analytics). | Fewest parts. Easy to run and debug. A unique key on `event_id` blocks duplicate events. The rescan recovers from an analysis crash. | Analysis shares the intake process, so a slow or crashing analyzer can slow or stop intake (Q3 risk). Recovery waits for the next scan. | **Observed (E1):** the duplicate guard lives in the database, so A can use it too. **Observed (T7, 12/14/2026):** with heavy analysis, A's intake 95th percentile rose to 96.8 ms; when analysis crashed, A failed 50 of 100 requests. |
| **Candidate alternative: B. Separate services with a queue.** Intake service, RabbitMQ, analysis worker, dashboard. Intake saves the event and an outbox row together; a publisher sends outbox rows to the queue; the worker saves its result and a `processed_events` row together, then acknowledges; a reconciliation sweep re-sends any saved event that has not been analyzed after 30 s. Basis: [transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html), [RabbitMQ reliability guide](https://www.rabbitmq.com/docs/reliability), [PostgreSQL `ON CONFLICT`](https://www.postgresql.org/docs/current/sql-insert.html). | Intake does not depend on analysis speed or availability. The worker can be stopped, replaced, or multiplied. An LLM analyzer can later be added as another consumer without changing intake. | Three programs plus a queue. The queue may deliver a message twice, so the worker must be duplicate-safe. More to configure. | **Observed (E2):** the sweep recovered 10 of 10 lost events in 10 of 10 trials. **Observed (E1):** duplicate-safe worker correct in 60 of 60 crash and concurrent trials. **Observed (T4, T5, T7, T10):** intake stayed fast and available while analysis was stopped, slow, or crashed; real RabbitMQ redelivered after a crash. |
 
The same comparison by requirement. Each entry is marked **observed** (with its test) or **expected** (not measured for that design).

| Criterion (requirement) | A. Single application | B. Services and queue | Evidence |
|---|---|---|---|
| Lost queue message is found and re-sent; all 100 events analyzed, 5 flags (F6, Q5, fixture F-J) | Expected pass: its rescan of unanalyzed rows is also a sweep; A has no queue to lose messages from | **Observed pass** on real RabbitMQ; queue-only design failed | E2; T10 (B) |
| Retrying one event five times leaves one record and no extra flag (C2) | **Observed pass**: same intake code | **Observed pass** | T3, T6 (B); T7 (A uses the same `accept_event`) |
| Crash after saving, before reporting completion: counts stay correct (Q4) | **Observed**: the crash takes down the whole application, but nothing is counted twice after restart | **Observed pass** on real RabbitMQ | E1; T5 (B); T7 crash cell (A and B) |
| Same message processed twice at once (C2) | Not applicable (one analysis thread) | **Observed pass** with two workers | E1; T2 |
| Analysis stopped: 0 lost, all analyzed within 60 s of restart (Q2) | **Observed**: after a crash, the 50 events it accepted were all analyzed within 0.7 s of restart, but it accepted nothing while down | **Observed pass**: 100 of 100 accepted while the worker was down | T4; T7 crash cell |
| Intake stays available and 95th percentile at most 500 ms while analysis is slow or down (Q3) | **Observed:** meets 500 ms (96.8 ms with heavy analysis) but **fails availability**: 50 of 100 requests unanswered after an analysis crash | **Observed pass:** at most 7.6 ms; 0 unanswered | T7 |
| Delay from acceptance to analyzed, normal load | **Observed:** under 0.01 s (no queue hop) | **Observed:** 0.98 s at the 95th percentile, set mostly by the publisher's 1 s polling | T7 |
| Complexity | 1 program, 1 store; 77 lines on top of the shared intake and analysis code | 3 programs, 2 stores; intake 154, worker 90, dashboard 52, shared 65 lines | Counted 12/14/2026 (non-blank code lines) |
 
**Choice and reason:** I select **B, and keep A as a measured baseline.**
 
1. **Q3 is what separates the designs.** E1 showed duplicate safety (C2, Q4) comes from a database guard either design can use, so it does not justify extra services. Keeping intake fast while analysis is stopped or slow does: in A, analysis shares the intake process; in B, it does not.
2. **The planned LLM analyzer will be slow and unreliable by nature** (network calls, rate limits, outages). B lets it be added as a second consumer without touching intake.
3. **B's added risks are controlled.** A queue can lose a message or deliver it twice. E2 showed the reconciliation sweep retrieves lost events from the saved records, and E1 and E2 showed the guarded worker ignores repeats. Neither result favors B over A by itself, because A's rescan is also a sweep. What they show is that B can be made as safe as A while keeping intake independent of analysis.
4. **The time constraint has a fallback.** If B is not passing T1 to T3 by the end of week 3, I build A with the same database guard and report A-only results. *(Not needed: B passed.)*

**Outcome after measuring both (Assignment 6):** the choice holds, for a narrower reason than first stated. Under normal load A was as fast as B and analyzed events sooner, and A also met the 500 ms target with heavy analysis. B's advantage appeared only when analysis was heavy (intake stayed at about 7 ms instead of rising to about 97 ms) or crashed (B kept accepting every request; A stopped answering). So B is justified by **availability while analysis fails**, which is the part of Q3 that A cannot meet, and by the planned slower LLM analyzer. This is observed on one machine at 20 events per second with simulated heavy analysis; it is not a general claim about larger systems.
 
The two decision records below follow the usual architecture-decision-record elements of context, options considered, outcome, and tradeoffs, with a status ([Microsoft, Architecture decision record](https://learn.microsoft.com/en-us/azure/well-architected/architect-role/architecture-decision-record)).
 
### Decision 1
 
**Context and requirement:** Students' events must be accepted whether or not analysis is running (Q2, Q3), and analysis will later include slow LLM calls. Should intake and analysis run in the same program?
 
**Options:** (A) one application with a status column and rescan; (B) intake service, durable queue, separate worker.
 
**Decision and reason:** B, with A built as a baseline. B separates the step most likely to be slow or down (analysis) from the step that must stay up (intake), and E1 showed its added duplicate risk is manageable.
 
**Consequences:** More parts to run and test. An outbox is needed so an accepted event cannot be lost between saving and publishing. The dashboard may show an event as `pending analysis` for a while: it catches up eventually rather than instantly.
 
**Status and revisit condition:** Accepted and **confirmed by T7** (12/14/2026). T7 showed A meets Q3's 500 ms latency target but not its availability requirement, so the decision stands. Revisit if analysis is ever made unable to crash the intake process (for example, run as a separate process inside A), or if load tests on several machines change the latency picture.
 
### Decision 2
 
**Context and requirement:** Accepted events must never be lost (Q1, F6, Q5) and never counted twice (C2, Q4). In design B, a queue message can be lost (dropped, or the publisher stops after saving but before sending) or delivered more than once (redelivery after a crash, or a late original after a re-send). How should lost events be retrieved, and repeats handled?
 
**Options:** (1) trust the queue alone, so whatever it loses stays lost; (2) queue redelivery plus a worker that keeps a running count per student; (3) treat the saved `events` table as the source of truth: an outbox re-sends unpublished rows, a **reconciliation sweep** re-sends any accepted event with no analysis record after 30 s, and the worker records `event_id` in `processed_events` in the same transaction as its result so repeats have no effect.
 
**Decision and reason:** Option 3. In E2, option 1 left 10 of 100 events unanalyzed and missed 2 of 5 flags in every trial. With the sweep, all 100 events and all 5 flags were recovered in 10 of 10 trials, and the 5 events that then arrived twice were ignored. In E1, option 2 was wrong in 40 of 40 crash trials, including flagging a student with only two requests, while option 3's worker was correct in all 60 crash and concurrent trials.
 
**Consequences:** Retrieval depends on the saved record: an event must be in `events` before its message is sent, and kept at least until it is analyzed. The sweep deliberately creates repeats, so every worker write must be inside the transaction that records `processed_events`, and running counters are not allowed. The sweep adds one database query every 10 s. A threshold that is too short would re-send events that are merely slow (A7).
 
**Status and revisit condition:** Accepted and **confirmed on real RabbitMQ**: T10 recovered every lost event and T5 showed redelivery after a crash is ignored (both 12/14/2026). Normal processing took at most 1.2 s, far below 30 s. One refinement: a message whose analysis fails is now rejected and left to the sweep, which re-sends it at most 5 times (Section 7, T11). Revisit if a later consumer cannot write its result in the same transaction as `processed_events`, as the planned LLM analyzer cannot (Section 11).
 
## 4 Architectural design
 
The architecture is shown in three views: **context** (what is inside and outside the system), **containers** (the running parts, their messages, and saved state), and **deployment** (where each part runs). The context and container views follow the C4 model's system context and container levels ([C4 model](https://c4model.com/diagrams)). Each view is an image with a text description; the container view also has a table of steps.
 
**Distributed systems concepts this design relies on**
 
| Concept | Plain meaning | How it shapes this design |
|---|---|---|
| Partial failure | One part fails while others keep running | The worker can stop while intake keeps accepting events, so events wait in the queue (Q2, Q3) |
| At-least-once delivery | A message is redelivered until acknowledged, so it may arrive twice | Nothing accepted is lost, but the worker must handle repeats (Decision 2) |
| Idempotence | Repeating an action has no extra effect | `event_id` is the duplicate key at intake (200 on retry) and in the worker (`processed_events`) |
| Atomic transaction | Related writes are saved together or not at all | Event + outbox row together; result + `processed_events` row together |
| Eventual consistency | A view catches up after a delay | The dashboard may show `pending analysis` until the worker finishes |
| Reconciliation (anti-entropy) | Periodically compare what should exist with what does, and repair the difference | The sweep compares `events` (what was accepted) with `processed_events` (what was analyzed) and re-sends the difference. The saved record, not the queue, is the source of truth |
 
**A lost event traced through the parts (G003, fixture F-J).** (1) The simulator posts G003; intake saves it with an outbox row and replies 202, so G003 is accepted. (2) The publisher sends `{"event_id":"G003"}`, but the message is lost before reaching the worker. (3) The dashboard shows G003 as `pending analysis` and G-S1 has no flag. (4) On the next sweep after 30 s, the reconciler finds G003 has no `processed_events` row and re-sends it from the saved record (8a, 8b). (5) The worker analyzes G003, finds G-S1's third full-solution request within 600 s, and saves the flag. (6) If the original G003 message was only delayed and arrives now, the worker finds it already processed and writes nothing.
 
**A repeated event traced through the parts (E17, fixture F-H).** (1) The simulator posts E17 and intake saves it with an outbox row, then replies 202. (2) The publisher sends `{"event_id":"E17"}` to the queue. (3) The worker saves E17 in `processed_events`, finds three full-solution requests from S6 within 600 s, and saves one flag, all in one transaction. (4) If the worker crashes before acknowledging, the queue delivers E17 again; the worker sees it already processed and writes nothing. (5) The dashboard shows E17 once, as `analyzed`, and one flag for S6.
 
### Boundary and outside participants (context view)
 
![Context diagram. A simulator script standing in for students sends HTTP POST /events to the monitoring prototype and receives a 202 reply with fixed tutor text. An instructor or TA uses a web browser to send HTTP GET /dashboard and receives events, status, and review flags. The prototype accepts events, applies rule R1, re-sends lost events, and shows review flags. Dashed lines lead to an LLM API and a code-evaluation service, which are deferred and not connected in Semester I.](assets/context.png)
 
*Figure 2. Context view. The blue box is the system boundary; dashed boxes are deferred and not built.*
 
| Outside participant | Role | Crosses the boundary by |
|---|---|---|
| Simulator script | Stands in for students and the student interface. Sends fictional fixture events, repeats some, and stops and restarts the worker during tests. | HTTP POST `/events` |
| Instructor or TA | Reads which events were analyzed and which students have review flags, with the reason for each flag. | HTTP GET `/dashboard` in a browser |
| LLM API, code-evaluation service | Part of the larger NSF vision. **Not connected** in this prototype. | Nothing in Semester I |
 
The boundary excludes real students, real student data, authentication beyond a test token, and any AI service. Everything inside the boundary is built, reused, or simulated as listed under What I build, reuse, or simulate.
 
### Main parts and messages (container view)
 
![Workflow of one event. Normal path: 1, the simulator posts the event to the Intake API; 2, intake saves the event and an outbox row in PostgreSQL in one transaction; 3a and 3b, the outbox publisher reads unsent rows and publishes the event ID to the RabbitMQ queue; 4, the queue delivers it to the analysis worker, possibly more than once; 5, the worker saves the processed record and any flag in one transaction, then acknowledges; 6 and 7, the instructor opens the dashboard, which reads PostgreSQL. Recovery path: 8a, every 10 seconds the reconciler finds saved events not analyzed after 30 seconds; 8b, it re-sends them to the queue.](assets/workflow.png)

*Figure 3. Workflow of one event. Solid arrows (1–7) are the normal path; dotted orange arrows (8a–8b) are the lost-event recovery path. Step numbers match the table below.*

*Table: Main parts and messages for one event, in order. Steps 3b and 4 may repeat. Steps 2 and 5 are all-or-nothing database writes. Steps 8a and 8b are the lost-event retrieval path.*
 
| Step | From | To | Message or action | Saved state afterward | Can repeat or fail? |
|---|---|---|---|---|---|
| 1 | Simulator (simulated) | Intake API (build) | HTTP POST `/events` with the event JSON | None yet | Sender may retry with the same `event_id` |
| 2 | Intake API | PostgreSQL (reuse) | SQL: insert the event and its outbox row in one transaction; reply 202 | `events` + `outbox` row; the event is now **accepted** | A repeat finds the existing row and replies 200 |
| 3a | Outbox publisher (build) | PostgreSQL | SQL: read outbox rows not yet published | No change | Runs every 1 s |
| 3b | Outbox publisher | RabbitMQ (reuse) | AMQP publish `{"event_id": ...}`; mark the row published | Message in the durable queue; `published_at` set | May publish twice; the message may be lost |
| 4 | RabbitMQ | Analysis worker (build) | AMQP delivery with manual acknowledgement | Message held until acknowledged | Redelivered after a worker crash |
| 5 | Analysis worker | PostgreSQL | SQL: insert `processed_events` row and any flag in one transaction, then acknowledge | `processed_events` row; maybe a `flags` row | A repeat finds the `processed_events` row and writes nothing |
| 6 | Instructor browser | Dashboard (build) | HTTP GET `/dashboard` | No change | Safe to repeat |
| 7 | Dashboard | PostgreSQL | SQL: read events, status, and flags (read only) | No change | Safe to repeat |
| 8a | Reconciler (build) | PostgreSQL | Every 10 s, SQL: find accepted events with no `processed_events` row after 30 s | No change | Runs every 10 s |
| 8b | Reconciler | RabbitMQ | AMQP re-publish each lost `event_id` | New message in the queue | A late original is ignored at step 5 |
 
**Responsibilities**
 
| Part | Responsibility | Does not |
|---|---|---|
| Intake API | Validates an event against the contract (Section 2), stores it once, returns a fixed tutor reply | Analyze, or contact the broker directly |
| Outbox publisher (thread in the intake program) | Sends each unpublished outbox row to the broker; marks it published after the broker confirms | Decide anything about the event's content |
| Reconciler (thread in the intake program) | Every 10 s, finds accepted events that have no `processed_events` row 30 s after acceptance, and re-sends them. This is how a lost message is retrieved from the saved record. | Decide whether an event is a duplicate; the worker does that |
| RabbitMQ | Holds messages until a worker acknowledges them; redelivers unacknowledged messages | Guarantee single delivery |
| Analysis worker | Applies R1 once per event, writing results and the `processed_events` row together | Write to `events` or `outbox` |
| Dashboard | Shows each accepted event, its derived status, and flags with reasons | Write anything |
| PostgreSQL | Authoritative saved state (below) | Run application logic |
 
**Communication**
 
| Step | From → to | Protocol and content | Sync or async | If the receiver is down |
|---|---|---|---|---|
| 1 | Simulator → Intake API | HTTP POST, event JSON | Synchronous | Simulator gets a connection error or 503 and retries with the same `event_id` |
| 2 | Intake API → PostgreSQL | SQL transaction: insert event and outbox row | Synchronous | 503 to simulator; event **not** accepted |
| 3a, 3b | Publisher → PostgreSQL, Publisher → RabbitMQ | SQL read; AMQP publish of `{"event_id": ...}` with publisher confirms | Asynchronous to the student | Row stays unpublished and is retried every 1 s |
| 4 | RabbitMQ → Worker | AMQP delivery with manual acknowledgement | Asynchronous | Message waits in the queue |
| 5 | Worker → PostgreSQL | SQL transaction: insert `processed_events` and any flag | Synchronous for the worker | Worker does not acknowledge; message is redelivered |
| 6, 7 | Browser → Dashboard → PostgreSQL | HTTP GET; SQL read | Synchronous | Dashboard shows an error page; nothing is lost |
| 8a, 8b | Reconciler → PostgreSQL, Reconciler → RabbitMQ | SQL query for unanalyzed events older than 30 s; AMQP re-publish of `{"event_id": ...}` | Asynchronous, every 10 s | Queue down: the event stays unanalyzed and the next sweep tries again |
 
**Saved state** (what survives a restart of each part)
 
| Where | What is saved | Owner | Survives |
|---|---|---|---|
| PostgreSQL `events` | Every accepted event | Intake | Restart of any container (volume `pgdata`) |
| PostgreSQL `outbox` | Which accepted events have been published or re-sent, and which are stuck | Intake | Same |
| PostgreSQL `processed_events`, `flags` | Which events were analyzed, and R1 results | Worker | Same |
| RabbitMQ queue | Published but unacknowledged messages (persistent) | Broker | Broker restart (volume `mqdata`) |
| Intake, publisher, worker, dashboard processes | **Nothing.** They hold no state that must survive. | — | They can be killed at any time; state is rebuilt from the stores |
 
Because the four programs keep no saved state, a crash of any of them is recovered by restarting it. That is the property E1 tested for the worker.
 
### Where parts run (deployment view)
 
![Deployment diagram. One laptop runs the simulator and tests and a browser on the host. Five containers run under Docker Compose on the same laptop: intake on port 8000, which also runs the publisher and reconciler; dashboard on port 8080; rabbitmq on port 5672; worker, which tests stop and restart; and postgres on port 5432. Intake publishes to rabbitmq and writes to postgres; rabbitmq delivers to the worker, which writes to postgres; the dashboard reads postgres. Volumes mqdata and pgdata keep data across container restarts.](assets/deployment.png)
 
*Figure 4. Deployment view. Everything runs on one machine. Blue shapes are the reused stores; dashed cylinders are volumes that survive restarts. Implemented as [`compose.yaml`](compose.yaml) and checked in CI; on my development machine the same programs run as ordinary processes (Section 9).*
 
- **One machine.** All parts run on one machine under Docker Compose ([`compose.yaml`](compose.yaml)), so there is no real network failure between machines. That is an excluded condition (Section 8).
- **Shared dependencies.** Every program depends on PostgreSQL. Intake's publisher and the worker depend on RabbitMQ. If PostgreSQL is down, nothing can be accepted (503).
- **Separate containers on purpose.** The worker can be stopped and restarted alone (`docker compose stop worker`) while intake keeps running; the CI Compose check does exactly this.
- **Ports** are fixed so test scripts can reach intake (8000) and the dashboard (8080).
 
### What I build, reuse, or simulate
 
| Item | Build, reuse, or simulate | Notes |
|---|---|---|
| Intake API and outbox publisher | **Build** | FastAPI with uvicorn; built in Assignment 5 (`prototype/intake.py`) |
| Reconciler | **Build** | **Implemented**: thread in `prototype/intake.py`; observed in T10 and T11 |
| Analysis worker | **Build** | **Implemented**: `prototype/worker.py`, grown from E1's [`worker.py`](#appendix-a-experiments-e1-and-e2-code-and-evidence) |
| Dashboard | **Build** | **Implemented**: one server-rendered HTML page plus a JSON summary (`prototype/dashboard.py`) |
| Simulator and fixture files | **Build** | **Implemented as the test harness** (`prototype/stack.py`, `prototype/fixtures.py`): plays students, retries, and injects failures. A stand-alone simulator program is not built |
| Baseline A (single application) | **Build** | **Implemented** for comparison only (`prototype/baseline_a.py`), reusing the same intake, analysis, and dashboard code |
| Container image and Compose file | **Build** | **Implemented** (`prototype/Dockerfile`, `compose.yaml`); runs in CI. **Blocked** on my development machine, which cannot download images |
| PostgreSQL 16 | **Reuse** | Official image in CI and Compose; installed directly on my development machine |
| RabbitMQ | **Reuse** | 3.12.1 in local runs, 3.13 image in CI; used for real in T10 |
| psycopg 3, an AMQP client (pika) | **Reuse** | Python libraries |
| Students and their messages | **Simulate** | Fictional fixtures F-A to F-J |
| AI tutor replies | **Simulate** | Fixed text |
| Broker redelivery in E1 | **Simulate** | The E1 harness resent unacknowledged messages; T5 later used real RabbitMQ |
| Lost messages, crashes, failing events, heavy analysis | **Simulate** | Test-only worker settings `DROP_IDS`, `CRASH_AFTER_COMMIT`, `FAIL_IDS`, and `ANALYSIS_CPU_MS`; the broker, database, and recovery logic are real |
| LLM, code evaluation, real authentication | **Deferred** | See Section 1 scope |
 
**Implementation status:** **Implemented** as shown, with three notes. (1) **Where parts run:** the five-container deployment in Figure 4 exists as [`compose.yaml`](compose.yaml) and is checked in CI (`compose-smoke`). On my development machine Docker could not download images (**blocked**), so the tests there run the same three programs as ordinary processes against PostgreSQL and RabbitMQ installed directly; the CI test job does the same with service containers. (2) The dashboard also serves a JSON summary (`/api/summary`) that the tests read. (3) There is **no dead-letter queue**, by decision: a message whose analysis fails is rejected, and the sweep re-sends it at most 5 times before marking it `stuck` (Section 7). The saved record, not a second queue, keeps every failed event visible.

## 5 Component design and interfaces
 
| Component | Responsibility | Input | Output or state change | Requirements served |
|---|---|---|---|---|
| Intake API | Validate an event, store it exactly once, answer the sender | HTTP POST `/events` with event JSON and `X-Sender-Token` | Inserts one `events` row and one `outbox` row (new event only); returns 202, 200, 400, 401, 409, or 503 | F1, F5, C2, Q3 |
| Outbox publisher | Move accepted events onto the queue | `outbox` rows where `published_at` is empty | Message `{"event_id": ...}` on `events.to_analyze`; sets `published_at` after broker confirm | F2, Q1 |
| Reconciler | Find accepted events that were never analyzed and send them again | Timer every 10 s; saved `events` and `processed_events` records | Re-publishes each unanalyzed event last sent over 30 s ago; updates `outbox.last_sent_at` and `resend_count`; marks `stuck` after 5 re-sends | F6, Q1, Q5 |
| Analysis worker | Apply R1 once per event | Delivered message `{"event_id": ...}` | Inserts one `processed_events` row; may insert one `flags` row; acknowledges message | F2, F3, C2, Q2, Q4 |
| Dashboard | Show events, derived status, and flags to an instructor | HTTP GET `/dashboard` with instructor token | HTML page; no state change | F4, C1 |
| Simulator | Send fixtures, resend duplicates, stop and restart the worker, record timings | Fixture files | HTTP requests; test log and timing file | All tests |
 
**Critical operation:** `POST /events`, which accepts one student-AI interaction event. Its purpose is to durably accept each event exactly once. It defines when an event becomes **accepted**. Every later guarantee (Q1: nothing lost; Q2: kept during an outage) applies only to accepted events. It directly implements **F1** (store once and reply), **F5** (reject invalid input with no stored data), and **C2** (a repeated `event_id` never creates a second record).
 
**Input:** One JSON body with the six fields of the event contract (Section 2). **Caller identity:** the simulator (later, the student interface), identified by header `X-Sender-Token`. In the prototype this is one fixed test token. Per-student authentication is **deferred** to Semester II (Section 8).
 
| Field | Type and allowed values | Required |
|---|---|---|
| `event_id` | string, 1 to 64 characters | Yes |
| `student_id` | string, 1 to 32 characters | Yes |
| `session_id` | string, 1 to 32 characters | Yes |
| `occurred_at` | ISO 8601 UTC timestamp, whole seconds | Yes |
| `event_type` | `"question"` or `"full_solution_request"` | Yes |
| `text` | string, 1 to 2,000 characters | Yes |
 
Example input (successful):
 
```http
POST /events
X-Sender-Token: test-token
Content-Type: application/json
 
{"event_id":"E2","student_id":"S1","session_id":"sess-1",
 "occurred_at":"2026-01-15T10:04:00Z","event_type":"full_solution_request",
 "text":"Write the whole function for me"}
```
 
**Output:**
 
| Field | Meaning |
|---|---|
| HTTP status | 202 new and accepted; 200 already accepted with identical content (the saved outcome); 400, 401, 409, 413, 503 errors (below) |
| `event_id` | Echo of the input key |
| `status` | `"accepted"` for 202 and 200; otherwise `"rejected"` |
| `tutor_reply` | Fixed text for 202 and 200 |
| `error` | For 4xx and 5xx: a short code and the field name, if any |
 
Example output for the request above, as a new event:
 
```http
HTTP/1.1 202 Accepted
{"event_id":"E2","status":"accepted","tutor_reply":"Try tracing the loop by hand first."}
```
 
The same request sent again (a retry after a timeout) returns:
 
```http
HTTP/1.1 200 OK
{"event_id":"E2","status":"accepted","tutor_reply":"Try tracing the loop by hand first."}
```
 
**State changes:**
 
| Case | `events` | `outbox` | Queue |
|---|---|---|---|
| 202 new event | +1 row | +1 row (`published_at` empty) | Nothing yet; the publisher sends it within about 1 s |
| 200 same ID, same content | No change | No change | No change |
| 400, 401, 409, 503 | No change | No change | No change |
 
Both inserts in the 202 case happen in **one transaction**, so there is never an `events` row without its `outbox` row.
 
After the first request, `events` has E2 and `outbox` has E2 unpublished. After the retry, nothing has changed and there is still one E2 row. This is the C2 check in T3.
 
**Errors:** Unsuccessful examples and the appropriate caller action for each:
 
| Request | Response | State change | Caller action |
|---|---|---|---|
| Same body as above but `"event_type":"give_me_code"` | `400 {"status":"rejected","error":"invalid_value","field":"event_type"}` | None | Fix the event; do not retry unchanged |
| Body with no `event_id` | `400 {"status":"rejected","error":"missing_field","field":"event_id"}` | None | Fix the event |
| Valid body but `"occurred_at":"2026-01-15T10:20:00Z"` sent at 10:08 server time | `400 {"status":"rejected","error":"future_timestamp","field":"occurred_at"}` | None | Fix the sender's clock |
| Body larger than 4 KB | `413 {"status":"rejected","error":"body_too_large"}` | None | Send a smaller event |
| `event_id` `"E2"` again but with `"text":"Explain loops"` | `409 {"status":"rejected","error":"id_reused_with_different_content"}` | None; original E2 kept | Sender bug: use a new `event_id` for new content |
| Valid body, header `X-Sender-Token: wrong` | `401 {"status":"rejected","error":"unauthorized"}` | None | Fix the token |
| Valid body while PostgreSQL is stopped | `503 {"status":"rejected","error":"store_unavailable"}` | None; transaction rolled back | Retry later with the **same** `event_id` |
| Valid body, but no response arrives before the sender's timeout | None received; **outcome unknown** to the sender | Event may or may not have been saved | Retry with the **same** `event_id`: a 202 or 200 then confirms it is accepted, never twice |
 
**Repeated or overlapping calls:** Using a client-chosen request identifier so a retry is recognized as the same action follows Amazon's guidance on idempotent APIs ([Amazon Builders' Library](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/)). Two identical requests for E2 arriving at the same moment both try `INSERT ... ON CONFLICT (event_id) DO NOTHING`. PostgreSQL lets one insert succeed (202). The other sees the conflict and returns 200. E1 tested this same database mechanism for the worker's `processed_events` table (20 of 20 concurrent trials correct). At intake, sequential retries are **observed** in T3 and T6 (every retry returned 200 and stored nothing new); two identical requests arriving at exactly the same moment were not tested at intake.
 
**Details resolved in Assignment 4** (the open items from Assignment 3):

| Detail | Decision | Where it lives |
|---|---|---|
| What "identical content" means for 200 versus 409 | All six fields equal after parsing, with `occurred_at` compared as a moment in time and `text` compared exactly. Stored as `content_hash`, the SHA-256 of the fields in a fixed format, so the check is one comparison. | `events.content_hash` (Section 6) |
| Timeout: the sender cannot tell whether a request was saved | Retry with the **same** `event_id` up to 5 times, waiting 1, 2, 4, 8 s between tries. A 202 or 200 confirms acceptance; 200 returns the saved outcome. | **Implemented** in the harness (`stack.send_with_retry`), used in T6; T3 |
| `occurred_at` far in the future | Reject if more than 300 s ahead of server time (400 `future_timestamp`). Past timestamps are accepted. | `ACCEPT_EVENT` (Section 7); **observed** in T8 |
| Request size | Bodies over 4 KB are rejected (413); `text` over 2,000 characters is rejected (400). Rate limiting is **deferred** (misuse M2). | `ACCEPT_EVENT`; **observed** in T8 |
| An event that is never analyzed | After 5 re-sends, the event is marked `stuck` and shown on the dashboard as a warning instead of being re-sent forever. | `outbox.resend_count`, `outbox.stuck` (Section 6); **observed** in T11 |

The 30 s sweep threshold is kept: the measured normal delay from acceptance to analyzed was at most 1.2 s at the 95th percentile (Section 10), so 30 s leaves a wide margin. It has not been checked under heavy load (A7).

The worker's operation is specified as `PROCESS_MESSAGE` in Section 7. Its tested code is in [Appendix A](#appendix-a-experiments-e1-and-e2-code-and-evidence).
 
### Lost-event retrieval: `RECONCILE` (reconciliation sweep)
 
This second operation is how the design retrieves a lost event. It implements **F6** and supports **Q1** and **Q5**.
 
| Part of the contract | Definition |
|---|---|
| Trigger and caller | A timer inside the intake program, every 10 s. No outside caller. |
| Input | The saved records: `outbox` rows (when each event was last sent, how often re-sent) and `processed_events`. |
| Selection rule | Events with **no** `processed_events` row, not `stuck`, and last sent more than **30 s** ago. |
| Output | One queue message `{"event_id": ...}` per selected event, and a log line listing the re-sent IDs. |
| State changes | For each re-sent event: `outbox.last_sent_at` = now, `resend_count` + 1, and `stuck` = true when it reaches 5. Nothing in `events`, `processed_events`, or `flags` changes. |
| Repeats | Re-sending is always safe: if the original message was only late, the worker ignores the second copy (`processed_events` key). A still-unanalyzed event is re-sent at most every 30 s, up to 5 times, then shown as `stuck`. |
| Errors | Database unreachable: skip this sweep and try in 10 s. Queue unreachable: the event stays selected and the next sweep tries again. |
 
*Successful example (fixture F-J).* At the first sweep, 15 events have no analysis record: the 10 whose messages were lost and the 5 still delayed. All 15 are re-sent. Afterward, all 100 events have a `processed_events` row and the 5 late originals are ignored. This was observed in E2; on real RabbitMQ, T10 observed the 10 lost events re-sent and analyzed and one late duplicate ignored.
 
*Unsuccessful example.* If the sweep threshold were 0 s, an event accepted a moment ago and still on its way would be re-sent needlessly. That is harmless for correctness but wastes work, which is why the threshold must exceed normal processing time (A7).
 
**Resolved:** re-send limit of 5, after which the event is shown as `stuck` (observed in T11); 30 s threshold kept after measuring normal delays (above).

**Implementation status:** `POST /events` is **implemented** as specified above, and every response code is **observed** over HTTP: 202 for a new event and **200 with the saved outcome** for five identical retries (T1, T3), 409 for a reused ID with different content (T3), and 400, 413, 401, and 503 for the error rows (T8, 12/14/2026), with nothing stored in any rejected case. Two small differences from the contract: an over-long field returns 400 with error `too_long`, and a body that is not JSON returns 400 with `invalid_json`. The 503 case was observed with intake pointed at a database address where nothing listens, not by stopping a running database. A request now waits at most 5 s (`POOL_TIMEOUT_S`) for the database before 503. The reconciler contract is implemented as written and observed in T10 and T11.

## 6 Data structure design

All saved state lives in one PostgreSQL database and one RabbitMQ queue. The examples follow event **G003**: student G-S1's third full-solution request, the event whose lost message is recovered in E2 and T10.

| Record or structure | Fields and example values | Relationships and rules | Persistence |
|---|---|---|---|
| `events` (one row per accepted event) | `event_id` TEXT, primary key, 1 to 64 chars: `"G003"`<br>`student_id` TEXT, 1 to 32: `"G-S1"`<br>`session_id` TEXT, 1 to 32: `"sess-1"`<br>`occurred_at` TIMESTAMPTZ: `2026-01-15 10:08:00+00`<br>`event_type` TEXT, `question` or `full_solution_request`: `"full_solution_request"`<br>`text` TEXT, 1 to 2,000 chars: `"Write the whole function for me"`<br>`content_hash` CHAR(64), SHA-256 of the six fields in canonical form: `"9f2c…e41a"`<br>`received_at` TIMESTAMPTZ, set by the server: `2026-01-15 10:08:01+00` | `event_id` is unique. A row is never updated after insert. Inserted in the same transaction as its `outbox` row. | Survives every restart (volume `pgdata`) |
| `outbox` (delivery state of each accepted event) | `event_id` TEXT, primary key, references `events`: `"G003"`<br>`published_at` TIMESTAMPTZ or empty: `10:08:02+00`<br>`last_sent_at` TIMESTAMPTZ or empty: `10:08:02+00`<br>`resend_count` INTEGER ≥ 0, default 0: `1`<br>`stuck` BOOLEAN, default false: `false` | Exactly one `outbox` row per `events` row. `resend_count` only increases. `stuck` becomes true when `resend_count` reaches 5. | Survives every restart |
| `processed_events` (analysis finished) | `event_id` TEXT, primary key, references `events`: `"G003"`<br>`processed_at` TIMESTAMPTZ: `10:08:40+00` | At most one row per event. Its existence means "analyzed." Inserted in the same transaction as any flag. | Survives every restart |
| `flags` (rule R1 results) | `flag_id` BIGINT, generated: `1`<br>`student_id` TEXT: `"G-S1"`<br>`session_id` TEXT: `"sess-1"`<br>`rule_id` TEXT: `"R1"`<br>`trigger_event_id` TEXT, references `events`: `"G003"`<br>`reason` TEXT: `"Review suggested. This is not a finding of misconduct. Rule R1: 3 or more full-solution requests within 600 seconds."`<br>`created_at` TIMESTAMPTZ: `10:08:40+00` | Unique on (`student_id`, `session_id`, `rule_id`): at most one R1 flag per student and session. | Survives every restart |
| Queue message on `events.to_analyze` | Body: `{"event_id":"G003"}`<br>Delivery flags: persistent, manual acknowledgement | Carries only the ID; the worker reads the event from `events`. The same ID may appear more than once. | Survives a broker restart (volume `mqdata`) until acknowledged |
| Dashboard status (derived, not stored) | `analyzed` / `pending analysis` / `stuck` | `analyzed` if a `processed_events` row exists; else `stuck` if `outbox.stuck` is true; else `pending analysis` | Recomputed on every page load |

**Relationships:** one `events` row has exactly one `outbox` row, zero or one `processed_events` row, and may be the trigger of zero or one `flags` row. Many events from the same student and session can count toward one flag. The queue message is a pointer to an `events` row, not a copy.

![Data diagram. The events table (event_id G003, student G-S1, session sess-1, occurred_at 10:08:00, event_type full_solution_request, content_hash, received_at) has exactly one outbox row (published_at, last_sent_at, resend_count 1, stuck false), zero or one processed_events row (processed_at 10:08:40), and may trigger zero or one flags row (student G-S1, rule R1, reason Review suggested).](assets/data.png)

*Figure 5. Data records and relationships, with sample values for event G003. One event has exactly one outbox row, at most one processed record, and can trigger at most one flag.*

**Ownership:**

| Fact | Authoritative place | Only writer |
|---|---|---|
| An event was accepted | `events` row | Intake API |
| An event was sent, re-sent, or is stuck | `outbox` row | Intake program (publisher and reconciler threads) |
| An event was analyzed | `processed_events` row | Analysis worker |
| A student met rule R1 | `flags` row | Analysis worker |
| A message is waiting for the worker | RabbitMQ queue | Publisher and reconciler add; broker removes on acknowledgement |

The queue is **not** authoritative: a missing message does not mean a missing event. That is what lets the reconciler retrieve lost events from `events`.

**Uniqueness and correctness rules:**

1. `events.event_id` is unique, so a repeated request cannot create a second event (C2).
2. `processed_events.event_id` is unique, so a repeated delivery cannot be analyzed twice (C2, Q4).
3. `flags` is unique on (`student_id`, `session_id`, `rule_id`), so overlapping workers cannot create two R1 flags for one student.
4. An event and its outbox row are committed together, so every accepted event can be found by the reconciler (F6).
5. A result and its `processed_events` row are committed together, so "analyzed" never exists without its result, and vice versa.
6. R1 counts rows in `events`, never messages, so re-sent or repeated messages cannot change a count.

**Invalid combinations:** how each is prevented or detected.

| Invalid combination | Prevented or detected by |
|---|---|
| Two events with one `event_id` | Primary key on `events.event_id` |
| Same `event_id` sent with different content | Intake compares `content_hash`; returns 409 and keeps the original |
| Event with no outbox row | Same transaction at intake; reconciliation query in T6 reports any |
| `processed_events` or `flags` row for an event that does not exist | Foreign keys to `events` |
| Two R1 flags for one student and session | Unique constraint on `flags` |
| `event_type` outside the two allowed values | Check constraint, plus 400 at intake |
| `occurred_at` more than 5 minutes ahead of server time | Rejected at intake with 400; prevents a wrong clock from creating or hiding flags |
| Negative `resend_count`, or `stuck` true with `resend_count` below 5 | Check constraints on `outbox` |

**Retention and deletion:** all prototype data is fictional. The tests delete it before every run by recreating the tables and emptying the queue (`stack.reset_state()`); in the Compose deployment, `docker compose down -v` deletes the `pgdata` and `mqdata` volumes. In real use, an event would have to be kept at least until it is analyzed, or the reconciler could not retrieve it, and for the course term so instructors can review history. Deleting an event would require deleting its `outbox`, `processed_events`, and any `flags` that cite it, then re-running R1 for that student, because the count may fall below 3. Retention for real student data needs a course policy and consent, which are outside this prototype.

**Implementation status:** **Implemented** in [`schema.sql`](prototype/schema.sql): all four tables with the keys and check constraints above, plus one index on `events(student_id, session_id, event_type, occurred_at)` for the rule R1 query. No schema change was needed in Assignment 6. One meaning changed after testing in Assignment 5: `flags.trigger_event_id` is **the first analyzed event that finds the rule met**, not necessarily the third request. In T1 the flag for S1 was triggered by E1, because all three requests were already saved when E1 was analyzed. The uniqueness rules are **observed** holding with two workers (T2), after a crash (T5), and across 100 events with stops and an intake kill (T6): never more than one row per event.

## 7 Algorithm design and execution

The critical path is `ACCEPT_EVENT` (Section 5, `POST /events`), followed by `PUBLISH_OUTBOX`, `PROCESS_MESSAGE`, and the recovery path `RECONCILE`. Each protected write is marked **[one transaction]**: all of its writes are saved together or none are.

```text
ALGORITHM ACCEPT_EVENT(body, token)                      -- Intake API, POST /events
    if token is not the sender token           -> return 401, store nothing
    if body is over 4 KB                       -> return 413, store nothing
    if a field is missing, has a wrong type,
       or event_type is not allowed            -> return 400 with field name, store nothing
    if occurred_at > server_now + 300 s        -> return 400 "future_timestamp"
    h = SHA256(canonical JSON of the six fields)
    BEGIN [one transaction]
        n = INSERT INTO events(..., content_hash = h) ON CONFLICT (event_id) DO NOTHING
        if n = 1:
            INSERT INTO outbox(event_id)                 -- published_at, last_sent_at empty
            COMMIT                                       -- the event is now ACCEPTED
            return 202 {event_id, "accepted", tutor_reply}
        existing_hash = SELECT content_hash FROM events WHERE event_id = body.event_id
        COMMIT                                           -- nothing changed
        if existing_hash = h -> return 200 {event_id, "accepted", tutor_reply}   -- saved outcome
        else                 -> return 409 "id_reused_with_different_content"
    on database error: ROLLBACK, return 503 (event NOT accepted; caller retries same event_id)

ALGORITHM PUBLISH_OUTBOX()                               -- publisher thread, every 1 s
    rows = SELECT event_id FROM outbox WHERE published_at IS NULL
           ORDER BY event_id FOR UPDATE SKIP LOCKED LIMIT 100
    for each row:
        publish {"event_id": row.event_id} as persistent; wait for broker confirm
        if confirmed: UPDATE outbox SET published_at = now(), last_sent_at = now()
    -- crash between publish and UPDATE: row is published again later (duplicate, harmless)

ALGORITHM PROCESS_MESSAGE(message)                       -- worker, one message at a time
    id = message.event_id
    BEGIN [one transaction]
        n = INSERT INTO processed_events(event_id = id) ON CONFLICT DO NOTHING
        if n = 0:                                        -- already analyzed: a repeat
            ROLLBACK; ACK message; return
        e = SELECT * FROM events WHERE event_id = id
        if e.event_type = "full_solution_request":
            times = SELECT occurred_at FROM events
                    WHERE student_id = e.student_id AND session_id = e.session_id
                      AND event_type = "full_solution_request"
                      AND occurred_at BETWEEN e.occurred_at - 600 s AND e.occurred_at + 600 s
                    ORDER BY occurred_at
            if some 3 consecutive values in times span <= 600 s:          -- rule R1
                INSERT INTO flags(e.student_id, e.session_id, "R1", id, REASON)
                    ON CONFLICT (student_id, session_id, rule_id) DO NOTHING
        COMMIT
    ACK message                                          -- only after COMMIT
    on an analysis error before COMMIT: ROLLBACK; REJECT the message without requeue
        -- the event stays saved and unanalyzed, so RECONCILE re-sends it later;
        -- after 5 re-sends it is marked stuck (no endless loop, no dead-letter queue)
    if the worker process dies before ACK: the broker redelivers when a worker reconnects

ALGORITHM RECONCILE()                                    -- reconciler thread, every 10 s
    rows = SELECT o.event_id FROM outbox o
           LEFT JOIN processed_events p ON p.event_id = o.event_id
           WHERE p.event_id IS NULL AND o.stuck = false
             AND o.last_sent_at < now() - 30 s
           FOR UPDATE OF o SKIP LOCKED LIMIT 500
    for each row:
        publish {"event_id": row.event_id} as persistent; wait for broker confirm
        if confirmed:
            UPDATE outbox SET last_sent_at = now(), resend_count = resend_count + 1,
                              stuck = (resend_count + 1 >= 5)
            log "re-sent", row.event_id
    on database error: skip this sweep; on broker error: leave row, retry next sweep
```

**Why R1 looks both before and after the event (a refinement found in Assignment 4):** E1 and E2 used a one-sided window, counting only requests in the 600 s **before** the event being analyzed. Tracing overlapping workers showed a gap. If G-S1's three requests are analyzed out of order, for example G003 first while G002 is still being saved, a one-sided window can miss the flag. With a two-sided window, the **last** of the three events to be analyzed always sees all three: each event is saved before its message is sent, so by the time the last one is analyzed, the other two are already saved. A short script that tried every possible order of saving and analyzing G-S1's three events supported this: the one-sided window raised the flag in only 66 of 90 orders, the two-sided window in all 90 (that script was not kept, so treat these counts as unverified). The kept check is T2, which **observed** the same flags on the running system with two workers and with events sent in reverse order.

**Normal sequence:** event G003, nothing fails.

![Normal sequence for G003: 1 simulator posts G003 to intake; 2 intake inserts the event and outbox row in one transaction and commits, so G003 is accepted; 3 intake replies 202; 4 publisher reads unsent rows; 5 publishes G003 to RabbitMQ; 6 sets published_at; 7 RabbitMQ delivers G003 to the worker; 8 worker inserts processed_events and the flag for G-S1 in one transaction; 9 worker acknowledges.](assets/seq_normal.png)

*Figure 6. Normal sequence for G003.*

1. The simulator sends G003. 2. Intake saves the event and outbox row in one transaction; G003 is now accepted. 3. Intake replies 202. 4–6. The publisher reads the unsent row, publishes G003, and records `published_at`. 7. RabbitMQ delivers G003. 8. The worker saves `processed_events` and G-S1's flag in one transaction. 9. It acknowledges. Saved state afterward: `events`, `outbox` (published), `processed_events`, and `flags` all hold G003. The dashboard shows G003 as `analyzed` and one flag for G-S1.

**Interrupted sequence:** the queue message for G003 is lost (the selected adverse scenario, Section 8).

![Lost-message sequence for G003: 1 to 3 G003 is posted, saved, and accepted with 202; 4 publisher publishes G003 but the message is lost, so the worker never sees it and G-S1 is not flagged; 5 every 10 seconds the reconciler queries for events with no processed row last sent over 30 seconds ago; 6 the database returns G003; 7 the reconciler re-publishes G003; 8 it sets last_sent_at and resend_count to 1; 9 RabbitMQ delivers G003; 10 the worker inserts processed_events and the flag in one transaction; 11 it acknowledges. A late original copy would be ignored.](assets/seq_lost.png)

*Figure 7. Interrupted sequence: G003's message is lost and the reconciler retrieves it from the saved record.*

- **Failure point:** after step 4, the message disappears before the worker receives it.
- **Surviving state:** `events` and `outbox` hold G003 (`published_at` and `last_sent_at` set). There is no `processed_events` row and no flag. The dashboard shows G003 as `pending analysis`, and G-S1 is not flagged.
- **What the caller observes:** nothing wrong. The simulator already received 202 at step 3, which was correct, because G003 was accepted.
- **Recovery:** at the first sweep at least 30 s after `last_sent_at`, the reconciler finds G003 (steps 5–6), re-publishes it (step 7), and records the re-send (step 8). The worker then analyzes it normally (steps 9–11). If the original message was only delayed and arrives later, the worker finds the `processed_events` row and writes nothing.
- **Worst-case recovery time:** 30 s threshold + up to 10 s until the next sweep + processing time, which fits Q5's 60 s target. **Observed** in T10: 33.8–37.0 s for each of 10 lost events.

**Second interrupted sequence:** the worker crashes after saving, before acknowledging.

![Crash sequence: 1 RabbitMQ delivers G003; 2 the worker inserts processed_events and the flag in one transaction, which commits; the worker crashes before acknowledging, so RabbitMQ redelivers; 3 G003 is delivered again; 4 the worker tries to insert processed_events; 5 the database reports a conflict with 0 rows, so the worker rolls back and writes nothing; 6 the worker acknowledges.](assets/seq_crash.png)

*Figure 8. Interrupted sequence: the worker crashes after saving but before acknowledging.*

The worker's transaction committed (step 2), so `processed_events` and the flag are saved. The broker never got the acknowledgement, so it redelivers (step 3). The repeat finds the `processed_events` row (steps 4–5), writes nothing, and acknowledges (step 6). E1 observed this in 20 of 20 trials with a simulated broker, and T5 **observed** it on real RabbitMQ (12/14/2026): after the crash the message was back in the queue, and on restart the worker logged `ACK E17 DUPLICATE ignored`.

**Retry after a lost reply:** the request is saved, but the 202 reply never reaches the simulator.

![Lost-reply sequence: 1 the simulator posts G003; 2 intake inserts the event and outbox row and commits, so G003 is accepted; 3 the 202 reply is lost and the simulator times out without knowing the outcome; 4 the simulator posts G003 again with the same event_id; 5 intake inserts with ON CONFLICT DO NOTHING; 6 the database returns 0 rows and the content hash matches; 7 intake replies 200 OK with the saved outcome.](assets/seq_retry.png)

*Figure 9. Retry after a lost reply returns the saved outcome.*

The simulator cannot tell whether G003 was saved, so it sends it again with the same `event_id`. The insert finds the existing row, the content hash matches, and intake returns **200 with the saved outcome**. There is still one G003 row and one outbox row. **Observed** in T3.

**Overlapping activity:** how the correctness rule (C2: one record, one analysis, at most one flag) holds.

| Overlapping activities | What could go wrong | Mechanism that prevents it |
|---|---|---|
| Two identical `POST /events` for G003 at the same moment | Two G003 rows | Primary key on `events.event_id`: one insert wins (202); the other conflicts and returns 200 |
| Two workers receive G003 at once (redelivery during a slow first attempt) | G003 analyzed twice | Primary key on `processed_events`: the second insert waits for the first transaction, then conflicts and writes nothing (E1: 20 of 20 correct; T2: two real workers, one row per event) |
| Reconciler re-sends G003 while the original message is only delayed | G003 analyzed twice | Same `processed_events` key; the second copy is ignored (E2: 5 of 5 late copies ignored; T10: late copy of G003 ignored) |
| Publisher and reconciler both send G003 | Duplicate messages | Harmless for the same reason; `SKIP LOCKED` also stops two sweeps from selecting the same row at once |
| Two workers analyze G002 and G003 for G-S1 at the same time | Flag missed, or two flags | Two-sided R1 window: the last-analyzed event sees all three; unique key on `flags` keeps at most one (T2: correct flags in both orders) |
| Intake saves G004 while the reconciler is sweeping | G004 re-sent too early | Reconciler only selects rows whose `last_sent_at` is more than 30 s old |

**Resource estimate:** Assume 500 students sending 20 events a day: 10,000 events a day, about 0.12 per second on average. Each event costs one insert at intake and two small indexed queries plus one or two inserts at the worker. Each sweep reads only unanalyzed rows, normally a handful. At about 1 KB per event across the four tables, storage grows by about 10 MB a day. One worker and a 10 s sweep are therefore enough for the prototype. This is an estimate, not a measurement. For comparison, T7 **observed** 20 events per second, about 170 times the estimated average, with a 95th-percentile acceptance-to-analyzed delay of at most 1.2 s on a 2-CPU machine.

**Implementation status:** All four algorithms are **implemented** as written above: `ACCEPT_EVENT` and the two threads in `intake.py`, and `PROCESS_MESSAGE` in `worker.py`. Two points from testing. (1) **Fixed in Assignment 6:** the Assignment 5 worker returned a failed message to the queue immediately and without limit, so one event that always failed would loop forever. It now rejects the message without requeue and leaves the event to `RECONCILE`, which re-sends it at most 5 times and then marks it `stuck`. T11 **observed** exactly 6 attempts (the first delivery and 5 re-sends), then `stuck` on the dashboard (Figure 10). (2) The two-sided R1 window affects lost messages more than expected. When all of a student's requests are saved before any is analyzed, losing one message does not hide the flag (observed in Assignment 5, [T10_variant_burst.json](evidence/T10_variant_burst.json)). A flag is missed only when earlier requests are analyzed before the last one arrives, which T10 tests.

## 8 Failures and security

Failure scenarios are numbered X1–X7 (renamed from A1–A6 in Assignment 6, so they are not confused with assumptions A1–A7). The last column gives the latest status.

| Scenario | State that may survive | Expected behavior (what the caller observes, and the recovery) | Check and status |
|---|---|---|---|
| **X1. Queue message lost** (G003's message disappears between publisher and worker) | `events` and `outbox` hold G003, marked published. No `processed_events` row, no flag. | **Caller:** already got 202, which is correct because G003 was accepted. **Dashboard:** G003 `pending analysis`, G-S1 not flagged. **Recovery:** the reconciler re-sends G003 30–40 s after it was last sent; the worker analyzes it; G-S1 is flagged. A late original is ignored. | T10 (selected demonstration): **observed** |
| **X2. Worker crashes after saving, before acknowledging** | `processed_events` and the flag are saved; the message is still unacknowledged in RabbitMQ. | **Caller:** nothing; already got 202. **Dashboard:** G003 `analyzed`, one flag, already correct. **Recovery:** the broker redelivers when the worker reconnects; the repeat finds `processed_events` and writes nothing. | T5: **observed** on real RabbitMQ |
| **X3. Intake saves the event but the reply is lost** (crash or timeout before the 202 arrives) | `events` and `outbox` hold G003. | **Caller:** no reply, so the outcome is unknown. **Recovery:** the sender retries with the same `event_id` (up to 5 tries, waiting 1, 2, 4, 8 s) and gets **200 with the saved outcome**. The publisher sends G003 as normal. Exactly one G003 row. | T3: **observed** |
| **X4. Publisher crashes after publishing, before recording it** | `outbox.published_at` empty; the message may already be in the queue. | **Caller:** nothing. **Recovery:** on restart the publisher sends G003 again; if both copies arrive, the worker ignores the second. | T6: intake (with its publisher) was killed once; **observed** no loss and no duplicates, but the kill was not timed to land between publish and record |
| **X5. Worker stopped for several minutes** | All accepted events and their queue messages. | **Caller:** intake keeps answering 202 within the Q3 target. **Dashboard:** new events show `pending analysis`. **Recovery:** on restart the worker drains the queue; the reconciler also re-sends anything waiting over 30 s (duplicates ignored). All events `analyzed` within 60 s of restart. | T4, T6, T7: **observed** |
| **X6. PostgreSQL unavailable** | Nothing new can be saved; earlier data is safe on the `pgdata` volume. | **Caller:** 503, meaning not accepted; retries with the same `event_id`. **Worker and reconciler:** do not acknowledge or re-send; they wait. **Recovery:** when the database returns, retries succeed (202) and processing resumes. | T8: 503 **observed** with the database unreachable; recovery after the database returns is **implemented** (the worker reconnects) but not tested |
| **X7. An event whose analysis always fails** (added in Assignment 6; for example, a record the analyzer cannot handle) | The event and outbox rows; no `processed_events` row. | **Caller:** nothing; already got 202. **Recovery:** the worker rejects the message without requeue; the reconciler re-sends it at most 5 times, then marks it `stuck`, and the dashboard shows `stuck` for a person to investigate. Other events are not delayed. | T11: **observed** |

**Selected adverse case for the prototype:** **X1, queue message lost.** It is the project's main question: an accepted event silently disappears and a student who met the rule is never shown to the instructor. X1 is also the only failure that the queue's own redelivery cannot fix, since the message is gone and only the saved record can bring it back.

**How X1 was demonstrated (T10, details in Section 10):**

1. Intake, worker, and dashboard ran against **real RabbitMQ** and PostgreSQL, loaded with fixture F-J (100 events, 5 expected flags). Each flagged student's third request was sent after the first two were analyzed.
2. Messages were lost realistically: the test-only setting `DROP_IDS=G003,G008,...` made the worker acknowledge ten messages **without** processing them, so the broker deleted them, as if lost.
3. Right after the queue drained, the dashboard and database showed 90 `analyzed`, those 10 `pending analysis`, and 3 flags, with no error anywhere.
4. The sweep re-sent the 10, with a timestamped `RESENT` log line for each.
5. Final state: 100 `analyzed`, 0 pending, 5 flags (G-S1 to G-S5); each lost event was analyzed 33.8–37.0 s after it was first sent (target: at most 60 s). A late duplicate of G003 was then published and ignored.
6. The same run with the reconciler turned off (baseline) stayed at 10 `pending analysis` and 3 flags.

Evidence: JSON results, program logs, and dashboard screenshots linked in Section 10. The planned 5 delayed messages were replaced by one late duplicate, which tests the same rule with a simpler setup.

**Excluded conditions and consequences:**
- **Loss of the database volume or disk:** saved events would be lost and the reconciler could not retrieve them, because it depends on the saved record. Real use would need backups.
- **Network partitions between machines:** everything runs on one machine.
- **Deliberately wrong sender clocks within the 5-minute limit:** R1 results would be wrong for that student.
- **A broker that loses already-confirmed persistent messages:** this is covered anyway, because the reconciler re-sends from the database.

| Possible misuse and affected asset | Response | Remaining limitation and check |
|---|---|---|
| **M1. Forged or replayed events:** someone sends requests under another student's `student_id` to get them flagged, or replays an old `event_id` with new text to change the record. Asset: accuracy and fairness of instructor-facing flags. | Intake requires the sender token (401 without it). A replayed `event_id` with the same content changes nothing (200); with different content it is rejected (409) and the original is kept. Flags say "review suggested," never a finding. | **Observed:** wrong token → 401 and no rows (T8); changed replay → 409 (T3). **Remaining:** one shared test token cannot tell which sender is acting as which student. Per-student authentication is **deferred** to Semester II. |
| **M2. Flooding intake** with thousands of events or very large bodies, to slow the system or fill the database. Asset: availability for other students, and storage. | Bodies over 4 KB rejected (413); text over 2,000 characters rejected (400); every rejected request stores nothing. | **Observed:** 413 and 400 with 0 rows stored (T8). **Remaining:** per-token rate limiting (for example 10 events per second, then 429) is **deferred**, so a valid token can still send many small events. |

**Implementation status:** every scenario above has a recorded check except the exact timing of X4 and the recovery half of X6, which are listed as unresolved in Section 12. The dashboard and instructor access are covered by T9 (wrong or missing token → 401).

## 9 Implementation and feasibility

**Minimal path:** The smallest useful path is **one event, accepted once, analyzed once, and shown once**, and then **one lost event recovered**. Each step depends only on earlier steps, and must pass its check before the next begins.

| Step | What is built | Depends on | Done when | Requirement | Test |
|---|---|---|---|---|---|
| 1 | Docker Compose with PostgreSQL and RabbitMQ; Section 6 tables | — | Both containers healthy; tables and constraints load | — | — |
| 2 | Intake API (`ACCEPT_EVENT`) | 1 | G003 returns 202 with one `events` and one `outbox` row; resending returns 200 with no new rows | F1, F5, C2 | T1, T3, T8 |
| 3 | Outbox publisher (`PUBLISH_OUTBOX`) | 1, 2 | G003 appears on the queue and `published_at` is set | F2 | T1 |
| 4 | Worker (`PROCESS_MESSAGE`, from E1's `worker.py` with the two-sided R1 window) | 1, 3 | G003 has a `processed_events` row and the message is acknowledged | F2, F3 | T1, T2 |
| 5 | Dashboard (read only) | 1, 4 | G003 shows as `analyzed`, with G-S1's flag and reason | F4, C1 | T1, T9 |
| 6 | Reconciler (`RECONCILE`) and the test-only `DROP_IDS` setting | 3, 4 | A dropped G003 becomes `analyzed` within 60 s | F6, Q5 | T10 |
| 7 | Simulator with fixtures F-A to F-J, retry, and worker stop/start | 2–6 | Runs every fixture and writes a log and timing file | All | T4 to T7 |
| 8 | Single-application baseline A (same tables, rescan instead of queue) | 1, 2, 4 | Runs T1, T4, T7 | Q3 comparison | T4, T7 |

**Critical dependency:** step 6 needs steps 3 and 4 working with real RabbitMQ. That makes experiment E3, real RabbitMQ redelivery, the first thing to do in Assignment 5. If RabbitMQ cannot be made to work by the end of step 4, the fallback is the database-polled queue used by baseline A, keeping the same tables and reconciler. *(Outcome: steps 3 and 4 worked with real RabbitMQ, so no fallback was needed. E3 was carried out as tests T10 (Assignment 5) and T5 (Assignment 6).)*

**Feasibility experiment:** E1, crash after commit, before acknowledgement
 
**Question:** If the worker dies after saving its result but before acknowledging the message, and the message is delivered again, do counts and flags stay correct? Does the planned guarded worker do better than a worker that counts messages?
 
**Why it is high impact:** Decision 2 rests on accepting repeated delivery. If repeats corrupt R1 counts, the dashboard shows false or doubled flags, which is the exact harm in the Section 1 scenario.
 
**Procedure:**
 
1. **Real:** PostgreSQL 16.15 with the Appendix A tables, and a separate operating-system process for each delivery. The crash is a hard exit (`os._exit(137)`) placed right after the database commit and before the acknowledgement.
2. **Simulated:** the queue. The test harness plays RabbitMQ's role: if a worker process exits without printing `ACK <event_id>`, it delivers the same message again, up to 5 times.
3. **Two workers compared.** *Guarded* (Decision 2): records `event_id` in `processed_events` in the same transaction as the R1 result, and R1 counts stored events. *Naive:* adds 1 to a per-student counter per message and flags at 3 or more.
4. **Scenarios,** 20 trials each with the database reset every trial: control F-A with no crash; F-H with a crash after saving E17 (correct answer: 1 flag); F-I with a crash after saving E22 (correct answer: 0 flags); and, for the guarded worker, each F-A message given to two workers released at the same instant.
5. **Measured:** processed rows or counter value, flag rows, deliveries per run, and each delivery's exit code and output.
 
**Evidence:** Observed 2026-11-21 (Python 3.13.18, psycopg 3.3.9, PostgreSQL 16.15, Linux x86_64).
 
| Scenario | Worker | Correct answer | Observed in all 20 trials | Correct trials |
|---|---|---|---|---|
| F-A, no crash | Guarded | 3 processed, 1 flag | 3 processed, 1 flag | **20/20** |
| F-A, no crash | Naive | count 3, 1 flag | count 3, 1 flag | **20/20** |
| F-H, crash after saving E17 | Guarded | 3 processed, 1 flag | 3 processed, 1 flag | **20/20** |
| F-H, crash after saving E17 | Naive | count 3, 1 flag | **count 4, 2 flags** | **0/20** |
| F-I, crash after saving E22 | Guarded | 2 processed, 0 flags | 2 processed, 0 flags | **20/20** |
| F-I, crash after saving E22 | Naive | count 2, 0 flags | **count 3, 1 false flag** | **0/20** |
| F-A, two workers per message at once | Guarded | 3 processed, 1 flag | 3 processed, 1 flag | **20/20** |
 
Guarded worker, F-H, trial 1:
 
```text
E19 attempt 1: exit=0   out='ACK E19'
E20 attempt 1: exit=0   out='ACK E20'
E17 attempt 1: exit=137 out=''                          <- died after commit, no ACK
E17 attempt 2: exit=0   out='DUPLICATE E17\nACK E17'    <- repeat detected, nothing written
```
 
This log also shows the crash happened at the intended point. On redelivery the worker found E17 already in `processed_events`, which is only possible if the first attempt's commit completed. The full log and code are in [Appendix A](#appendix-a-experiments-e1-and-e2-code-and-evidence).
 
**Finding:**
 
1. The guarded worker was correct in all 60 crash and concurrent trials. The database's unique key, not timing, decided which delivery did the work.
2. **Negative result:** the message-counting worker was wrong in all 40 crash trials, and in F-I it flagged a student who made only two requests.
3. The naive worker passed all 20 normal trials, so **normal tests alone would not have revealed the fault.**
4. The protection came from a database transaction and unique key that the single-application baseline could also use. E1 shows design B's added risk is manageable. It does **not** show B is more reliable than A.
 
**Design consequence:** Keep the guarded worker and "count stored events, not messages" (Decision 2). Ban running counters in any consumer. Keep the crash test permanently (T5). Narrow the case for separate services to Q3 (Section 3). Start step 4 of the path from E1's worker code.
 
**Limits:** The queue was simulated, so E1 says nothing about how real RabbitMQ redelivers or behaves when it restarts. Only one crash point was tested. Intake and the publisher were not tested. Timings mostly reflect starting a new Python process per delivery, not worker speed. All data was fictional.
 
**Next experiment (E3), and what happened:** repeat F-H, F-I, and F-J with real RabbitMQ, stopping the worker and running the sweep on its 10 s timer, to measure real recovery time. This became test T10 (F-J, Assignment 5) and test T5 (F-H and F-I, Assignment 6); both passed on real RabbitMQ (Section 10).
 
**Feasibility experiment:** E2, lost messages and the reconciliation sweep
 
**Question:** If some queue messages are lost, does a queue-only design silently miss events? Does a reconciliation sweep that reads the saved records retrieve every lost event, without counting late duplicates twice?
 
**Why it is high impact:** Retrieving lost events is the project's main question. If the sweep cannot find lost events from the saved records, Decision 2 and requirements F6 and Q5 fail.
 
**Procedure:**
 
1. **Real:** PostgreSQL 16.15 with the Appendix A tables, and E1's guarded worker logic (`process_guarded`) for every delivery.
2. **Simulated:** the queue, as a list in the test harness, so chosen messages can be dropped or held back on purpose.
3. **Fixture F-J:** 100 accepted events from 20 students; 5 students should be flagged. **Ten messages are lost**, including the flag-triggering third requests of G-S1 (G003) and G-S2 (G008). **Five are delayed** until after the sweep, so each arrives twice.
4. **Two designs:** *queue only* delivers what the queue holds, then the delayed messages. *Sweep* does the same, but after the queue drains it runs `RECONCILE` (events with no `processed_events` row) and re-sends what it finds before the delayed originals arrive. In the experiment the sweep runs once with no 30 s wait, because time is not simulated.
5. **10 trials per design,** with the database reset each time and delivery order shuffled.
 
**Evidence:** Observed 2026-11-22, with the same software versions as E1.
 
| Measure | Correct system | Queue only | With sweep |
|---|---|---|---|
| Accepted events | 100 | 100 | 100 |
| Events analyzed | 100 | **90** | 100 |
| Events never analyzed | 0 | **10** | 0 |
| Flags | 5 (G-S1 to G-S5) | **3** (G-S1 and G-S2 missed) | 5 (G-S1 to G-S5) |
| Events re-sent by sweep | — | 0 | 15 (the 10 lost and 5 delayed) |
| Late duplicates ignored by worker | — | 0 | 5 |
| Correct trials | — | **0/10** | **10/10** |
 
Every trial gave the same counts regardless of delivery order. The full log and code are in [Appendix A](#appendix-a-experiments-e1-and-e2-code-and-evidence).
 
**Finding:**
 
1. **Negative result for the queue-only design:** every lost message meant an event that was accepted but never analyzed, and in 10 of 10 trials two students who met the rule were never flagged. No error was raised.
2. **The sweep retrieved every lost event** from the saved records in 10 of 10 trials, and both missed flags appeared.
3. The sweep also re-sent the 5 merely delayed events. When their originals arrived, the worker ignored them, so no event was counted twice. **Retrieval and duplicate safety must be designed together.**
4. As with E1, the protection comes from the database (the saved `events` table and the `processed_events` key), so the single-application baseline's rescan could do the same.
 
**Design consequence:** Add the reconciler to the architecture (Section 4) and make retrieval part of Decision 2. Keep `events` as the source of truth, so an event must be saved before its message is sent. Add F6, Q5, fixture F-J, and test T10.
 
**Limits:** The queue and the passage of time were simulated, so E2 does not measure how quickly a real sweep recovers (the 60 s target in Q5) or how real RabbitMQ loses messages. Only lost and delayed messages were tested; losing a saved record in the database is excluded. All data was fictional.
 
**Current implementation:** The minimal path works end to end with real PostgreSQL and real RabbitMQ: a fictional request is accepted by intake, saved, published, analyzed by the worker, shown on the dashboard, and, when its message is lost, re-sent by the reconciler. Code: [`prototype/`](prototype/). Implementation path status:

| Step (from the minimal path above) | Status at the end of Assignment 6 |
|---|---|
| 1 PostgreSQL and RabbitMQ with the Section 6 tables | **Implemented.** `schema.sql`; Compose file `compose.yaml` checked in CI; development machine uses PostgreSQL 16.15 and RabbitMQ 3.12.1 installed directly |
| 2 Intake API | **Implemented**; observed in T1, T3, T8 |
| 3 Outbox publisher | **Implemented** (thread in `intake.py`); observed in T1, T6 |
| 4 Worker with two-sided R1 | **Implemented** (`worker.py`); observed in T1, T2 (two workers), T5 |
| 5 Dashboard | **Implemented** (`dashboard.py`); observed in T1, T9, T11 |
| 6 Reconciler and `DROP_IDS` | **Implemented**; observed in T10, T11 |
| 7 Simulator | **Partly implemented:** fixtures, retries, and fault injection live in the test harness (`stack.py`, `fixtures.py`) and drive T1–T11; there is no stand-alone simulator program |
| 8 Single-application baseline A | **Implemented** (`baseline_a.py`); observed in T7 |

| Part | Category | Notes |
|---|---|---|
| Intake API, outbox publisher, reconciler, worker, dashboard, schema | **Implemented** | About 360 lines of Python plus SQL (`prototype/`) |
| Baseline A, tests T1–T11, benchmarks, Compose file and image | **Implemented** | For verification and comparison; not part of the system itself |
| PostgreSQL, RabbitMQ, FastAPI, uvicorn, psycopg 3, pika, pytest, Docker Compose | **Reused** | Versions pinned in `requirements.txt` and `compose.yaml` |
| Students and requests | **Simulated** | Fixtures F-A to F-J in `fixtures.py` |
| Lost messages, crashes, failing events, heavy analysis | **Simulated** | Worker settings `DROP_IDS`, `CRASH_AFTER_COMMIT`, `FAIL_IDS`; `ANALYSIS_CPU_MS` adds CPU work per event |
| Delayed original arriving after a re-send | **Simulated** | T10 publishes a second copy of G003 straight to the queue |
| Stand-alone simulator; X4 crash timed between publish and record; X6 recovery after the database returns; runs on more than one machine | **Incomplete** | Listed in Section 12 with reasons |
| Docker on my development machine | **Blocked** | The Docker daemon starts, but images cannot be downloaded there, so the Compose deployment runs only in CI |
| Rate limiting, per-student authentication, instructor interview (A1), LLM tutor and analyzer, code evaluation | **Deferred** | Semester II (Section 11) |

**Run instructions and CI:** Setup and run instructions are in [README.md](README.md): run everything with Docker Compose, or install and start the three programs directly; send G003 with `curl`; watch a lost message recover; run the tests; and run the two benchmarks. I checked the direct-run commands again on 12/14/2026: G003 returned `202`, the same request again returned `200`, and the dashboard showed G003 `analyzed`; `uvicorn baseline_a:app` gave the same results for baseline A. The Compose commands are checked only by CI.

The CI workflow [`lost-events-ci.yml`](../.github/workflows/lost-events-ci.yml) runs on every push that changes `Zhao_Jason/` and has two jobs. **tests** starts PostgreSQL 16 and RabbitMQ 3.13 as service containers, runs all 15 tests, and uploads the evidence as the artifact `ci-evidence`. **compose-smoke** builds the image, starts the five containers with Docker Compose, checks the normal path, a stopped worker, and that data survives `docker compose down` and `up` ([`compose_smoke.py`](prototype/compose_smoke.py)), and uploads `compose-evidence`.

**Recorded check:** On 12/14/2026 the full suite ran with the design settings (sweep every 10 s, threshold 30 s): **15 passed in 195.4 s** ([test_run_local.txt](evidence/test_run_local.txt)). The same 15 tests then **passed on GitHub Actions** ([run #9](https://github.com/ShiChengH05/CSc59866_Group5/actions/runs/49407597257), commit `1c5a141`, 187.39 s), and the Compose deployment passed its CI check; details are in [Section 10](#10-testing-and-verification) under **CI result**. An earlier version of the suite (7 tests) also passed on GitHub Actions ([run #1](https://github.com/ShiChengH05/CSc59866_Group5/actions/runs/47906984296)).

## 10 Testing and verification

The expected results for T1–T10 were written in Assignment 4, before any test ran; T11's expected result was written in Assignment 6 before it ran. The last column gives the latest **observed** result (12/14/2026 unless marked) and its raw evidence. Each test links to its requirements in Section 2 and its fixture.

| Test and requirement | Setup and procedure | Expected result | Observed result and evidence |
|---|---|---|---|
| **T1 normal operation** (F1, F2, F4) | Fresh database and queue, all programs up. Send fixture F-A: S1 sends E1 10:00:00, E2 10:04:00, E3 10:08:00, all full-solution requests. Wait 5 s; query tables and load the dashboard. | 3 responses of 202. `events` 3 rows, `outbox` 3 rows with `published_at` set, `processed_events` 3 rows, `flags` 1 row (S1, trigger E3). Dashboard: 3 `analyzed`, 1 flag with the review sentence. | **Passed.** As expected, except the flag's trigger was E1, not E3 (explained below). [T1_normal.json](evidence/T1_normal.json) |
| **T2 correctness rule R1** (F3, C1) | Send F-A to F-E in order, then repeat with each student's events sent in reverse order, and with two workers. | Flags for S1 and S4 only: 2 flags. F-B (660 s span) and F-E (601 s span) give no flag; F-C (5 questions) gives no flag; F-D (exactly 600 s) gives a flag. Same result in every order and with two workers. | **Passed.** Both orders with two workers: flags S1 and S4 only, 17 events analyzed once each; the workers shared the work 9/8 and 10/7. Unit tests of the boundaries also pass. [T2_two_workers.json](evidence/T2_two_workers.json) |
| **T3 retry after a lost reply** (C2, X3) | Send G003. Discard the 202 reply in the simulator, as if lost. Resend G003 with identical content 5 times. Then send G003 with different `text`. | First call 202; the 5 retries each return **200 with the saved outcome** (same `tutor_reply`); the changed one returns 409. Exactly 1 `events` row and 1 `outbox` row for G003. | **Passed** exactly as expected. [T3_retry_lost_reply.json](evidence/T3_retry_lost_reply.json) |
| T4 worker outage (Q2, X5) | Stop the worker. Send F-A. Check dashboard. Start the worker. | While stopped: 3 accepted (202), 3 `pending analysis`, 0 flags. Within 60 s of restart: 3 `analyzed`, 1 flag. | **Passed.** While stopped: 3 `pending analysis`, 3 messages waiting, 0 flags. All 3 analyzed and 1 flag within 1.5 s of restart (the harness's fixed startup wait). [T4_worker_outage.json](evidence/T4_worker_outage.json) |
| **T5 crash after saving, before acknowledging** (Q4, X2) | Send F-H with the worker's test hook set to exit after committing E17; restart the worker. Repeat with F-I (exit after E22). | F-H: 1 E17 row in `processed_events`, 1 flag for S6, queue empty. F-I: 2 rows, 0 flags. | **Passed** on real RabbitMQ. Details below. [T5_crash_FH.json](evidence/T5_crash_FH.json), [T5_crash_FI.json](evidence/T5_crash_FI.json) |
| T6 100-event reconciliation (Q1, X4) | Send F-G (100 IDs). Resend 10 IDs. Stop the worker 3 times and the publisher once at fixed points (seed 42). | 100 distinct events, 0 missing, 0 repeated, 5 flags. Outbox check: 0 events without an outbox row. | **Passed.** 100 × 202; the 10 resent IDs all returned 200; 100 analyzed, 0 missing, at most 1 row per event, 5 correct flags, 0 events without an outbox row. The publisher was stopped by killing the intake program, which contains it. Sweep shortened to every 2 s, threshold 5 s. [T6_reconciliation_100.json](evidence/T6_reconciliation_100.json) |
| **T7 timing and comparison** (Q3) | *As run:* F-G at a steady 20 events per second from 10 concurrent senders, 3 runs per cell, on design B and baseline A, under three conditions: normal, heavy analysis, and analysis crash. *Planned instead:* worker stopped for half the events; changed because A has no separate worker to stop. | Design B: 95th-percentile response ≤ 500 ms in every condition; acceptance-to-analyzed ≤ 5 s at the 95th percentile. Baseline A: reported for comparison. | **Measured.** B met both targets in every condition. A met the latency target but failed half the requests after an analysis crash. Tables below. [t7_summary.json](evidence/t7_summary.json) |
| T8 invalid input and access (F5, M1, M2, X6) | Send events missing `event_id`, with a bad `event_type`, with 2,001 characters of text, with `occurred_at` 10 minutes ahead, with a 5 KB body, with a wrong token, and one valid event while the database is unavailable. | 400, 400, 400, 400, 413, 401, 503. 0 new rows in every case. | **Passed**: exactly those codes, plus 400 `invalid_json` for a body that is not JSON; 0 rows stored. The database case used a second intake pointed at an address with no database, not a stopped server. [T8_invalid_input_and_access.json](evidence/T8_invalid_input_and_access.json) |
| T9 flag wording (C1) | After F-A, read every `flags.reason`; request the dashboard without the instructor token. | Every reason contains "Review suggested. This is not a finding of misconduct." Dashboard without token returns 401. | **Passed.** Reason sentence present; no token, wrong token, and the JSON summary without a token all returned 401; the correct token returned 200; no judgment labels in the program sources. [T9_flag_wording_and_access.json](evidence/T9_flag_wording_and_access.json) |
| **T10 lost messages recovered (F6, Q5, X1, selected demonstration)** | Real RabbitMQ. Send F-J (100 events) with `DROP_IDS` set to the 10 lost IDs (including G003 and G008) and the 5 delayed IDs held for 45 s. Record state after the queue drains and again after 60 s. Repeat with the reconciler off (baseline). | **With reconciler:** after draining 90 `analyzed`, 10 pending, 3 flags; within 60 s of each drop, all 100 `analyzed`, 5 flags (G-S1 to G-S5), 0 duplicate rows, and the 5 late originals ignored. **Without reconciler:** 10 stay `pending analysis`, 3 flags. | **Passed** (12/07/2026 and again 12/14/2026). Details below. [T10_lost_messages_with_reconciler.json](evidence/T10_lost_messages_with_reconciler.json), [T10_baseline_queue_only.json](evidence/T10_baseline_queue_only.json) |
| **T11 failing event is not retried forever** (X7, added in Assignment 6) | F-A with the worker's `FAIL_IDS=E2`, so analysis of E2 always fails. Sweep every 1 s, threshold 2 s. | E2 rejected 6 times (first delivery and 5 re-sends), then `stuck` on the dashboard with `resend_count` 5; E1 and E3 `analyzed`; no further attempts. | **Passed** exactly as expected; Figure 10. [T11_failing_event_stuck.json](evidence/T11_failing_event_stuck.json) |

**Baseline and comparison question:**
- **For recovery (T10):** does the reconciler find and recover every lost event that a **queue-only** design (same system, reconciler off) leaves unanalyzed, and how long does recovery take?
- **For availability (T7):** does design B keep accepting events quickly while analysis is slow or crashed, compared with the **single-application baseline A**?

Both baselines run the same fixtures on the same machine, so the only difference is the design choice being tested.

**Workload and environment (as run):**

| Item | Value |
|---|---|
| Fixtures | F-A to F-J from Section 2 (F-G and F-J: 100 events, 20 students) |
| Overlap | T2: 2 workers; T7 and the intake benchmark: 10 concurrent senders |
| Fault injection | `DROP_IDS` (T10), `CRASH_AFTER_COMMIT` (T5, T7), `FAIL_IDS` (T11), `ANALYSIS_CPU_MS` (T7), stopping or killing programs (T4, T6), a database address with nothing listening (T8) |
| Timing settings | Sweep every 10 s, threshold 30 s, re-send limit 5. Shortened only where stated (T6: 2 s and 5 s; T11: 1 s and 2 s) to keep runs short; the logic is unchanged |
| Machine and software | One Linux x86_64 machine with 2 CPUs; Python 3.13.18, PostgreSQL 16.15, RabbitMQ 3.12.1. CI: GitHub `ubuntu-latest`, Python 3.12, PostgreSQL 16 and RabbitMQ 3.13 containers |
| Reset | Tables recreated and queue emptied before every test (`stack.reset_state()`) |
| Repetitions | Each test once per suite run (once on my machine, once per CI run); benchmarks 3 runs per cell. The planned 10 repetitions of T10 and T6 were not done |

**Measurements:**

| Measure | Unit | How it is measured | Population |
|---|---|---|---|
| Events lost | count | Accepted IDs (202 or 200) minus IDs with a `processed_events` row at the end | All accepted events |
| Duplicate records | count | Rows per `event_id` in `events` and `processed_events` above 1 | All events |
| Flag accuracy | count, missed and extra | Flagged students compared with the fixture's expected list | All students in the fixture |
| Recovery time | seconds | From the event's first publish to its `processed_at` | Each dropped event (T10) |
| Accept response time | milliseconds, median and 95th percentile | Timed by the sender around each full HTTP request | Successful requests; unsuccessful ones are counted separately |
| Unsuccessful requests | count | Any response other than 202, including no response | All requests (T7) |
| Acceptance-to-analyzed delay | seconds, 95th percentile | `processed_at` minus `received_at` | Events analyzed while analysis runs |

**Actual results:** The suite ran on 12/14/2026 in a separate Linux environment (not my own computer) and **passed all 15 tests in 195.4 s** ([test_run_local.txt](evidence/test_run_local.txt)). The code was the Assignment 6 version before it was committed (evidence files say `bc35780+local-changes`); the CI run below records the committed revision. Database and queue were reset before every test.

**Normal test: T1, normal operation** (F1, F2, F4)

| Item | Record |
|---|---|
| Setup | Fresh database and queue; intake, worker, and dashboard running. Send F-A: S1 sends E1 10:00, E2 10:04, E3 10:08, all full-solution requests. |
| Expected (written in Assignment 4) | 3 × 202; 3 `events`, 3 `outbox`, 3 `processed_events`; 1 flag for S1; dashboard 3 `analyzed` with the review sentence |
| Observed | 3 × 202 with the fixed tutor reply; 3 `events`, 3 `outbox`, 3 `processed_events`; 1 flag for S1; dashboard 3 `analyzed` with the review sentence; all 3 analyzed 1.05 s after the first request |
| Difference from the plan | The Assignment 4 spec said the flag's trigger would be E3. The flag was triggered by **E1** (`ACK E1 processed, FLAGGED S1` in [normal_worker.log](evidence/logs/normal_worker.log)), because all three requests were already saved when E1 was analyzed and the two-sided R1 window saw them all. The flag itself is correct; only the "triggered by" label differs. Section 6 now says "the first analyzed event that finds the rule met." |
| Code revision | Assignment 6 code (`bc35780+local-changes` locally; the committed revision is in the CI run) |
| Raw evidence | [T1_normal.json](evidence/T1_normal.json), [normal_intake.log](evidence/logs/normal_intake.log), [normal_worker.log](evidence/logs/normal_worker.log) |

**Selected adverse test: T10, lost messages** (F6, Q5, scenario X1)

| Item | Record |
|---|---|
| Setup | Real RabbitMQ. Fixture F-J: 100 events from 20 students. The worker drops the first delivery of 10 messages (G003, G008, G012, G027, G033, G041, G056, G064, G079, G095). Reconciler on, sweep every 10 s, threshold 30 s. Each flagged student's third request is sent after their first two are analyzed. |
| Expected | After the queue drains: 90 `analyzed`, those 10 `pending analysis`, 3 flags (G-S1 and G-S2 missed). After recovery: 100 `analyzed`, 5 flags (G-S1 to G-S5), every lost event recovered within 60 s, no duplicate rows after a late copy of G003 arrives |
| Observed: saved state after the drop | 100 accepted (all 202, which is what the sender saw); 90 `analyzed`; exactly the 10 dropped IDs `pending analysis`; 3 flags (G-S3, G-S4, G-S5); no error reported anywhere. Assignment 5 screenshot: [dashboard before recovery](evidence/dashboard_before_recovery.png) |
| Observed: recovery | The reconciler re-sent all 10 (`RESENT G003 (resend_count=1)` in [t10_sweep_intake.log](evidence/logs/t10_sweep_intake.log)). Afterward: 100 `analyzed`, 0 pending, 5 flags G-S1 to G-S5, 38.6 s after the first request. Recovery time per lost event, from first publish to analyzed: **33.8 s** for G003 and G008, **37.0 s** for the other 8 (maximum 37.02 s, target 60 s). Assignment 5 screenshot: [dashboard after recovery](evidence/dashboard_after_recovery.png) |
| Observed: late duplicate | A second copy of G003 was published to the queue: `ACK G003 DUPLICATE ignored`; still 100 `processed_events`, at most 1 row per event |
| Baseline: reconciler off | Same setup, waited 60 s: still 90 `analyzed`, the same 10 pending, 3 flags, 0 re-sends. Without the reconciler the lost events never come back. |
| Comparison with Assignment 5 | Same counts; recovery times 33.9 and 37.0 s then, 33.8 and 37.0 s now |
| Code revision | Same as T1 |
| Raw evidence | [T10_lost_messages_with_reconciler.json](evidence/T10_lost_messages_with_reconciler.json), [T10_baseline_queue_only.json](evidence/T10_baseline_queue_only.json), [t10_sweep_intake.log](evidence/logs/t10_sweep_intake.log), [t10_sweep_worker.log](evidence/logs/t10_sweep_worker.log), [t10_baseline_intake.log](evidence/logs/t10_baseline_intake.log) |

**What T10 changed in the design (an honest finding from Assignment 5):** I also ran T10 with all 100 requests sent in one burst and the reconciler off ([T10_variant_burst.json](evidence/T10_variant_burst.json)). The 10 lost events still stayed `pending analysis`, but **all 5 students were flagged**. G-S1 was flagged by G001 (`ACK G001 processed, FLAGGED G-S1` in [t10_burst_variant_worker.log](evidence/logs/t10_burst_variant_worker.log)), because G003 was already saved when G001 was analyzed, and the two-sided R1 window counts saved events. So the Assignment 4 window change also reduces the harm of a lost message: a flag is missed only when a student's earlier requests are analyzed before the later ones arrive, which is the realistic timeline T10 uses. The reconciler is still needed in both cases, to finish every event and to catch flags in the realistic case.

**Resolved issue: T5, crash after saving, before acknowledging** (Q4, scenario X2, assumption A6)

| Item | F-H (crash on E17) | F-I (crash on E22) |
|---|---|---|
| Setup | Real RabbitMQ. E19 and E20 analyzed first, then E17; the worker's `CRASH_AFTER_COMMIT=E17` makes it exit right after committing E17, before acknowledging. Restart the worker with the same setting. | Same with E21, then E22, crash on E22 |
| Expected | 1 E17 row, 3 analyzed, 1 flag for S6, queue empty | 2 analyzed, 0 flags, queue empty |
| Observed at the crash | Worker exited; E17 committed (1 row); 1 flag; **1 message back in the queue** | Worker exited; E22 committed; 0 flags; **1 message back in the queue** |
| Observed after restart | `ACK E17 DUPLICATE ignored`; 3 analyzed, 1 flag (S6), queue empty, at most 1 row per event | `ACK E22 DUPLICATE ignored`; 2 analyzed, **0 flags**, queue empty |
| Code revision and evidence | As T1. [T5_crash_FH.json](evidence/T5_crash_FH.json), [t5_FH_worker.log](evidence/logs/t5_FH_worker.log) | [T5_crash_FI.json](evidence/T5_crash_FI.json), [t5_FI_worker.log](evidence/logs/t5_FI_worker.log) |

This answers the last open assumption about real RabbitMQ (A6). It also needed one fix: in Assignment 5 the crash hook would have crashed again on the redelivery, so it now crashes only on the first, real analysis of the event.

![Dashboard after T11. The review flags table shows one flag: student S1, triggered by E1, reason "Review suggested. This is not a finding of misconduct. Rule R1: 3 or more full-solution requests within 600 seconds." The events table lists E1 analyzed with 0 re-sends, E2 stuck with 5 re-sends, and E3 analyzed with 0 re-sends.](evidence/dashboard_stuck_event.png)

*Figure 10. Dashboard after T11 (12/14/2026). E2's analysis always fails, so after the first delivery and 5 re-sends it is shown as `stuck` instead of being retried forever. S1 is still flagged, because R1 counts saved events and E2 is saved.*

**Benchmark 1: intake response time with the worker running and stopped** (design B, Q3)

| Item | Record |
|---|---|
| Question | Does intake keep answering quickly when analysis is down (the reason for Decision 1)? |
| Workload | Fixture F-G, 100 events per run sent as fast as possible by 10 concurrent senders (a burst), 3 runs per condition (300 requests per condition), fresh database and queue each run |
| Baseline | **Worker running** (the normal system) compared with **worker stopped** (events wait in the queue; the worker starts after all 100 are accepted) |
| Method | Wall-clock timer around every full HTTP request, counting failures. Code: [`bench.py`](prototype/bench.py); raw data: [benchmark_requests.csv](evidence/benchmark_requests.csv); summary: [benchmark_summary.json](evidence/benchmark_summary.json) |
| Environment | Same machine as the tests; senders, programs, and stores all on one machine |

| Observed 12/14/2026 | Worker running (baseline) | Worker stopped |
|---|---|---|
| Requests / unsuccessful | 300 / **0** | 300 / **0** |
| Response time, median | **24.6 ms** | **28.4 ms** |
| Response time, 95th percentile | **44.6 ms** | **47.4 ms** |
| Response time, maximum | 54.7 ms | 54.5 ms |
| 95th percentile per run | 50.6, 34.8, 38.0 ms | 48.0, 41.7, 50.7 ms |
| Acceptance-to-analyzed delay | median 0.58 s, 95th percentile 1.2 s | Not measurable: all 100 analyzed within the 1.5 s the harness waits for the worker to start |
| Events analyzed per run | 100, 100, 100 | 100, 100, 100 |

In Assignment 5 the same benchmark gave 95th percentiles of 29.7 ms (running) and 35.9 ms (stopped). The runs vary by about 15 ms between days and runs on this shared machine, so I compare conditions only within one day.

**Benchmark 2 (T7): design B versus baseline A** (Q3, Decision 1)

| Item | Record |
|---|---|
| Question | When analysis is slow or crashes, does putting it in a separate process (B) keep intake fast and available, compared with running it inside the intake application (A)? |
| Designs | **B**: intake, RabbitMQ, separate worker. **A**: one application ([`baseline_a.py`](prototype/baseline_a.py)) with the same intake and analysis code, analysis in a background thread fed in memory, and a rescan every 10 s |
| Workload | Fixture F-G, 100 events per run at a steady 20 events per second from 10 concurrent senders, so requests keep arriving while analysis runs; each request sent once (no retry); 3 runs per cell |
| Conditions | **Normal.** **Heavy analysis:** each analyzed event also does 50 ms of CPU work (`ANALYSIS_CPU_MS=50`), a simulated stand-in for a heavier analyzer, not a real LLM. **Analysis crash:** the analysis step exits right after committing G050; in B that is the worker process, in A the whole application. Afterward the crashed part is restarted |
| Method and evidence | [`bench_t7.py`](prototype/bench_t7.py); raw data [t7_requests.csv](evidence/t7_requests.csv); summary [t7_summary.json](evidence/t7_summary.json); logs `evidence/logs/t7_*` |

| Observed 12/14/2026 (300 requests per cell) | B normal | A normal | B heavy analysis | A heavy analysis | B analysis crash | A analysis crash |
|---|---|---|---|---|---|---|
| Unsuccessful requests | 0 | 0 | 0 | 0 | **0** | **150** (50 per run, no response) |
| Response time of successful requests, median | 4.9 ms | 4.4 ms | 4.3 ms | **55.4 ms** | 4.9 ms | 4.4 ms |
| Response time, 95th percentile | 6.8 ms | 6.2 ms | **7.6 ms** | **96.8 ms** | 7.2 ms | 6.6 ms |
| 95th percentile per run | 7.4, 6.9, 6.0 | 6.6, 6.3, 6.1 | 8.7, 6.8, 7.5 | 96.6, 105.6, 89.4 | 6.9, 7.8, 5.8 | 6.5, 8.0, 6.0 |
| Acceptance-to-analyzed, 95th percentile | 0.98 s | under 0.01 s | 1.19 s | 0.26 s | 2.41 s | under 0.01 s |
| Accepted / left unanalyzed at the end | 100 / 0 per run | 100 / 0 | 100 / 0 | 100 / 0 | 100 / 0 | **50** / 0 |
| Most rows for one event | 1 | 1 | 1 | 1 | 1 | 1 |
| Time from restart until all accepted events analyzed | — | — | — | — | 1.5 s (the harness's startup wait) | 0.3–0.6 s |

**What the benchmarks show and do not show:**

| Target (Section 2) | Observed | Met? |
|---|---|---|
| Q3: intake keeps accepting while analysis is stopped | B: 300 of 300 with the worker stopped; 300 of 300 with the worker crashed. A: 150 of 300 after an analysis crash | B **yes**; A **no** |
| Q3: 95th-percentile response ≤ 500 ms | B at most 47.4 ms (burst) and 7.6 ms (steady); A at most 96.8 ms | Both **yes** at this load |
| Q3: acceptance-to-analyzed ≤ 5 s at the 95th percentile | B at most 1.2 s (2.41 s in the crash cell, which includes the restart); A at most 0.26 s | Both **yes** |
| Q2: everything kept and analyzed after analysis restarts | B: all 100 analyzed after restart, 0 duplicates. A: all 50 it had accepted analyzed, 0 duplicates; the other 50 were never accepted | B **yes**; A only for what it accepted |

- **Heavy analysis.** In A, the analysis thread competes with request handling inside one Python process, so intake's median rose from 4.4 ms to 55.4 ms. In B, the worker is a separate process, and intake stayed near 4 ms even though both share the machine's 2 CPUs.
- **Crash.** A crash in A's analysis stopped the whole application, so every later request in that run got no answer. A sender with retries would still fail until someone restarted the application. B's worker crash did not affect intake at all.
- **Normal load.** A was as fast as B and analyzed sooner, because it has no queue hop and no 1 s publisher polling. So the case for B is availability under analysis failure, not speed.
- **Limits.** These are observations on one 2-CPU machine at 20 events per second with simulated heavy analysis. They do not show behavior with several machines, real network delay, much larger loads, or a real LLM's delays. A could be changed to run analysis in a separate process. That would remove A's weakness, and A would then become a two-process design much like B without the queue.

**Requirement-to-evidence traceability:** each requirement, the operation and decision that serve it, and its evidence. "Supported" means observed in a recorded test; "partly" means observed only under the stated limits.

| Requirement | Operation (Section 7) | Decision | Test and evidence | Status | Work still needed |
|---|---|---|---|---|---|
| F1 store once, reply 202 | `ACCEPT_EVENT` | Decision 1 (outbox) | T1, T3 | **Supported** | — |
| F2 every accepted event analyzed | `PUBLISH_OUTBOX`, `PROCESS_MESSAGE` | Decision 1 | T1, T6 | **Supported** | — |
| F3 rule R1 exactly | `PROCESS_MESSAGE` (two-sided window) | Decision 2 (count saved events) | T2 with two workers, unit tests | **Supported** | — |
| F4 dashboard shows status and flags | Dashboard read | — | T1, T9, T11 (Figure 10) | **Supported** | — |
| F5 invalid input rejected, nothing stored | `ACCEPT_EVENT` checks | — | T8 | **Supported** | — |
| F6 lost event retrieved by the sweep | `RECONCILE` | Decision 2 | T10 and its queue-only baseline | **Supported** | — |
| C1 flags are review suggestions only | `PROCESS_MESSAGE` reason text | — | T9 | **Supported** | Re-check if R1 changes after S2-1 |
| C2 no duplicate record, analysis, or flag | Unique keys in all operations | Decision 2 | T2, T3, T5, T6, T10 | **Supported** | — |
| Q1 100 events, 0 missing, 0 repeated | All four | Decision 2 | T6 | **Partly:** one run of 100 events on one machine | T6 repeated 10 times; 1,000 events on two machines (S2-3, S2-4) |
| Q2 kept while analysis is stopped | Queue plus `RECONCILE` | Decision 1 | T4, T7 crash cell | **Supported** | — |
| Q3 intake available and fast while analysis is down | `ACCEPT_EVENT` in its own process | Decision 1 | Benchmark 1, T7 against baseline A | **Partly:** one 2-CPU machine, up to 20 events per second, simulated heavy analysis | Load test on two machines (S2-3) |
| Q4 crash after commit changes nothing | `PROCESS_MESSAGE` | Decision 2 | T5 on real RabbitMQ, E1 | **Supported** | — |
| Q5 lost messages recovered within 60 s | `RECONCILE` | Decision 2 | T10 (33.8–37.0 s) | **Partly:** one sweep setting, light load | Threshold re-checked under load (S2-3) |

Needs that are **not yet supported** by any requirement and test: per-student authentication (misuse M1) and rate limiting (M2), both milestone S2-5; the instructor need behind the whole design (assumption A1), milestone S2-1; and recovery after the database returns (X6) and the exact publisher crash point (X4), milestone S2-4.

**Recovery time as a measurement (Q5):** T10 gave 10 measured recovery times between 33.8 s and 37.0 s, under the 60 s target, in both Assignment 5 and Assignment 6. They match the design estimate of a 30 s threshold plus up to 10 s until the next sweep. Each run used one setting on one machine.

**CI result:** **Passed** on GitHub Actions, 12/14/2026: [Lost-event pipeline CI, run #9](https://github.com/ShiChengH05/CSc59866_Group5/actions/runs/49407597257), commit `1c5a141`, triggered by the push to `main` (total 3 min 53 s). Job **tests**: all **15 tests passed in 187.39 s** on `ubuntu-latest` with Python 3.12.16 and PostgreSQL 16 and RabbitMQ 3.13 service containers; the evidence files and logs are kept as the run's `ci-evidence` artifact. Job **compose-smoke** (1 min 42 s): built the image, started all five containers with Docker Compose, and passed all three checks: the normal path (3 `analyzed`, 1 flag for S1), the worker container stopped and restarted (G003 `pending analysis`, then `analyzed`), and saved data kept across `docker compose down` and `up`; its output and container logs are kept as `compose-evidence`. This is the first observed run of the Compose deployment. The only annotations were GitHub warnings that the checkout, setup-python, and upload-artifact actions target the deprecated Node.js 20; they do not affect the results. The code being tested is the same as in the upload commit `d21dd7e`, whose run (#8) also passed. An earlier version of the suite passed in [run #1](https://github.com/ShiChengH05/CSc59866_Group5/actions/runs/47906984296) (commit `65c237f`, 7 of 7).

**Limits and next test:** each test ran once per suite run, not the planned 10 times for T6 and T10; scenario X4 was not timed exactly between publish and record; recovery after the database comes back (X6) and runs on more than one machine were not tested. The next test is a load test on two machines, with the reconciler threshold checked against measured delays under that load (Section 11, milestone S2-3).

## 11 Operation maintenance and future work

This section describes how to run, check, and repair the **local demonstration** that exists today. It is not a production campus service: data is fictional, the tokens are fixed test values, there is no TLS, and everything runs on one machine.

**Startup:** use either the Compose deployment (**implemented**, checked in CI) or the three programs started directly (**implemented**, used on my development machine). Full steps are in [README.md](README.md).

```bash
# Option A: five containers (from Zhao_Jason/)
docker compose up -d --build --wait        # first start also creates the tables

# Option B: programs started directly (from Zhao_Jason/prototype/), with PostgreSQL and RabbitMQ running
python -c "import stack; stack.reset_state()"   # only for a fresh start: recreates tables, empties the queue
uvicorn intake:app --port 8000                   # intake API, publisher, reconciler
python worker.py                                 # analysis worker
uvicorn dashboard:app --port 8080                # dashboard
```

**Diagnosis:** the system is healthy when `GET http://127.0.0.1:8000/health` returns `{"status":"ok","reconciler":true}` and the dashboard opens at `http://127.0.0.1:8080/dashboard?token=instructor-token` with no event `pending analysis` for more than about 40 s. Each program writes one line per action to its log (`docker compose logs intake worker`, or the terminal), so a problem can be traced by event ID:

| Sign | Likely cause | What to check |
|---|---|---|
| Intake log shows `PUBLISHER ERROR` or `RECONCILER ERROR` | RabbitMQ unreachable | `RABBITMQ_URL`; is RabbitMQ running? |
| `POST /events` returns 503 after about 5 s | PostgreSQL unreachable | `DATABASE_URL`; is PostgreSQL running? |
| Events stay `pending analysis` beyond 60 s | Worker stopped, or reconciler off | Worker log shows `STARTED`; `/health` shows `"reconciler": true`; intake log shows `RESENT` lines |
| Intake log shows `RESENT` for many events | Worker down or messages being lost | Worker log for `REJECTED` lines; the queue length (`rabbitmqctl list_queues`) |
| Worker log shows `REJECTED <id>` | Analysis of that event raised an error | The error text on the same line |
| Dashboard shows `stuck` | Event rejected 6 times (first delivery and 5 re-sends) | Worker log for `REJECTED <id>` |

**Recovery:**

| Failure | Action | Preserved state | How to verify recovery | Status |
|---|---|---|---|---|
| Worker stopped or crashed | `docker compose start worker`, or start `python worker.py` again | All saved events; unacknowledged messages stay in RabbitMQ | Dashboard shows no `pending analysis` within 60 s; worker log shows `ACK` lines (or `DUPLICATE ignored` for the message it was handling) | **Observed** (T4, T5) |
| Messages lost | None needed: the reconciler re-sends within about 30–40 s | `events` and `outbox` rows | Intake log shows `RESENT <id>`; worker log shows `ACK <id> processed` | **Observed** (T10: 34–37 s) |
| Intake stopped or killed | Start it again | All saved events; unsent outbox rows are sent on restart | `/health` returns ok; senders' retries with the same `event_id` return 200 | **Observed** (T6) |
| RabbitMQ restarted | Restart it; intake reconnects on its next pass; the worker exits and must be started again (Compose restarts it automatically) | Persistent messages; outbox rows not yet sent | Intake log stops showing `PUBLISHER ERROR` | Implemented, not tested |
| PostgreSQL stopped | Restart it | Everything committed before it stopped | `POST /events` returns 202 again | 503 observed (T8); recovery implemented, not tested |
| An event marked `stuck` | Fix the cause found in the worker log, then reset it in SQL: `UPDATE outbox SET stuck=false, resend_count=0 WHERE event_id='...'` | The event row | The event becomes `analyzed` after the next sweep | `stuck` observed (T11); reset procedure not tested |

To return to a clean state for a test (this deletes all data), run `python -c "import stack; stack.reset_state()"` or `docker compose down -v`.

**Update and rollback:** today the Compose file builds one image from the local [`Dockerfile`](prototype/Dockerfile). To update, pull the new code and run `docker compose up -d --build`. To roll back, check out the previous commit and run the same command; the data volumes are kept. Before either, stop sending events and wait until the dashboard shows nothing `pending analysis`. **Proposed for Semester II:** versioned image tags, and numbered database migrations that only add tables or columns, so an older image still works after a rollback.

**One likely future change: an LLM-based analyzer as a second consumer of the same events.** It is likely because the NSF project is about AI agents, and Decision 1 was chosen partly to make room for a slow, unreliable analyzer. Its effects:

| Area | Effect of the change |
|---|---|
| Components | A new `llm_worker` program and container. The R1 worker is unchanged. The reconciler must check each consumer separately, because an event can be finished by one analyzer and not the other. |
| Interfaces | `POST /events` and the event contract do not change, so senders are unaffected. The publisher sends to a fanout exchange instead of one queue, and each consumer gets its own queue (`events.to_analyze`, `events.to_llm`). The reconciler re-sends to the specific queue that is missing a result. A new outgoing interface calls the LLM API, which can time out, refuse with 429, or cost money per call. |
| Data | New table `llm_results(event_id primary key and foreign key, model, prompt_version, result, created_at)`. Its row is the LLM consumer's "processed" record, like `processed_events` for R1. `flags.rule_id` gains a new value (for example `LLM1`), and its reason must still contain the C1 sentence. Sending student text to an outside service makes the data more sensitive (see responsible design below). |
| Algorithms | The LLM call cannot be inside the database transaction, so a redelivery after a crash could repeat the call. The consumer checks `llm_results` before calling and writes the result with `ON CONFLICT DO NOTHING`. A repeat can cost one extra call but can never create a second result or flag. This is Decision 2's revisit condition. |
| Tests | Repeat T5, T10, and T11 for the LLM consumer. A new T12 checks that an LLM timeout or 429 rejects the message, the sweep re-sends it within the limit, and a permanent failure becomes `stuck`. Extend T9 to LLM flag reasons. Run T7 with real LLM delays, and record cost per event. |
| Behavior people see | Intake speed should not change (T7 showed analysis load does not reach B's intake). The dashboard may show an event `analyzed` by R1 while its LLM result is still pending, so the status column needs one value per analyzer. |

**Semester II milestones:**

| ID | Milestone | Depends on | Completion criteria | Priority |
|---|---|---|---|---|
| S2-1 | Confirm the instructor need (A1) and the R1 threshold with one instructor or TA | Working dashboard (done) | Written notes from the conversation; R1 kept or changed, with T2 and T9 re-run if changed | Essential |
| S2-2 | Stand-alone simulator that replays fixtures at a set rate and writes a timing log | Test harness (done) | Drives F-G and a new 1,000-event fixture from the command line; output matches the harness's | Essential |
| S2-3 | Two-machine deployment and load test | S2-2; Compose file (done) | Intake and worker on different machines; 1,000 events at 50 or more per second; Q1 holds (0 missing, 0 repeated); 95th-percentile delay recorded; 30 s threshold re-checked (A7) | Essential |
| S2-4 | Close the test gaps: T6 and T10 repeated 10 times; X4 crash timed between publish and record; X6 database stop and restart | Current harness | 10 of 10 passes each; X4 shows at most one analysis per event; X6 shows 503 while down and 202 after restart with nothing lost | Essential |
| S2-5 | Per-student authentication and rate limiting (M1, M2) | S2-1 (who sends what) | A forged `student_id` is rejected; a token over 10 events per second gets 429 with nothing stored; T8 extended and passing | Essential |
| S2-6 | Privacy and data review before any real student data | S2-1 | Written policy on consent, minimum data, retention, deletion, and access, approved by the instructor; until then only fictional data | Essential before real data |
| S2-7 | LLM analyzer as a second consumer (the future change above) | S2-3, S2-5, S2-6 | Every test listed in the future-change table passes; LLM delay and cost per event recorded; intake 95th percentile unchanged within run-to-run variation | Optional |

**Risks:**

| Risk | Early sign | Response or fallback |
|---|---|---|
| Instructors do not want this review task (A1) | S2-1 interview answer | Change rule R1 and the dashboard; re-run T2 and T9. The delivery guarantees do not depend on the rule |
| Timings on several machines differ from one machine (A7) | S2-3 shows normal delays near 30 s or many needless re-sends | Set the threshold from the measured 95th-percentile delay plus a margin; re-run T10 |
| Forged events through the shared test token (M1) | Not detectable in the prototype | Documented limitation; S2-5. Never run with real data before S2-5 and S2-6 |
| The LLM consumer repeats paid calls or creates duplicate results | Cost per event above one call; duplicate `llm_results` attempts in logs | Check-before-call and unique key (future-change table); measure in T12 |
| Timing-based tests become flaky on slower CI machines | Intermittent CI failures in T4, T6, or T10 | Most waits poll the saved state with generous limits (20–90 s) instead of fixed sleeps; rerun and record any flaky case |
| Semester II scope grows | Optional S2-7 started before S2-3 to S2-6 pass | Follow the dependency column; optional work last |

**Responsible design:**
- **People and fairness:** a flag says "Review suggested. This is not a finding of misconduct." and shows the rule behind it (checked in T9). The system takes no action on its own; a person reads the history. The rule's threshold is a testable placeholder, not an educational finding, until S2-1.
- **Honest status:** the dashboard shows `pending analysis` and `stuck` instead of hiding incomplete data, so an instructor can tell "nothing happened" from "not analyzed yet." This is the project's main purpose.
- **Privacy:** only fictional data is used, and it is deleted before each test. Real student records would need consent, the minimum data needed (no names in events), a retention and deletion policy (Section 6 lists what a deletion must remove), and compliance with student-record rules such as FERPA in the United States (S2-6). Sending text to an outside LLM needs its own review.
- **Access and security:** sender and instructor tokens separate submitting from viewing, but they are fixed test values, and there is no TLS. This must not be deployed as a real service as is.
- **Accessibility:** the dashboard is plain HTML with headings and table headers and does not use color to carry meaning. It has not been tested with a screen reader.
- **Resources:** no paid services or LLM calls; one machine; the sweep is one small query every 10 s; each CI run uses two short jobs on GitHub-hosted runners.
- **Reuse and attribution:** standard open-source tools (PostgreSQL, RabbitMQ, FastAPI, pika) instead of custom infrastructure; AI assistance is disclosed in Section 12.

## 12 Revision history and references
 
### Feedback received and incorporated

| Feedback source and date | Feedback or issue | Response and revised section | Status and remaining action |
|---|---|---|---|
| Instructor, Assignment 1 written and presentation feedback (received by 11/21/2026) | Studies did not show why reliability matters to a stakeholder; connect it to an instructor task | Added the instructor review task and a table showing how a lost event hides a flag and a duplicate creates a false flag ([Section 1](#1-problem-research-and-scope)). E1 and E2 then demonstrated both harms ([Section 9](#9-implementation-and-feasibility)). | Addressed. **Deferred part:** the instructor need is still assumption A1; interview planned as milestone S2-1. |
| Instructor, Assignment 1 written and presentation feedback (received by 11/21/2026) | Scope combined too many success criteria; choose one path and one property | One path (intake → queue → worker → dashboard) and one property: no accepted event lost or counted twice. LLM tutoring, code evaluation, and learning claims deferred ([Section 1](#1-problem-research-and-scope), [Section 2](#2-requirements-and-system-specification), [Section 4](#4-architectural-design)). | Addressed |
| Instructor, Assignment 1 written and presentation feedback (received by 11/21/2026) | Test a worker crash and retry with fake data (for example event E17), and measure lost and duplicate events | Fixture F-H with E17 and experiment E1 ([Section 9](#9-implementation-and-feasibility)); tests T5, T6, and T10 specified with exact expected counts, units, and a queue-only baseline ([Section 8](#8-failures-and-security), [Section 10](#10-testing-and-verification)). | **Addressed** (Assignment 6). T5 with E17 passed on real RabbitMQ: one E17 record and one flag after the crash and redelivery; F-I gave no false flag. T10 measured 10 of 10 lost events recovered with 0 duplicates ([Section 10](#10-testing-and-verification)). |
| Instructor, Assignments 1 and 2 presentation feedback (received by 11/21/2026) | Lead with one event reaching the dashboard; separate "recorded correctly" from "analysis is accurate" | The main question is stated first and educational accuracy is out of scope ([Section 1](#1-problem-research-and-scope)); one event, G003, is traced through every view ([Section 4](#4-architectural-design), [Section 7](#7-algorithm-design-and-execution)). | Addressed; applied in the November 23 presentation. |
| Instructor, Assignment 2 written and presentation feedback (received by 11/21/2026) | Explain why the workflow needs separate services | Separation is now justified only by keeping intake fast and available while analysis is down (Q3), because E1 showed duplicate safety does not depend on it ([Section 1](#1-problem-research-and-scope), [Section 3](#3-alternatives-and-selected-solution)). | **Addressed** (Assignment 6). Baseline A built and compared in T7: with heavy analysis A's intake 95th percentile was 96.8 ms against B's 7.6 ms, and an analysis crash made A fail 50 of 100 requests while B failed none. Under normal load A was as fast. Decision 1 now rests on availability, as revised in [Section 3](#3-alternatives-and-selected-solution). |
| Instructor, Assignment 2 written and presentation feedback (received by 11/21/2026) | Define an event contract and an exact rule for "repeated" so two implementers produce the same flag | Six-field event contract, definition of "accepted", and rule R1 with threshold, window, and inclusive boundary ([Section 2](#2-requirements-and-system-specification), [Section 5](#5-component-design-and-interfaces)). In Assignment 4, R1 became a two-sided window so the flag does not depend on processing order ([Section 7](#7-algorithm-design-and-execution)). | Addressed |
| Instructor, Assignment 2 written and presentation feedback (received by 11/21/2026) | Replace qualitative goals with numerical targets and concrete fixtures, including recovery conditions | Q1–Q5 have numeric targets and fixtures F-A to F-J give exact counts ([Section 2](#2-requirements-and-system-specification)); every failure states what stays saved, what the caller sees, and how it recovers ([Section 7](#7-algorithm-design-and-execution), [Section 8](#8-failures-and-security)). | Addressed |
| Instructor, Assignment 2 written and presentation feedback (received by 11/21/2026) | Comparison table was a placeholder; compare both approaches on the same requirements | Baseline and candidate compared on the same requirements, with choice, reasons, and two decision records ([Section 3](#3-alternatives-and-selected-solution)). | Addressed |
| Instructor, Assignment 2 written and presentation feedback (received by 11/21/2026) | Stale metadata, unfinished references and revision record, overlong progress note | Header matches the current template; 100–150 word progress note; this record; references completed ([Section 12](#12-revision-history-and-references)). | Addressed |
| Own open items from Assignment 3 (11/22/2026) | Interface details left open: meaning of identical content, retry limit, future timestamps, request size, stuck events | Resolved with `content_hash`, a 5-try retry with backoff, a 300 s future limit, a 4 KB limit, and a `stuck` marker after 5 re-sends ([Section 5](#5-component-design-and-interfaces), [Section 6](#6-data-structure-design), [Section 7](#7-algorithm-design-and-execution)). | Addressed and implemented (`intake.py`, `schema.sql`). `stuck` observed in T11. Normal delay at most 1.2 s (95th percentile), so the 30 s threshold is kept. **Partial:** not checked under heavy load (milestone S2-3). |
| Instructor, Assignment 3 feedback | No new written feedback received as of 11/29/2026 | — | Will be added to this record and the affected sections when received. |
| Instructor, Assignment 4 feedback | No feedback received for Assignment 4 as of 12/07/2026 | — | Will be added to this record and the affected sections when received. |
| Instructor, Assignment 5 feedback | No feedback received for Assignment 5 as of 12/14/2026 | — | Will be added to this record and the affected sections when received. |
| Own findings from Assignment 5 testing (12/07/2026) | The flag can be triggered by an earlier request, and the two-sided R1 window already prevents most missed flags; the design still described E3 and five containers | Sections 4–8 now carry implementation-status notes; Section 7 redefines `trigger_event_id`; Section 10 reports the burst variant; T10 uses a realistic two-phase timeline ([Section 10](#10-testing-and-verification)). | Addressed |
| Own findings from Assignment 6 testing (12/14/2026) | A failing event was requeued forever; the crash hook would also crash on the redelivery; a request could wait 30 s for an unreachable database | Failed messages are rejected and left to the sweep, which stops after 5 re-sends and marks `stuck` (T11, Figure 10); the crash hook fires only on the first analysis; a 5 s database wait before 503 ([Section 7](#7-algorithm-design-and-execution), [Section 5](#5-component-design-and-interfaces)) | Addressed |
| Own plan from Assignment 4: a dead-letter queue after 5 failed deliveries | Needed a bound on retries for a bad event | **Declined.** The saved record already keeps every failed event; a second queue would duplicate it and would need a quorum queue type. The bounded re-send and `stuck` status do the same job and are visible on the dashboard ([Section 4](#4-architectural-design), [Section 7](#7-algorithm-design-and-execution)). | Declined, with reason |
| Own review of the document for Assignment 6 | Scenario IDs A1–A6 had the same names as assumptions A1–A7; leftover template comments, "planned" statuses, and stale "will be measured" sentences; figure sources not kept | Scenarios renamed X1–X7 ([Section 8](#8-failures-and-security)); template comments removed; every section labeled proposed, implemented, observed, blocked, or deferred; Mermaid sources added under `assets/src/` | Addressed |
| Own design gap carried from Assignment 4 (Section 4, Figure 4) | Docker Compose deployment drawn but never written; Docker blocked on my machine | [`compose.yaml`](compose.yaml) and an image written; checked by the CI job `compose-smoke` | **Partial:** runs in CI only; still blocked on my development machine |

**Unresolved items and why**

- **Instructor need (A1): deferred.** I have not interviewed an instructor or TA this semester. The rule and dashboard may change after S2-1, but the delivery guarantees tested here do not depend on the rule.
- **X4 exact crash point and X6 recovery: incomplete.** T6 killed the publisher once at a fixed point but not between publish and record, and the database was made unreachable but not stopped and restarted. Both are in milestone S2-4.
- **Heavy load and more than one machine: incomplete.** Every measurement is from one 2-CPU machine at up to 20 events per second (or a burst of 100), so the 30 s threshold and the A-versus-B result are not shown for larger systems (S2-3).
- **Planned repetitions: partial.** T6 and T10 ran once per suite run (twice in total for T10), not 10 times each (S2-4).
- **Docker on my development machine: blocked.** Images cannot be downloaded there; the Compose deployment is checked only in CI.
- **Per-student authentication and rate limiting: deferred** to Semester II (S2-5). Until then the prototype must use fictional data only.

### Revision history
 
| Revision date | Change to my design | Reason and evidence |
|---|---|---|
| 11/6/2026 | First draft of problem, scope, and initial requirements (Assignment 1) | Initial submission |
| 11/21/2026 | Narrowed to one path and one reliability property; removed LLM analysis, code evaluation, and learning-outcome claims from the prototype | Assignment 1 and 2 feedback (items 2, 9 above) |
| 11/21/2026 | Linked delivery failures to the instructor task; added assumption A1 | Feedback item 1 |
| 11/21/2026 | Defined event contract, rule R1, numeric targets, and fixtures | Feedback items 5, 6 |
| 11/21/2026 | Removed the Katona and Gyonyoru review from the evidence | I could not find a verifiable link for that citation |
| 11/22/2026 | Narrowed the project to one distributed-systems question: retrieving lost events. Rewrote Sections 1 and 2 (instructor task, concrete scenario, labeled evidence, event contract, rule R1, numeric targets, fixtures F-A to F-J, planned tests T1 to T10). Completed Section 3 (baseline and alternative compared, choice and reason, Decisions 1 and 2), Section 4 (context and deployment diagrams, main-parts table, responsibilities, communication, saved state, build/reuse/simulate), Section 5 (component table, `POST /events` and reconciliation sweep contracts), and Section 9 (minimal path, experiments E1 and E2). Reorganized to the official template and left Sections 6 to 8, 10, and 11 for later; removed the unverified Katona and Gyonyoru citation. | Assignment 1 and 2 feedback (response table above) and the course handbook. E1: guarded worker 60/60 correct, naive worker 0/40. E2: queue only 0/10 correct (10 events never analyzed, 2 flags missed); with the sweep, 10/10 correct. |
| 11/29/2026 | Completed Section 6 (records, sample values, relationships, ownership, uniqueness rules), Section 7 (pseudocode for four operations, normal, lost-message, crash, and lost-reply sequences, overlap table, resource estimate), Section 8 (six adverse scenarios, two misuse cases, demonstration plan for the lost message), Section 10 (ten tests with expected results, baselines, workload, measurements), and Section 11 (operation, risks, milestones). Refined the Section 9 path with dependencies. Resolved Section 5's open details and changed R1 to a two-sided window. | Assignment 4 requirements; feedback record in Section 12; overlap analysis in Section 7 |
| 12/07/2026 | Built the prototype (`prototype/`: intake with outbox publisher and reconciler, worker, dashboard, schema, 7 tests), README.md, and the CI workflow. Updated Section 9 with implementation status and run instructions; reported T1, T10, its queue-only baseline, a burst variant, and an intake benchmark in Section 10; added implementation-status notes to Sections 4–8; drafted startup, diagnosis, and recovery in Section 11. | Assignment 5 requirements. Local run 7 of 7 passed; T10: 10 of 10 lost events recovered in 33.9–37.0 s versus 10 pending and 2 missed flags without the reconciler; intake 95th percentile 35.9 ms with the worker stopped ([evidence/](evidence/)). |
| 12/14/2026 | Completed and reconciled all twelve sections. Fixed the worker's unbounded retry of failing events (reject, re-send at most 5 times, then `stuck`). Added tests T2 (two workers), T4, T5, T6, T8 and T9 over HTTP, and T11; built baseline A and the A-versus-B benchmark T7; wrote the Docker image and Compose file with a CI check; renamed failure scenarios X1–X7; completed Section 11 (future change, Semester II milestones, risks, responsible design); added figure sources. Assignment 5 benchmark figures (95th percentile 29.7 ms running, 35.9 ms stopped) were replaced by the 12/14 rerun. | Assignment 6 requirements. 15 of 15 tests passed ([test_run_local.txt](evidence/test_run_local.txt)); T5 passed on real RabbitMQ; T7: A failed 150 of 300 requests after analysis crashes, B none ([t7_summary.json](evidence/t7_summary.json)). |
 
### Open questions
 
| Open question | Why it matters | Next action |
|---|---|---|
| Is the 30 s sweep threshold still right on several machines and under heavy load? | Too short re-sends slow events; too long delays recovery | S2-3 load test; set from the measured 95th-percentile delay plus a margin |
| Do instructors want R1 flags and this dashboard (A1)? | The instructor-task argument rests on it | S2-1 interview |
| Is 3 requests in 600 s a useful threshold? | It is a placeholder that makes the rule testable, not an educational finding | Ask in the same interview; rerun T2 if changed |
| How should the dashboard show results from two analyzers (R1 and an LLM)? | One `analyzed` status cannot say which analysis finished | Decide during S2-7, using the future-change table in Section 11 |

**Assistance and reuse:** I used Claude (Anthropic) to help revise this document's wording, structure, and tables in response to instructor feedback; to draft the pseudocode, diagrams, and Sections 6 to 8, 10, and 11; to write and run the E1 and E2 experiment scripts; in Assignment 5 to write and run the prototype in `prototype/`, its tests, the benchmark, the CI workflow, and README.md; and in Assignment 6 to write and run the worker fix, baseline A, tests T2 (two workers), T4, T5, T6, T8, T9, and T11, the T7 benchmark, the Docker and Compose files, and the reconciled document. The tests and benchmarks were run first in a separate Linux environment and then again by GitHub Actions on the repository (Section 10); I have not yet rerun them on my own computer. I reviewed the design, code, and results, and I am responsible for all of it. Reused software: PostgreSQL 16, RabbitMQ, FastAPI, uvicorn, psycopg 3, pika, pytest, Docker Compose, Mermaid, and GitHub Actions. No code, images, or data from other projects are reused.
 
### References
 
- National Science Foundation. [Award 2540315, "Orchestrating Generative AI-based Agents for Personalized and Scalable Computing Education."](https://www.nsf.gov/awardsearch/show-award/?AWD_ID=2540315) Supports the project context.
- Qian, Yizhou, Meishan Liu, and Liye Zhu. [Exploring the Quality and Effectiveness of AI-Generated Feedback in Introductory Programming.](https://www.nature.com/articles/s41599-026-07920-7) Humanities and Social Sciences Communications, 2026. Supports the claim that AI feedback quality varies.
- Heickal, Hasnain, and Andrew Lan. [A Classroom Study of LLM-Generated Feedback Intervention in Introductory Programming.](https://proceedings.mlr.press/v339/heickal26a.html) Proceedings of Machine Learning Research, 2026. Supports the claim that feedback type and validity affect usefulness.
- Moodle. [Using Analytics.](https://docs.moodle.org/502/en/Using_analytics) Moodle 5.2 documentation. Supports rule-based analytics as the baseline approach.
- OpenAI. [Agents: Orchestration](https://developers.openai.com/api/docs/guides/agents/orchestration) and [Function Calling](https://developers.openai.com/api/docs/guides/function-calling). Support LLM orchestration as a building block deferred here.
- Richardson, Chris. [Pattern: Transactional outbox.](https://microservices.io/patterns/data/transactional-outbox.html) microservices.io. Supports writing the event and its outgoing message in one transaction (Decision 1).
- RabbitMQ. [Reliability Guide.](https://www.rabbitmq.com/docs/reliability) Supports acknowledgements, publisher confirms, and redelivery (Decision 2, T5, T10).
- PostgreSQL Global Development Group. [INSERT, ON CONFLICT clause.](https://www.postgresql.org/docs/current/sql-insert.html) PostgreSQL 16 documentation. Supports the duplicate-safe insert tested in E1.
- Psycopg. [Psycopg 3 documentation.](https://www.psycopg.org/psycopg3/docs/) Database driver used in E1.
- Mermaid. [Flowchart syntax](https://mermaid.js.org/syntax/flowchart.html) and [accessibility options](https://mermaid.js.org/config/accessibility.html). Used to draw Figures 1–9; the editable sources are in `assets/src/`.
- Brown, Simon. [The C4 model: diagrams.](https://c4model.com/diagrams) Basis for the context and container views in Section 4.
- Microsoft. [Architecture decision record.](https://learn.microsoft.com/en-us/azure/well-architected/architect-role/architecture-decision-record) Azure Well-Architected Framework. Basis for the format of Decisions 1 and 2.
- Featonby, Malcolm. [Making retries safe with idempotent APIs.](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) Amazon Builders' Library. Supports using `event_id` as a client-chosen duplicate key (Section 5, Decision 2).
- FastAPI. [FastAPI documentation.](https://fastapi.tiangolo.com/) Web framework used for intake and the dashboard.
- Pika. [Pika documentation.](https://pika.readthedocs.io/en/stable/) RabbitMQ client used for publisher confirms and manual acknowledgements.
- RabbitMQ. [Consumer Acknowledgements and Publisher Confirms.](https://www.rabbitmq.com/docs/confirms) Supports the acknowledgement and confirm settings in `common.py` and `worker.py`.
- GitHub. [Communicating with Docker service containers.](https://docs.github.com/en/actions/use-cases-and-examples/using-containerized-services/about-service-containers) Basis for running PostgreSQL and RabbitMQ in the CI workflow.
- pytest. [pytest documentation.](https://docs.pytest.org/en/stable/) Test runner for T1–T11.
- Docker. [Docker Compose file reference.](https://docs.docker.com/reference/compose-file/) Basis for `compose.yaml` (services, health checks, `depends_on`, volumes).
- RabbitMQ. [Negative Acknowledgements.](https://www.rabbitmq.com/docs/nack) Supports rejecting a failed message without requeue (Section 7).
- RabbitMQ. [Dead Letter Exchanges](https://www.rabbitmq.com/docs/dlx) and [Quorum Queues](https://www.rabbitmq.com/docs/quorum-queues). Considered for bounding retries; the declined alternative in Section 12.
- U.S. Department of Education. [FERPA.](https://studentprivacy.ed.gov/ferpa) Student-record privacy rules relevant before any real data is used (Section 11).
 
### Supporting media and evidence
 
| Item | Location | Purpose |
|---|---|---|
| Figure 1, problem workflow (`assets/problem_workflow.png`) | Section 1, Current workflow | Where lost or duplicated events harm the instructor's task |
| Figure 2, context view (`assets/context.png`) | Section 4, Boundary and outside participants | Boundary and outside participants |
| Container view table | Section 4, Main parts and messages | Running parts, messages, saved state |
| Figure 3, workflow (`assets/workflow.png`) | Section 4, Main parts and messages | How one event moves through the parts |
| Figure 4, deployment view (`assets/deployment.png`) | Section 4, Where parts run | Where each part runs |
| Figure 5, data diagram (`assets/data.png`) | Section 6 | Records, sample values, and relationships |
| Figures 6 to 9, sequence diagrams (`assets/seq_normal.png`, `assets/seq_lost.png`, `assets/seq_crash.png`, `assets/seq_retry.png`) | Section 7 | How one event moves through the parts and recovers |
| Editable sources of Figures 1–9 | [assets/src/](assets/src/) (Mermaid `.mmd` files) | Lets the figures be changed and re-rendered |
| Figure 10, dashboard with a `stuck` event (`evidence/dashboard_stuck_event.png`) | Section 10, T11 | Observed output of the failing-event fix |
| E1 and E2 code, run instructions, full logs | [Appendix A](#appendix-a-experiments-e1-and-e2-code-and-evidence) | Reproduce and check experiments E1 and E2 |
| Prototype code and tests | [prototype/](prototype/) | The working path in Section 9 |
| Run instructions | [README.md](README.md) | Install, run (Compose or direct), test, and benchmark |
| Compose deployment | [compose.yaml](compose.yaml), [Dockerfile](prototype/Dockerfile), [compose_smoke.py](prototype/compose_smoke.py) | Five-container deployment and its CI check |
| CI workflow | [lost-events-ci.yml](../.github/workflows/lost-events-ci.yml) | Recorded check in Sections 9 and 10 |
| Test run | [test_run_local.txt](evidence/test_run_local.txt) (15 of 15 passed) | Recorded check |
| Test results T1–T11 | One JSON file per test in [evidence/](evidence/), for example [T1_normal.json](evidence/T1_normal.json), [T5_crash_FH.json](evidence/T5_crash_FH.json), [T10_lost_messages_with_reconciler.json](evidence/T10_lost_messages_with_reconciler.json), [T11_failing_event_stuck.json](evidence/T11_failing_event_stuck.json); Assignment 5's [T10_variant_burst.json](evidence/T10_variant_burst.json) | Raw evidence for Section 10 |
| Benchmarks | [benchmark_summary.json](evidence/benchmark_summary.json), [benchmark_requests.csv](evidence/benchmark_requests.csv); [t7_summary.json](evidence/t7_summary.json), [t7_requests.csv](evidence/t7_requests.csv), [t7_output.txt](evidence/t7_output.txt) | Measurements and baselines in Section 10 |
| Program logs | [evidence/logs/](evidence/logs/) | Intake, worker, and dashboard logs for every run |
| Dashboard screenshots | [before recovery](evidence/dashboard_before_recovery.png), [after recovery](evidence/dashboard_after_recovery.png) (Assignment 5), [stuck event](evidence/dashboard_stuck_event.png) (Assignment 6) | G003 pending, then analyzed; E2 stuck |

### Final document check

- [x] Terms and examples make the project understandable to a beginner.
- [x] All twelve sections contain project-specific content.
- [x] Requirements connect to design and tests.
- [x] Architecture, components, data, and algorithms agree.
- [x] Targets and plans are separate from observations.
- [x] Tables, images, pseudocode, references, and evidence links render correctly.
- [x] Images have alternative text, captions, and readable labels.
- [x] Run instructions and evidence support reproduction.
- [ ] I am prepared to present my work and orally review the same selected group mate.
- [x] Remaining work and maintenance needs are explicit.
- [x] Instructional placeholders are removed from the final submission.

## Appendix A: Experiments E1 and E2 code and evidence

To reproduce E1, save the three files below into one folder, start a scratch PostgreSQL 16 server, and run the harness. **The script drops and recreates its tables, so use an empty scratch database.**

```bash
docker run --rm -d --name e1-pg -e POSTGRES_PASSWORD=e1 -p 55432:5432 postgres:16
pip install "psycopg[binary]"
mkdir -p evidence
E1_DSN="host=localhost port=55432 user=postgres password=e1 dbname=postgres" \
  python run_experiment.py 20 | tee evidence/e1_output.txt
docker stop e1-pg
```

The broker is simulated: `run_experiment.py` redelivers any message whose worker process exited without printing `ACK <event_id>`. A full run takes about 1.5 minutes.

<details>
<summary>Full console log of the recorded run (2026-11-21)</summary>

```text
E1 run started 2026-11-21T07:06:08+00:00
python 3.13.18, psycopg 3.3.9, PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1), Linux x86_64
trials per scenario: 20; max deliveries per message: 5

[guarded] S1 control, no crash (F-A)
    expected {'processed_rows': 3, 'flags': 1}
    observed values across trials {'processed_rows': [3], 'flags': [1]}; deliveries per run [3]
    correct trials: 20/20   (11.2 s)
    sample delivery log (trial 1):
      E1 attempt 1: exit=0 out='ACK E1' err=''
      E2 attempt 1: exit=0 out='ACK E2' err=''
      E3 attempt 1: exit=0 out='ACK E3' err=''

[naive  ] S1 control, no crash (F-A)
    expected {'counter_value': 3, 'flags': 1}
    observed values across trials {'counter_value': [3], 'flags': [1]}; deliveries per run [3]
    correct trials: 20/20   (11.1 s)
    sample delivery log (trial 1):
      E1 attempt 1: exit=0 out='ACK E1' err=''
      E2 attempt 1: exit=0 out='ACK E2' err=''
      E3 attempt 1: exit=0 out='ACK E3' err=''

[guarded] S6 crash after commit on E17 (F-H)
    expected {'processed_rows': 3, 'flags': 1}
    observed values across trials {'processed_rows': [3], 'flags': [1]}; deliveries per run [4]
    correct trials: 20/20   (14.2 s)
    sample delivery log (trial 1):
      E19 attempt 1: exit=0 out='ACK E19' err=''
      E20 attempt 1: exit=0 out='ACK E20' err=''
      E17 attempt 1: exit=137 out='' err=''
      E17 attempt 2: exit=0 out='DUPLICATE E17\nACK E17' err=''

[naive  ] S6 crash after commit on E17 (F-H)
    expected {'counter_value': 3, 'flags': 1}
    observed values across trials {'counter_value': [4], 'flags': [2]}; deliveries per run [4]
    correct trials: 0/20   (14.0 s)
    sample delivery log (trial 1):
      E19 attempt 1: exit=0 out='ACK E19' err=''
      E20 attempt 1: exit=0 out='ACK E20' err=''
      E17 attempt 1: exit=137 out='' err=''
      E17 attempt 2: exit=0 out='ACK E17' err=''

[guarded] S7 two requests, crash on E22 (F-I)
    expected {'processed_rows': 2, 'flags': 0}
    observed values across trials {'processed_rows': [2], 'flags': [0]}; deliveries per run [3]
    correct trials: 20/20   (10.4 s)
    sample delivery log (trial 1):
      E21 attempt 1: exit=0 out='ACK E21' err=''
      E22 attempt 1: exit=137 out='' err=''
      E22 attempt 2: exit=0 out='DUPLICATE E22\nACK E22' err=''

[naive  ] S7 two requests, crash on E22 (F-I)
    expected {'counter_value': 2, 'flags': 0}
    observed values across trials {'counter_value': [3], 'flags': [1]}; deliveries per run [3]
    correct trials: 0/20   (10.4 s)
    sample delivery log (trial 1):
      E21 attempt 1: exit=0 out='ACK E21' err=''
      E22 attempt 1: exit=137 out='' err=''
      E22 attempt 2: exit=0 out='ACK E22' err=''

[guarded] concurrent duplicate delivery: each of E1-E3 sent to 2 workers at once (F-A)
    expected {'processed_rows': 3, 'flags': 1}
    observed processed_rows [3], flags [1]
    correct trials: 20/20
    sample outcomes (trial 1):
      exit=0 out='DUPLICATE E1\nACK E1' err=''  |  exit=0 out='ACK E1' err=''
      exit=0 out='ACK E2' err=''  |  exit=0 out='DUPLICATE E2\nACK E2' err=''
      exit=0 out='DUPLICATE E3\nACK E3' err=''  |  exit=0 out='ACK E3' err=''

wrote evidence/e1_results.json
```

</details>

<details>
<summary>schema.sql</summary>

```sql
-- Experiment E1 schema. Mirrors Section 6 of DESIGN.md (events, processed_events, flags)
-- plus one extra table used only by the naive worker.

DROP TABLE IF EXISTS flags, processed_events, naive_counts, naive_flags, events CASCADE;

CREATE TABLE events (
    event_id     TEXT PRIMARY KEY,
    student_id   TEXT NOT NULL,
    session_id   TEXT NOT NULL,
    occurred_at  TIMESTAMPTZ NOT NULL,
    event_type   TEXT NOT NULL CHECK (event_type IN ('question', 'full_solution_request')),
    text         TEXT NOT NULL,
    received_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Guarded worker: existence of a row means "analysis for this event is finished".
CREATE TABLE processed_events (
    event_id     TEXT PRIMARY KEY REFERENCES events(event_id),
    processed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE flags (
    flag_id          BIGSERIAL PRIMARY KEY,
    student_id       TEXT NOT NULL,
    session_id       TEXT NOT NULL,
    rule_id          TEXT NOT NULL,
    trigger_event_id TEXT NOT NULL REFERENCES events(event_id),
    reason           TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (student_id, session_id, rule_id)
);

-- Naive worker: keeps a running per-student counter, incremented once per message.
CREATE TABLE naive_counts (
    student_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    n          INTEGER NOT NULL,
    PRIMARY KEY (student_id, session_id)
);

CREATE TABLE naive_flags (
    flag_id          BIGSERIAL PRIMARY KEY,
    student_id       TEXT NOT NULL,
    session_id       TEXT NOT NULL,
    trigger_event_id TEXT NOT NULL
);
```

</details>

<details>
<summary>worker.py</summary>

```python
"""Experiment E1 worker: processes ONE delivered message, then "acknowledges" it.

Run as a separate OS process so it can be killed for real.

    python worker.py <mode> <event_id>

mode       guarded  -> the design in DESIGN.md Section 7 (PROCESS_MESSAGE)
           naive    -> a plausible simpler design that counts messages
event_id   the message body

Acknowledgement is printed to stdout as the line "ACK <event_id>".
If the process exits without printing it, the harness treats the message
as unacknowledged and redelivers it, as a broker with manual acks would.

Environment variables:
    E1_DSN                 PostgreSQL connection string
    E1_CRASH_AFTER_COMMIT  event_id; when processing this event the worker
                           calls os._exit(137) right after COMMIT and before ACK
    E1_CRASH_ONCE_FILE     path; the crash happens only if this file does not
                           exist yet (so the redelivered attempt can finish)
"""

import os
import sys

import psycopg

WINDOW_SECONDS = 600
THRESHOLD = 3
REASON = ("Review suggested. This is not a finding of misconduct. "
          "Rule R1: 3 or more full-solution requests within 600 seconds.")


def maybe_crash(event_id: str) -> None:
    target = os.environ.get("E1_CRASH_AFTER_COMMIT")
    marker = os.environ.get("E1_CRASH_ONCE_FILE")
    if target != event_id:
        return
    if marker and os.path.exists(marker):
        return
    if marker:
        with open(marker, "w") as f:
            f.write("crashed\n")
    sys.stdout.flush()
    os._exit(137)  # hard exit: no cleanup, no ACK


def process_guarded(conn: psycopg.Connection, event_id: str) -> None:
    with conn.transaction():
        cur = conn.execute(
            "INSERT INTO processed_events(event_id) VALUES (%s) "
            "ON CONFLICT (event_id) DO NOTHING", (event_id,))
        if cur.rowcount == 0:
            # Redelivery of finished work: write nothing.
            raise _AlreadyDone()
        e = conn.execute(
            "SELECT student_id, session_id, occurred_at, event_type "
            "FROM events WHERE event_id = %s", (event_id,)).fetchone()
        student_id, session_id, occurred_at, event_type = e
        if event_type == "full_solution_request":
            (n,) = conn.execute(
                "SELECT count(*) FROM events "
                "WHERE student_id = %s AND session_id = %s "
                "AND event_type = 'full_solution_request' "
                "AND occurred_at BETWEEN %s - make_interval(secs => %s) AND %s",
                (student_id, session_id, occurred_at, WINDOW_SECONDS, occurred_at),
            ).fetchone()
            if n >= THRESHOLD:
                conn.execute(
                    "INSERT INTO flags(student_id, session_id, rule_id, trigger_event_id, reason) "
                    "VALUES (%s, %s, 'R1', %s, %s) "
                    "ON CONFLICT (student_id, session_id, rule_id) DO NOTHING",
                    (student_id, session_id, event_id, REASON))
    # COMMIT happened when the transaction block exited.


def process_naive(conn: psycopg.Connection, event_id: str) -> None:
    with conn.transaction():
        e = conn.execute(
            "SELECT student_id, session_id, event_type FROM events WHERE event_id = %s",
            (event_id,)).fetchone()
        student_id, session_id, event_type = e
        if event_type == "full_solution_request":
            (n,) = conn.execute(
                "INSERT INTO naive_counts(student_id, session_id, n) VALUES (%s, %s, 1) "
                "ON CONFLICT (student_id, session_id) DO UPDATE SET n = naive_counts.n + 1 "
                "RETURNING n", (student_id, session_id)).fetchone()
            if n >= THRESHOLD:
                conn.execute(
                    "INSERT INTO naive_flags(student_id, session_id, trigger_event_id) "
                    "VALUES (%s, %s, %s)", (student_id, session_id, event_id))


class _AlreadyDone(Exception):
    """Raised inside the transaction to roll it back on a redelivery."""


def main() -> int:
    mode, event_id = sys.argv[1], sys.argv[2]
    with psycopg.connect(os.environ["E1_DSN"]) as conn:
        try:
            if mode == "guarded":
                process_guarded(conn, event_id)
            elif mode == "naive":
                process_naive(conn, event_id)
            else:
                print(f"unknown mode {mode}", file=sys.stderr)
                return 2
        except _AlreadyDone:
            print(f"DUPLICATE {event_id}")
        maybe_crash(event_id)      # crash point: after COMMIT, before ACK
        print(f"ACK {event_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

</details>

<details>
<summary>run_experiment.py</summary>

```python
"""Experiment E1: does a worker crash after COMMIT and before ACK create duplicates?

Compares the guarded worker (DESIGN.md Section 7) with a naive worker that
counts messages. Uses a real PostgreSQL server and real OS process exits.
The broker is SIMULATED: this harness plays the broker's role by redelivering
any message whose worker process exited without printing "ACK <event_id>".

    E1_DSN="host=... port=... user=... dbname=..." python run_experiment.py [trials]

Writes a human-readable log to stdout and machine-readable results to
evidence/e1_results.json (path relative to the repository root).
"""

import json
import os
import platform
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
WORKER = HERE / "worker.py"
DSN = os.environ["E1_DSN"]
MAX_DELIVERIES = 5

# Fixtures from DESIGN.md Section 2 (times on 2026-01-15 UTC).
FIXTURES = {
    "F-A": [("E1", "S1", "10:00:00"), ("E2", "S1", "10:04:00"), ("E3", "S1", "10:08:00")],
    "F-H": [("E19", "S6", "10:00:00"), ("E20", "S6", "10:04:00"), ("E17", "S6", "10:08:00")],
    "F-I": [("E21", "S7", "10:00:00"), ("E22", "S7", "10:04:00")],
}


def reset_and_load(fixture: str) -> None:
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute((HERE / "schema.sql").read_text())
        for event_id, student, hhmmss in FIXTURES[fixture]:
            conn.execute(
                "INSERT INTO events(event_id, student_id, session_id, occurred_at, event_type, text) "
                "VALUES (%s, %s, 'sess-1', %s, 'full_solution_request', 'Write the whole function for me')",
                (event_id, student, f"2026-01-15T{hhmmss}Z"))


def deliver(mode: str, event_id: str, env: dict) -> tuple[bool, str]:
    """One delivery = one worker process. Returns (acked, stdout)."""
    p = subprocess.run([sys.executable, "-I", str(WORKER), mode, event_id],
                       env=env, capture_output=True, text=True, timeout=30)
    acked = f"ACK {event_id}" in p.stdout
    return acked, f"exit={p.returncode} out={p.stdout.strip()!r} err={p.stderr.strip()[-200:]!r}"


def run_sequential(mode: str, fixture: str, crash_event: str | None) -> dict:
    reset_and_load(fixture)
    marker = Path(tempfile.mkdtemp()) / "crashed"
    env = {**os.environ, "E1_DSN": DSN, "E1_CRASH_ONCE_FILE": str(marker)}
    if crash_event:
        env["E1_CRASH_AFTER_COMMIT"] = crash_event
    deliveries, log = 0, []
    for event_id, _, _ in FIXTURES[fixture]:
        for attempt in range(1, MAX_DELIVERIES + 1):
            deliveries += 1
            acked, detail = deliver(mode, event_id, env)
            log.append(f"{event_id} attempt {attempt}: {detail}")
            if acked:
                break
    return {"deliveries": deliveries, "log": log, **counts(mode, fixture)}


def counts(mode: str, fixture: str) -> dict:
    student = FIXTURES[fixture][0][1]
    with psycopg.connect(DSN) as conn:
        q = lambda sql: conn.execute(sql, (student,)).fetchone()[0]
        if mode == "guarded":
            return {
                "processed_rows": q("SELECT count(*) FROM processed_events p JOIN events e USING (event_id) WHERE e.student_id = %s"),
                "flags": q("SELECT count(*) FROM flags WHERE student_id = %s"),
            }
        return {
            "counter_value": q("SELECT coalesce(max(n), 0) FROM naive_counts WHERE student_id = %s"),
            "flags": q("SELECT count(*) FROM naive_flags WHERE student_id = %s"),
        }


def run_concurrent_duplicates(fixture: str) -> dict:
    """Deliver each message to TWO guarded workers started at the same moment."""
    reset_and_load(fixture)
    env = {**os.environ, "E1_DSN": DSN}
    outcomes = []
    for event_id, _, _ in FIXTURES[fixture]:
        barrier = threading.Barrier(2)
        results = [None, None]

        def go(i):
            barrier.wait()
            results[i] = deliver("guarded", event_id, env)

        threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        outcomes.append([r[1] for r in results])
    return {"outcomes": outcomes, **counts("guarded", fixture)}


SCENARIOS = [
    # name, mode, fixture, crash_event, expected (what a correct system must show)
    ("S1 control, no crash",              "guarded", "F-A", None,  {"processed_rows": 3, "flags": 1}),
    ("S1 control, no crash",              "naive",   "F-A", None,  {"counter_value": 3, "flags": 1}),
    ("S6 crash after commit on E17",      "guarded", "F-H", "E17", {"processed_rows": 3, "flags": 1}),
    ("S6 crash after commit on E17",      "naive",   "F-H", "E17", {"counter_value": 3, "flags": 1}),
    ("S7 two requests, crash on E22",     "guarded", "F-I", "E22", {"processed_rows": 2, "flags": 0}),
    ("S7 two requests, crash on E22",     "naive",   "F-I", "E22", {"counter_value": 2, "flags": 0}),
]


def main() -> None:
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    with psycopg.connect(DSN) as conn:
        server_version = conn.execute("SHOW server_version").fetchone()[0]
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"E1 run started {started}")
    print(f"python {platform.python_version()}, psycopg {psycopg.__version__}, "
          f"PostgreSQL {server_version}, {platform.system()} {platform.machine()}")
    print(f"trials per scenario: {trials}; max deliveries per message: {MAX_DELIVERIES}\n")

    report = {"started_utc": started, "postgresql": server_version,
              "python": platform.python_version(), "trials": trials, "scenarios": []}

    for name, mode, fixture, crash, expected in SCENARIOS:
        t0 = time.perf_counter()
        runs = [run_sequential(mode, fixture, crash) for _ in range(trials)]
        elapsed = time.perf_counter() - t0
        keys = list(expected)
        observed = {k: sorted({r[k] for r in runs}) for k in keys}
        correct = sum(all(r[k] == expected[k] for k in keys) for r in runs)
        deliveries = sorted({r["deliveries"] for r in runs})
        print(f"[{mode:7}] {name} ({fixture})")
        print(f"    expected {expected}")
        print(f"    observed values across trials {observed}; deliveries per run {deliveries}")
        print(f"    correct trials: {correct}/{trials}   ({elapsed:.1f} s)")
        print("    sample delivery log (trial 1):")
        for line in runs[0]["log"]:
            print(f"      {line}")
        print()
        report["scenarios"].append({"name": name, "mode": mode, "fixture": fixture,
                                    "crash_after_commit": crash, "expected": expected,
                                    "observed": observed, "deliveries_per_run": deliveries,
                                    "correct_trials": correct, "trials": trials,
                                    "sample_log": runs[0]["log"]})

    conc = [run_concurrent_duplicates("F-A") for _ in range(trials)]
    conc_correct = sum(r["processed_rows"] == 3 and r["flags"] == 1 for r in conc)
    print("[guarded] concurrent duplicate delivery: each of E1-E3 sent to 2 workers at once (F-A)")
    print("    expected {'processed_rows': 3, 'flags': 1}")
    print(f"    observed processed_rows {sorted({r['processed_rows'] for r in conc})}, "
          f"flags {sorted({r['flags'] for r in conc})}")
    print(f"    correct trials: {conc_correct}/{trials}")
    print("    sample outcomes (trial 1):")
    for pair in conc[0]["outcomes"]:
        print(f"      {pair[0]}  |  {pair[1]}")
    report["concurrent"] = {"correct_trials": conc_correct, "trials": trials,
                            "sample": conc[0]["outcomes"]}

    out = Path.cwd() / "evidence" / "e1_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
```

</details>

### Experiment E2: lost messages and the reconciliation sweep

E2 uses E1's `schema.sql` and `worker.py`. Save `run_e2.py` in the same folder as those files and run:

```bash
E1_DSN="host=localhost port=55432 user=postgres password=e1 dbname=postgres" \
  python run_e2.py 10 | tee evidence/e2_output.txt
```

<details>
<summary>Full console log of the recorded E2 run (2026-11-22)</summary>

```text
E2 run 2026-11-23T03:39:01+00:00  PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)  psycopg 3.3.9  trials=10
accepted events: 100; lost messages: 10 ['G003', 'G008', 'G012', 'G027', 'G033', 'G041', 'G056', 'G064', 'G079', 'G095']; delayed messages: 5 ['G002', 'G019', 'G047', 'G070', 'G088']
expected for a correct system: 100 analyzed, 0 never analyzed, 5 flags (G-S1..G-S5), 0 duplicate records

[no_sweep]
    accepted             100
    analyzed             90
    never_analyzed       10
    flags                3
    flagged              ['G-S3', 'G-S4', 'G-S5']
    resent               0
    duplicates_ignored   0
    correct trials: 0/10

[sweep]
    accepted             100
    analyzed             100
    never_analyzed       0
    flags                5
    flagged              ['G-S1', 'G-S2', 'G-S3', 'G-S4', 'G-S5']
    resent               15
    duplicates_ignored   5
    found_by_sweep       ['G002', 'G003', 'G008', 'G012', 'G019', 'G027', 'G033', 'G041', 'G047', 'G056', 'G064', 'G070', 'G079', 'G088', 'G095']
    correct trials: 10/10
```

</details>

<details>
<summary>run_e2.py</summary>

```python
"""Experiment E2: are lost events found and recovered by the reconciliation sweep?

Uses the same tables and guarded worker logic as E1 (schema.sql, worker.py),
with a real PostgreSQL server. The message queue is SIMULATED as a Python list
so that chosen messages can be dropped (lost) or delayed on purpose.

    E1_DSN="..." python run_e2.py [trials]

Fixture F-G: 20 students x 5 events = 100 accepted events. Students G-S1 to G-S5
each have 3 full-solution requests within 600 s plus 2 questions (5 flags
expected). The other 15 students send only questions.

Injected faults (same IDs every trial; delivery order shuffled per trial):
  LOST    10 messages are never delivered, including the flag-triggering
          (third) request of G-S1 and G-S2.
  DELAYED 5 messages are held back and delivered only AFTER the sweep has run,
          so the sweep re-sends them and each arrives twice.

Modes:
  no_sweep  queue only: whatever is lost stays lost
  sweep     after the queue drains, RECONCILE finds accepted events with no
            processed_events row and re-sends them; then delayed originals arrive
"""

import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, os.environ.get("E1_DIR", str(Path(__file__).resolve().parent)))
from worker import process_guarded, _AlreadyDone  # noqa: E402

DSN = os.environ["E1_DSN"]
SCHEMA = Path(os.environ.get("E1_DIR", Path(__file__).resolve().parent)) / "schema.sql"
BASE = datetime(2026, 1, 15, 10, 0, 0, tzinfo=timezone.utc)


def fixture_fg():
    events, n = [], 0
    for s in range(1, 21):
        student = f"G-S{s}"
        for k in range(5):
            n += 1
            eid = f"G{n:03d}"
            if s <= 5 and k < 3:
                etype, t = "full_solution_request", BASE + timedelta(minutes=4 * k)
            else:
                etype, t = "question", BASE + timedelta(minutes=15 + k)
            events.append((eid, student, t, etype))
    return events


EVENTS = fixture_fg()
# third full-solution request of G-S1 is G003, of G-S2 is G008
LOST = ["G003", "G008", "G012", "G027", "G033", "G041", "G056", "G064", "G079", "G095"]
DELAYED = ["G002", "G019", "G047", "G070", "G088"]


def reset_and_load(conn):
    conn.execute(SCHEMA.read_text())
    for eid, student, t, etype in EVENTS:
        conn.execute(
            "INSERT INTO events(event_id, student_id, session_id, occurred_at, event_type, text) "
            "VALUES (%s, %s, 'sess-1', %s, %s, 'fixture text')", (eid, student, t, etype))


def deliver(conn, eid, stats):
    try:
        process_guarded(conn, eid)
        stats["processed"] += 1
    except _AlreadyDone:
        stats["duplicates_ignored"] += 1


def reconcile(conn):
    """RECONCILE: accepted events that have no processed_events row."""
    rows = conn.execute(
        "SELECT e.event_id FROM events e LEFT JOIN processed_events p USING (event_id) "
        "WHERE p.event_id IS NULL ORDER BY e.event_id").fetchall()
    return [r[0] for r in rows]


def run(mode, seed):
    rng = random.Random(seed)
    stats = {"processed": 0, "duplicates_ignored": 0, "resent": 0}
    with psycopg.connect(DSN, autocommit=True) as conn:
        reset_and_load(conn)
        queue = [e[0] for e in EVENTS if e[0] not in LOST and e[0] not in DELAYED]
        rng.shuffle(queue)
        for eid in queue:
            deliver(conn, eid, stats)
        if mode == "sweep":
            missing = reconcile(conn)
            stats["resent"] = len(missing)
            stats["found_by_sweep"] = missing
            for eid in missing:
                deliver(conn, eid, stats)
        late = DELAYED[:]
        rng.shuffle(late)
        for eid in late:                      # delayed originals finally arrive
            deliver(conn, eid, stats)
        q = lambda sql: conn.execute(sql).fetchone()[0]
        stats["accepted"] = q("SELECT count(*) FROM events")
        stats["analyzed"] = q("SELECT count(*) FROM processed_events")
        stats["never_analyzed"] = q("SELECT count(*) FROM events e LEFT JOIN processed_events p "
                                    "USING (event_id) WHERE p.event_id IS NULL")
        stats["flags"] = q("SELECT count(*) FROM flags")
        stats["flagged"] = sorted(r[0] for r in conn.execute("SELECT student_id FROM flags").fetchall())
    return stats


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    with psycopg.connect(DSN) as c:
        ver = c.execute("SHOW server_version").fetchone()[0]
    print(f"E2 run {datetime.now(timezone.utc).isoformat(timespec='seconds')}  "
          f"PostgreSQL {ver}  psycopg {psycopg.__version__}  trials={trials}")
    print(f"accepted events: {len(EVENTS)}; lost messages: {len(LOST)} {LOST}; "
          f"delayed messages: {len(DELAYED)} {DELAYED}")
    print("expected for a correct system: 100 analyzed, 0 never analyzed, 5 flags "
          "(G-S1..G-S5), 0 duplicate records\n")
    for mode in ["no_sweep", "sweep"]:
        results = [run(mode, seed) for seed in range(trials)]
        def vals(k): return sorted({str(r[k]) for r in results})
        correct = sum(r["analyzed"] == 100 and r["never_analyzed"] == 0 and r["flags"] == 5
                      for r in results)
        print(f"[{mode}]")
        for k in ["accepted", "analyzed", "never_analyzed", "flags", "flagged",
                  "resent", "duplicates_ignored"]:
            print(f"    {k:20} {', '.join(vals(k))}")
        if mode == "sweep":
            print(f"    {'found_by_sweep':20} {results[0]['found_by_sweep']}")
        print(f"    correct trials: {correct}/{trials}\n")


if __name__ == "__main__":
    main()
```

</details>
