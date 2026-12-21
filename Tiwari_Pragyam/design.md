# Your Project Design

**Author:** Pragyam Tiwari
**Course:** CSC 59866  
**Selected project and option:** Reproducible distributed systems lab platform 
**Current assignment:** 6
**Submission deadline:** December 21<br>
**Presentation:** December 21<br>
**Last updated:** December 21

## Progress note

Assignment 6 finalizes the design and the prototype.

**Changed since Assignment 5**

- The rule "an applied count never decreases" is now enforced by the runner (`applied_decreased`, part of validity rule V1), with 4 new unit tests.
- The full test pass was repeated on the new revision: 69 of 69 checks, and the local CI script passes 19 of 19 after the duration-5 run was taken out of CI (Section 9).
- Sections 9 to 12 were reconciled with the code.
- `finals/src/` holds a runnable demo copy of the prototype with a driver, `demo.py`.

**Where things stand**

- Hosted CI has run once, on Linux, for the Assignment 5 revision: 19 of 20 checks passed, and the 5-second T1 run missed its catch-up limit (Sections 9 and 10). The final revision has not run there.
- Still open: the hand-run baseline, a second operating system, and any user other than me.
- Semester II milestones, with dependencies and completion criteria, are in Section 11.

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

## 1 Problem research and scope

**Problem and affected people:** In a distributed systems course, students run a small multi-machine program on their own laptops and trigger failures such as a network cut. Two students who follow the same instructions can see different results, and neither can tell whether the difference comes from their code or their computer. Students may spend hours debugging correct code or learn the wrong lesson. Instructors cannot describe one expected result for the class, cannot compare work fairly, and end up fixing laptops one at a time. (A distributed system is a program split into parts that run on different machines and talk over a network. A container is a lightweight package holding a program and what it needs to run.)

*Concrete scenario.* A student starts a three-node database (a primary copy and two replica backups, each in a container). A replica starts before the primary is ready and never syncs. The student then cuts the primary-to-replica link for ten seconds and sees that replica stay stale, and concludes "replicas do not catch up after a cut," which is wrong. A classmate whose replica started correctly sees it catch up. The lesson only works if events happen in the same order every time.

| Stakeholder | Need | Pain today |
|---|---|---|
| Student | Run the lab, trigger a failure, and trust what they observe | Cannot tell a bug in their code from an environment quirk |
| Instructor | One expected result per exercise, easy to compare work | Fixes machines one at a time; results differ per student |
| Lab author (instructor or TA) | Add a new lab or failure without writing new tooling | Each lab needs its own hand-written setup and failure scripts |

**Current workflow:** (1) Student starts each service by hand or with a shared Docker Compose file. (2) Student waits and guesses when the services are ready. (3) Student types a command to cut the network link at whatever moment they choose. (4) Student reads logs and decides what happened. (5) Student removes containers; old data may remain for the next run. Difficulty occurs at steps 2, 3 and 5: readiness is guessed, failure timing depends on typing, and leftovers carry over.

**Evidence:** *Sources (Section 12).* Labtainers (Irvine et al., 2017) is about cybersecurity labs, so it only supports the general point that environment differences make lab exercises hard to share. Docker documentation says Compose waits only until a container is running, not ready, unless a health check is added, and that `docker compose down` keeps named volumes unless `-v` is used. The NSF CyberTraining page shows only that funding exists for training materials. None of these shows that students see different outcomes from a network cut, so I tested that directly.

*My experiment (revised for Assignment 2, corrected in Assignment 4).* I wrote a small three-node replicated log ([node.py](evidence/experiment/node.py)) and ran it 12 times with [run_trials.py](evidence/experiment/run_trials.py) on one machine (macOS, Docker Desktop 29.2.1). Each run wrote about 5 values per second for 20 s and cut the primary-to-replica1 link for 10 s. Raw rows: [results.csv](evidence/experiment/results.csv) and [run.log](evidence/experiment/run.log). Catch-up has two definitions in the corrected script: time until replica1 holds the count the primary had at reconnect, and time until it equals the primary's current count.

| Condition (4 runs each) | Cut start | Final agreement | Catch-up to the count held at reconnect | Catch-up to equal the current primary | Missing on replica1 at end of cut |
|---|---|---|---|---|---|
| Primary ready first, cut at the scheduled moment | 4 s | 4 of 4 | 0.1 to 0.4 s | 0.9 s in all four | 50 |
| Primary ready first, cut started at a varying moment (4.7 to 8.8 s, as a student typing it would) | 4.7 to 8.8 s | 4 of 4 | 0.2 to 0.4 s | 0.2 to 1.2 s | 49 to 50 |
| Replicas started before the primary, no readiness wait | 4 s | 0 of 4 | never (both replicas had exited) | never | not measurable |

What this shows:

1. Start order alone decided whether any replica existed at all (0 of 4 agreed versus 8 of 8), the difference that the scenario above describes.
2. The cut itself was timed well: 10.2 to 10.3 s for a requested 10 s.
3. With a controlled start the numbers were close across all eight runs (writes during the cut 49 to 50; catch-up to the reconnect-time count spread 0.3 s).

**Correction.** In Assignment 2 I reported catch-up times of 1.1 to 6.1 s and concluded that moving only the cut moment changed catch-up by a factor of five. That was an error in my script: it waited for the 20 s writer to finish before timing catch-up, so the number mostly measured the time until the workload ended. Timed while writing continues, catch-up is 0.1 to 0.4 s whatever the cut moment (8 runs, one laptop), so this experiment no longer supports "cut timing changes the result"; only the start-order result stands. The earlier files are kept for transparency as [results_assignment2_original.csv](evidence/experiment/results_assignment2_original.csv), [run_trials_assignment2_original.py](evidence/experiment/run_trials_assignment2_original.py) and [run_assignment2_original.log](evidence/experiment/run_assignment2_original.log).

**Limits.** The node program is my own simplified model, not student code; that replicas exit when the primary is not yet reachable is my assumption about a naive implementation; all runs were on one laptop; no students were involved.

**Planned, not yet done.** Ask two or three students or a TA what differences they saw in distributed systems labs; test whether other setup details (versions, container resources, leftover data) change results; rerun on a second operating system. The remaining unchecked assumptions are listed in Section 2.

**Cut mechanism and its limits:** The runner will cut the link with `docker network disconnect` and `docker network connect` on the target container (here replica1), using the Docker command line that students already have. It needs no proxy, no extra privileges and no change to the application, and it runs on macOS, Windows and Linux with Docker, unlike Pumba, which its documentation says targets Linux only. Limits: it isolates one container from the whole lab network rather than cutting a single pair of services (acceptable here because replicas do not talk to each other, assumption A5 in Section 2); timing is only accurate to about 0.3 s (the 10 s cut measured 10.3 s); I have tested it only on macOS Docker Desktop, so Windows and Linux behaviour is unverified. Found in Assignment 5: a plain `docker network connect` does not restore the container's Compose service-name alias, so the other nodes could not find the reconnected node; the runner now records the aliases before the cut and passes them with `--alias` on reconnect (Section 10, failure F-1). Fallback if a lab needs a per-link cut or added delay: Toxiproxy, which requires pointing the services at the proxy.

**Six-week contribution:** A small runner driven by a YAML lab file, demonstrated on one lab (the three-node database, a ten-second network cut). The runner reads the file, starts the services, waits until each is healthy, cuts the link on schedule, records results, and cleans up. Because six weeks is short, I separate the minimum from the stretch:

- *Minimum (must work):* one lab file for the three-node database; start, wait for health checks, one `network_cut` failure at a scheduled time for a set duration, a results file with the measurements below, and cleanup that removes containers, network and volumes.
- *Stretch (only if time remains):* repeated-trial mode, a second failure type (stop a container or add delay), a second lab file to prove reuse.

The measurements are values saved during the cut, values the replica missed, catch-up time, and whether all nodes finally agreed. A sketch of the lab file (the format as revised in Assignment 3: images and health checks now live in the Compose file, see Decision 1). Fields marked `# required` must be present; the others have defaults:

```yaml
lab: replicated-kv                 # required: lab name, used in the results file
compose: compose.yaml              # required: Compose file with images and health checks
services:                          # required: services the runner measures or cuts
  primary:  {role: primary}
  replica1: {role: replica}
  replica2: {role: replica}
workload:                          # required fields: the service, paths, port and field name below
  {write_service: primary, write_path: /put, write_port: 18080, state_path: /, state_field: applied,
   writes_per_second: 5, total_seconds: 30}    # last two optional, defaults shown; state_port optional (8080)
failure:                           # required
  type: network_cut                # required: only network_cut in the minimum
  target: replica1                 # required: service isolated from the lab network
  start_after_seconds: 10          # required: seconds after the workload starts
  duration_seconds: 10             # required
measure: [writes_during_cut, missing_on_replica, catch_up_seconds, final_agreement]  # required
cleanup: {remove_volumes: true}    # optional, default true
timeouts: {ready_seconds: 60, catch_up_seconds: 30}   # optional, defaults shown
```

**Semester II scope:** Make the YAML format general enough for other labs and failures, support more nodes and workloads, add repeated trials to find which setup details (readiness, cut timing, versions, container resources, leftover data) must be controlled, and add instructor-friendly output for comparing runs.

**Exclusions:** This semester: one lab (the replicated database), one failure type (network cut), student laptops with Docker. Not included: other exercises or failures in the prototype, cloud setups, grading, and a user interface.

![Workflow of a student running the lab today versus with the proposed runner. Today: start services by hand, guess readiness, type the cut command, read logs, leftover data remains. Proposed: read YAML lab file, start services, wait for health checks, cut link on schedule, save results file, clean up.](assets/workflow.svg)

Figure 1. Current manual workflow (top) and proposed runner workflow (bottom). The three manual steps that cause inconsistent results (guessing readiness, typing the cut, leftover data) become automatic steps driven by one YAML lab file.

## 2 Requirements and system specification

| ID | Required behavior and conditions | Acceptance check | Design and test reference |
|---|---|---|---|
| F1 | Given a valid YAML lab file, the runner starts every listed service and reports it ready only after its health check passes. No fault is injected before all services are ready. | Start the three-node lab with the replicas listed first; the log shows the primary healthy before any replica is started or the cut scheduled. | Section 5 Environment manager; Section 7 `run_lab` steps `up --wait`; Section 9 feasibility check; tests T1, T4 (Section 10, run) |
| F2 | The runner cuts the connection between the primary and the target replica at `start_after_seconds` after the workload starts and restores it after `duration_seconds`. | Run with start 10 s and duration 10 s; the recorded cut start is 10 s (within the Q1 tolerance) and the recorded length is 10 s (within tolerance). | Section 5 Fault injector; Decision 2; Section 7 cut steps; Section 9 feasibility check; tests T1, T2 (run) |
| F3 | The runner writes one results file per run with: values saved during the cut, values missing on the cut-off replica at the end of the cut, catch-up time after reconnect, and whether all nodes finally agree. | The results file exists after the run and every field has a value, or an explicit "not measurable" with a reason (for example, a replica never started). | Section 5 Observer and Results writer; Section 6 ResultFile; Section 7; tests T1, T4, T5, T6 (run) |
| F4 | After a run, the runner removes the lab's containers, network and volumes, so the next run starts empty. | After two runs in a row, the second run's first read from every node returns no data from the first run, and no lab containers, networks or volumes remain. | Section 5 Environment manager (`down -v`); Section 7 interrupted sequence; Section 9 feasibility check; tests T1, T3 (run) |
| F5 | The lab (services, failure, measurements, cleanup) is defined only in the YAML file; changing the failure duration or the target service needs no change to runner code. | Change `duration_seconds` from 10 to 5 in the file only; the recorded cut length is about 5 s. | Section 5 Lab loader; Section 6 LabSpec; Decision 1; `check_lab.py`; tests T1, T7 (run) |
| C1 | After the cut is restored and the workload has stopped, every node that is running must end with the same stored values (no value lost, none applied twice or out of order). | Cut during the workload, reconnect, and compare all three nodes' contents; a violation would be a replica that skips a value written during the cut. | Section 5 Observer; Section 6 NodeState rule; Section 7 overlap (2); test T2 (run) |
| V1 | **Valid run (added in Assignment 5).** A run is *valid* only if all hold: every service was healthy before the workload; every node held no data at the start; the cut started within 1 s of its scheduled time; the cut lasted the requested length plus or minus 0.5 s; the cut was restored; and no node's applied count decreased in any sampled read (added in Assignment 6). Otherwise the run ends with status `invalid`, each reason is recorded, and the run is not used in a comparison (Q1). | Default lab: valid. A cut issued 3 s late, a cut never restored, and an old volume that is not removed each end `invalid` with the matching reason (`timing_out_of_tolerance`, `cut_not_restored`, `not_clean_start`); a count that goes down is `applied_decreased` (unit-tested only). | Section 5 `status` and exit 8; Section 6 ResultFile; Section 7 `validity_reasons`; tests T1, T8, T9, T10 |
| Q1 | **Comparable results (proposed targets, unmeasured).** Two runs of the same lab file on different laptops are *comparable* if all of these hold: final agreement is the same (true) in both; the recorded cut length is within 10 ± 0.5 s; the cut starts within 1 s of its scheduled time; writes during the cut differ by at most 2; and catch-up time (`catch_up_seconds`, defined in Section 5) differs by at most 1 s. | Run the lab 10 times on one laptop and 3 times on a second laptop with a different operating system; compute the spread of each quantity and report the share of run pairs that meet all five conditions. Target: at least 90% of pairs. | Sections 4 to 7 (one monotonic clock, fixed workload schedule); tests T1 and T2 and the baseline in Section 10 (run on one laptop; cross-laptop part not yet done) |
| Q2 | One command runs the whole lab (start, wait, cut, record, clean up) on a student laptop in under 3 minutes for the 30 s workload (proposed). | Time the command from start to finished results file on a laptop with Docker installed. | Section 7 resource estimate; Section 9 minimal path; test T1; measured in Assignment 5: about 38 s per run (Section 10) |

**Why these thresholds.** They are proposals, set from my 12-run experiment as corrected in Assignment 4 (Section 1). In the eight runs with a controlled start the cut length was 10.2 to 10.3 s, writes during the cut 49 to 50, values missing 49 to 50, catch-up to the reconnect-time count 0.1 to 0.4 s, and time to equal the current primary 0.2 to 1.2 s. The Q1 tolerances (cut length 0.5 s, writes 2, catch-up 1 s) are several times the spread seen on one laptop, to leave room for a second laptop and a second operating system, which I have not tested; they may be too loose to detect real setup differences. They will be revised after the cross-system runs; until then they are not results.

**Inputs and outputs:**

- *Ordinary example.* Input: `lab.yaml` for the replicated database (start 10 s, duration 10 s, 5 writes per second for 30 s). Output: a results file such as `writes_during_cut: 49`, `missing_on_replica: 49`, `catch_up_seconds: 0.4`, `final_agreement: true`, plus the lab name, start and end times and tool versions (values are from my experiment, not from the final tool).
- *Unsuccessful example.* Input: the same file, but the replica service fails to become healthy within the readiness timeout. Output: no failure is injected; the run stops with the error "replica1 not ready after 60 s", the results file records `final_agreement: not measurable` with that reason, and cleanup still runs. A second unsuccessful input is a file missing a required field (for example `duration_seconds`); the runner rejects it before starting anything and names the missing field. A third: the cut command is issued 3 s late (a test fixture); the numbers look normal, but the run is marked `invalid` with reason `timing_out_of_tolerance` and is not used in a comparison.

**Assumptions:** (A1) Students have Docker installed and can run it on macOS, Windows or Linux; check by running the setup on one laptop of each type (macOS checked, others not). (A2) `docker network disconnect/connect` behaves the same on the three systems; check with the Q1 cross-laptop runs; the first hosted Linux run passed 19 of 20 checks (Section 9). (A3) Instructors want one expected result per exercise; check by asking a TA or instructor (not yet done). (A4) Differences in setup change what students see; supported only for start order by my experiment on one machine (the cut-moment effect I reported in Assignment 2 was a measurement error, Section 1), still to be checked with students (not yet done). (A5) Replicas do not need to talk to each other in this lab, so isolating one container from the network equals cutting the primary-to-replica link; true by construction in this lab (replicas only receive entries from the primary), and any lab that needs a per-link cut must use the Toxiproxy fallback.

**Constraints:** One student, about six weeks for the prototype, free tools only (Docker, Docker Compose, a scripting language), a normal laptop with 8 GB of memory, one lab and one failure type in the prototype, no cloud, no grading and no user interface.

## 3 Alternatives and selected solution

| Approach and source | Useful behavior | Limitation | Evidence or assumption |
|---|---|---|---|
| 1. Manual setup (simple baseline): student starts each container and types the cut command | Needs no extra tools; full control | Readiness guessed, cut moment depends on typing, leftovers stay; fails F1, F2, F4, Q1 | My experiment (Section 1): starting replicas before the primary left no replica running in 4 of 4 runs; the cut-moment effect reported in Assignment 2 was withdrawn |
| 2. Shared Docker Compose file ([Docker docs](https://docs.docker.com/compose/intro/compose-application-model/)) | Same services and settings for every student; one command to start | No readiness wait without health checks; named volumes survive `down`; no scheduled cut or results file | Docker documentation (startup order, `compose down`); my two-service test |
| 3. Compose plus Toxiproxy ([Toxiproxy](https://github.com/Shopify/toxiproxy)) | Cuts or delays a connection through an HTTP API; works on any operating system Docker runs on | Services must be pointed at the proxy, changing the lab; still no readiness, results or cleanup | Project documentation; not yet tried |
| 4. Compose plus Pumba ([Pumba](https://github.com/alexei-led/pumba)) | Stops containers, adds delay and loss | Documentation says it targets Linux, not Windows; no readiness, results or cleanup | Project documentation; not tried |
| 5. YAML-driven runner using Compose and `docker network disconnect` (candidate) | One file defines the lab; runner covers readiness, scheduled cut, results and cleanup (F1 to F5); no proxy or extra privileges | More code to build and test; cuts a whole container, not one link; timing accurate to about 0.3 s | My experiment used this cut mechanism on macOS; Windows and Linux untested |

**Choice and reason:** Approach 5, because it is the only one that can meet all of F1 to F5 and Q1 with free tools on any operating system Docker supports, and because the YAML file gives the reuse across labs that the platform needs. It carries more build effort than approaches 2 to 4, which is why the minimum scope is limited to one lab and one failure type. Approach 1 is kept as the baseline to compare against, and approach 3 as the fallback if a per-link cut is needed.

### Decision 1

**Context and requirement:** The runner needs to know how to start the services (images, health checks, start order) and what the failure and measurements are (F1, F5). The YAML lab file could hold all of it or only part.  
**Options:** (a) The lab file lists services with image and health check, and the runner generates a Compose file. (b) The lab file only points to a hand-written Compose file and describes the workload, failure and measurements.  
**Decision and reason:** Option (b). Compose already supports health checks, start order (`depends_on` with `service_healthy`) and `up --wait`, which the feasibility check showed gives a healthy primary before the replicas start (Section 9). Generating Compose files would mean rebuilding that, which does not fit the six-week minimum.  
**Consequences:** Less code and a lab author can use all Compose features. A lab is now two files (`lab.yaml` and `compose.yaml`), and the lab file cannot be fully checked without reading the Compose file (for example, that each service name exists). The earlier sketch's `image` and `health` fields moved out of `lab.yaml`.  
**Status and revisit condition:** Accepted. Reconsider if lab authors find two files confusing or if checking names across the two files causes frequent mistakes.

### Decision 2

**Context and requirement:** F2 needs a cut of one service at a scheduled time on macOS, Windows and Linux, with no change to the lab's services (Q1, constraints).  
**Options:** (a) `docker network disconnect` and `connect` on the target container. (b) Toxiproxy between services. (c) Pumba.  
**Decision and reason:** Option (a). In six runs the disconnect and connect calls took about 0.04 to 0.09 s each, the target lost contact with the primary while replica2 did not, and contact returned within 0.12 s of reconnecting (Section 9). It needs only the Docker command line, while Pumba is documented as Linux-only and Toxiproxy requires the services to be pointed at a proxy.  
**Consequences:** No extra software and no change to the lab, but the cut isolates a whole container rather than one pair of services, and I have measured only on macOS Docker Desktop. The reconnect must also restore the container's network aliases, which the first working version of the runner did not do (Section 10, failure F-1). Only the `network_cut` failure type is supported in the minimum.  
**Status and revisit condition:** Accepted. Reconsider if a lab needs a cut between two specific services, added delay or packet loss (use Toxiproxy), or if the Windows or Linux test shows different behaviour.

## 4 Architectural design

![Architecture diagram. Inside a dashed box for the student laptop: lab files (lab.yaml and compose.yaml) are read by the Runner, which contains a lab loader and validator, environment manager, workload driver, fault injector, observer and results writer. The Runner calls Docker Engine and Compose to start, cut, restore and remove containers, writes values to the primary, reads state from the primary and replicas, and writes a results file. In the lab network, the primary replicates log entries to replica1 and replica2; replica1 is the one that is cut. The student starts the Runner; the lab author writes the lab files.](assets/architecture.svg)

Figure 2. Architecture of the lab platform. Numbers show the order of one run. Editable source: [architecture.mmd](assets/architecture.mmd) (Mermaid, same structure).

**Boundary and outside participants:** Everything runs on one student laptop. The boundary is the Runner program plus the lab's containers. Outside it are the student or instructor, who starts a run with one command and reads the results file, and the lab author, who writes `lab.yaml` and `compose.yaml`. Docker Engine and Compose are outside my code but inside the laptop.

**Main parts and messages:**

- *Runner* (I build): reads and validates the lab files (arrow 2), asks Docker to start the services and wait for health (3), writes values to the primary through its HTTP interface (4), reads each service's state (5), cuts and restores the target's network connection at the scheduled times (3), writes the results file (6), and removes everything at the end. It is the only part that decides timing.
- *Docker Engine and Compose* (reused): start containers in dependency order, run health checks, disconnect and connect a container to the lab network, and delete containers, network and volumes.
- *Lab containers* (lab-provided): in the first lab, a primary that stores an ordered log and pushes each entry to the replicas, retrying until acknowledged, and two replicas that apply entries in order. Replicas do not talk to each other.
- *Lab files and results file*: plain files. Lab files are read-only inputs; the results file is the one record of a run.

**Where parts run:** The Runner runs directly on the laptop and talks to Docker through the `docker` command line. The three containers run inside Docker's virtual machine on macOS and Windows, or directly on the host on Linux. The Runner reaches the primary through a published port on localhost and reads replica state with `docker exec`, because a cut container cannot publish a port. The only dependencies are Docker with Compose, Python, and one Python library (PyYAML) for reading the lab file.

**What I build reuse or simulate:** *Build:* the Runner and its six parts, and the first lab's `lab.yaml`. *Reuse:* Docker, Compose (health checks, `up --wait`, `down -v`), `docker network disconnect/connect`, PyYAML. *Simulate:* the key-value service is a small program I wrote ([node.py](evidence/experiment/node.py)) to stand in for a student's database; it is lab content, not part of the platform.

## 5 Component design and interfaces

| Component | Responsibility | Input | Output or state change |
|---|---|---|---|
| Lab loader and validator | Read `lab.yaml`, check required fields, supported failure type, and that the failure target is a listed service | Path to `lab.yaml` | A validated lab description, or an error naming the first problem; no containers touched |
| Environment manager | Remove leftovers, start the lab with `compose up --wait`, remove everything at the end | Validated lab | Running healthy services; later no containers, network or volumes left |
| Workload driver | Send values to the write service at the set rate for the set time | Workload settings | Values stored on the primary; a list of acknowledged writes with times |
| Fault injector | Disconnect the target at `start_after_seconds`, reconnect after `duration_seconds`, record actual times | Failure settings | Target cut from the lab network, then restored; recorded cut start and end |
| Observer | Read each service's state (how many values applied) before, during and after the cut | Service names, state path and field | Samples of applied count per service; catch-up and agreement values |
| Results writer | Write one results file with the measures requested in `lab.yaml` plus run details | Samples, write list, cut times | `results/<lab>-<time>.json` |

**Critical operation:** `run_lab`. It performs one complete run of a lab (start, wait, workload, cut, restore, measure, clean up) and produces the results file. It satisfies F1 to F4 and, through the timing it records, Q1.

**Input:** One command: `runner run <path-to-lab.yaml> [--results-dir DIR]`. Caller: a student or instructor at a terminal; no identity or login. `path` is a readable YAML file. Required fields are those marked in the Section 1 sketch: `lab` (text), `compose` (path to a Compose file, relative to the lab file), `services` (names with `role`), `workload.write_service`, `write_path`, `state_path` and `state_field` (text) and `write_port` (integer, the primary's port published on localhost), `failure.type` (only `network_cut`), `failure.target` (a name from `services`), `start_after_seconds` and `duration_seconds` (numbers, ranges in the table below), and `measure` (a list of known measure names). Optional: `writes_per_second` (default 5), `total_seconds` (default 30), `cleanup.remove_volumes` (default true). Example: the `lab.yaml` in Section 1, run as `runner run labs/replicated-kv/lab.yaml`.

*Test-only options (Assignment 5).* To test the invalid-run rule the runner accepts `--test-cut-delay S` (issue the cut S seconds late), `--test-skip-restore` (never reconnect the target; cleanup still does) and `--test-seed-leftover` (create an old volume with one log entry before the clean start). A result made with one of them lists it in `test_hooks`; never use them for a real result.

*Allowed values (fixed in Assignment 4; the loader rejects anything else with exit 2).*

| Field | Type | Allowed | Default |
|---|---|---|---|
| `lab`, service names | text | 1 to 32 characters from `a-z 0-9 _ -` | none |
| `compose` | path | relative to the lab file, inside the lab folder | none |
| `services.<name>.role` | text | `primary` (exactly one) or `replica` | none |
| `failure.type` | text | `network_cut` | none |
| `failure.target` | text | a service with role `replica` | none |
| `failure.start_after_seconds` | number | 1 to 3600 | none |
| `failure.duration_seconds` | number | 1 to 600 | none |
| `workload.writes_per_second` | integer | 1 to 50 | 5 |
| `workload.write_port`, `workload.state_port` | integer | 1 to 65535 | none, 8080 |
| `workload.total_seconds` | integer | 5 to 3600, and at least `start_after_seconds + duration_seconds + 5` so the cut ends before the workload and catch-up can be seen | 30 |
| `measure` | list | any of `writes_during_cut`, `missing_on_replica`, `catch_up_seconds`, `final_agreement` | none |
| `timeouts.ready_seconds`, `timeouts.catch_up_seconds` | integer | 1 to 600 | 60, 30 |
| `cleanup.remove_volumes` | true or false | | true |

**Output:** Exit code and a results file. Exit code 0 means the run finished and the file has every requested measure. The file (JSON) contains: `lab`, `run_started` and `run_finished` (times), `status` (`ok`, `invalid` or an error name), `valid` (true or false), `invalid_reasons` (empty for a valid run) and `test_hooks`, `cut_start_s` and `cut_end_s` (actual seconds after workload start), `writes_total`, `writes_during_cut`, `missing_on_replica` (target's missing values at the end of the cut), `catch_up_seconds` (time from reconnect until the target's applied count is at least the primary's count read just before reconnecting), `catch_up_to_current_seconds` (until it equals the primary's current count; informational), `writes_unconfirmed` (primary's final count minus acknowledged writes), `final_agreement` (true or false), `sample_count` and `applied_decreased` (reads kept for the decreasing-count check, and the services whose count went down), `initial_applied` and `final_applied` (count per service, read after startup and after the workload), and `tool_versions` (Docker, Compose, runner). Example (values from my experiment, not from the final tool): `writes_during_cut: 49, missing_on_replica: 49, catch_up_seconds: 0.4, final_agreement: true`. A measure that could not be taken is `null` with a reason in `notes`. The full field list, types and rules are in Section 6.

**Errors:**

| Condition | Exit code | What the caller sees | Caller action |
|---|---|---|---|
| Lab file missing, unreadable, missing a required field, or unsupported value | 2 | Message naming the file and field; nothing started | Fix the file and rerun |
| A service not healthy within the readiness timeout (default 60 s) | 3 | "`replica1` not healthy after 60 s"; no failure injected; results file with `status: not_ready` and measures `null`; cleanup runs | Read the service's logs, fix the lab, rerun |
| Docker not installed or not running | 4 | Message naming the missing command or daemon; nothing started | Start Docker, rerun |
| Cut or restore command fails | 5 | Results file with `status: fault_error`; the runner tries to reconnect the target, then cleans up | Rerun; if it repeats, report the Docker version |
| Another run in progress (lock file present with a running pid), or a lab project that this runner does not own already exists | 6 | Message naming the lock file or the project; nothing started | Wait; a lock whose pid is not running is replaced automatically; for a project not owned, rename the lab |
| Results directory cannot be written | 7 | Results JSON printed to standard error; cleanup runs | Fix the folder and rerun |
| The run finished but is not valid (rule V1: late or unrestored cut, old data at the start, or a count that decreased) | 8 | Results file with `status: invalid` and the reasons; cleanup runs | Fix the cause; do not use the run in a comparison |
| Interrupted (Ctrl-C, SIGTERM) | 130 | Results file with `status: interrupted`; target reconnected; everything removed | Rerun |
| Unexpected internal error | 1 | Message and `status: error` with the reason in `notes`; cleanup runs | Report with the tool versions in the results file |

**Repeated or overlapping calls:** Each run starts by removing leftovers of the same lab (`compose down -v`), so running the command twice in a row gives two independent runs on an empty start (F4). Each run writes a new timestamped results file and never edits an earlier one. Two runs at the same time are not supported: a lock file makes the second one exit with code 6, because both would share container names and the published port. If a run is interrupted (Ctrl-C), the runner catches the signal, reconnects the target, and cleans up before exiting; what survives an abrupt kill is analysed in Section 8 (A2) and tested in T3.

**Resolved in Assignment 4:** The ranges are in the table above. `catch_up_seconds` is defined as the time from the connect command returning until the target's applied count is at least the primary's count read just before reconnecting; this fixes the target, so writes that continue after reconnect do not inflate it (the earlier measurement problem, Section 1). The results file format is in Section 6. The overlap and interruption behavior left open in Assignment 3 is in Sections 7 and 8.

## 6 Data structure design

The facts a run depends on are the lab description (what to do), the run's own progress (where it is), the writes and samples it observes, the cut it performs, the state inside the lab's containers, and the results file it leaves behind. Table rows are in the order they are created during one run. Example values follow the ordinary example in Section 2 and are illustrations of the format, not measurements.

| Record or structure | Fields and example values | Relationships and rules | Persistence |
|---|---|---|---|
| **LabSpec** (the lab file, written by the lab author) | `lab: replicated-kv`; `compose: compose.yaml`; `services: {primary: {role: primary}, replica1: {role: replica}, replica2: {role: replica}}`; `workload: {write_service: primary, write_path: /put, state_path: /, state_field: applied, writes_per_second: 5, total_seconds: 30}`; `failure: {type: network_cut, target: replica1, start_after_seconds: 10, duration_seconds: 10}`; `measure: [writes_during_cut, missing_on_replica, catch_up_seconds, final_agreement]`; `cleanup: {remove_volumes: true}`; `timeouts: {ready_seconds: 60, catch_up_seconds: 30}` | Every service name must exist in the Compose file. Exactly one service has role `primary`; `write_service` is that service; `failure.target` has role `replica` (cutting the primary is not supported, because the measures assume the primary stays reachable). Numeric ranges are in Section 5. Read once at the start and never modified by the runner. | A file in the lab folder; kept under version control by the lab author. Survives everything. |
| **Run** (the runner's progress) | `run_id: 20261220T154501Z-3f9a` (UTC start time plus 4 random hex digits); `project: lab-replicated-kv` (the Compose project name, forced to `lab-` plus the lab name); `phase: cut` (one of `validating, starting, workload, cut, restoring, measuring, cleaning, done`); `pid: 48211` | At most one active Run per `project`. `phase` only moves forward in the order listed; a Run in `cut` always has a recorded `cut.actual_start_s`. | In memory, mirrored by the lock file `.runner.lock` (JSON with `run_id`, `pid`, `project`, `started`) in the lab folder (so an unwritable results directory cannot stop a run from being locked or cleaned up). The lock is removed at exit; if it survives a crash it is *stale* when its `pid` is no longer running. |
| **WriteRecord** (one per value the workload sends) | `index: 57`; `sent_at_s: 11.40` (seconds after workload start, runner's monotonic clock); `outcome: acked`; `seq: 58` (the sequence number the primary returned) or `outcome: unknown` with `seq: null` | `seq` is assigned only by the primary: unique, starting at 1, no gaps. `index` is the runner's own counter and is not the same as `seq` (a write with an unknown outcome uses an index but may or may not have used a `seq`). The runner never resends a write (see Section 7). | In memory; only the totals survive in the results file. |
| **Sample** (one read of a service's applied count) | `t_s: 12.1`; `service: replica2`; `applied: 61` (or `null` if the read failed) | `applied` never decreases for one service; a decrease means a node lost data and is recorded as a violation of C1. | In memory; **implemented in 0.1 (Assignment 6)**: every read taken at the cut's end, during catch-up and at the end is kept, `decreasing()` checks them, and the results file records `sample_count` and `applied_decreased`. A decrease makes the run invalid with reason `applied_decreased`. Reads before the cut are not sampled (limit in Section 10). |
| **CutRecord** (one per run) | `scheduled_start_s: 10.0`; `actual_start_s: 10.06`; `primary_at_reconnect: 99` (primary's applied count read just before reconnecting); `target_at_reconnect: 50`; `actual_end_s: 20.31`; `reconnect_ok: true` | `actual_end_s > actual_start_s`; `primary_at_reconnect` is read *before* the connect command, so it is fixed and does not move as writes continue. `missing_on_replica = primary_at_reconnect - target_at_reconnect`. | In memory; copied into the results file. |
| **NodeState** (inside each lab container; lab content, not platform code) | Primary: ordered `log` of values, `applied = length(log)`, e.g. 99. Replica: `applied`, e.g. 50 | A replica accepts entry `seq` only if `seq == applied + 1`; a duplicate (`seq <= applied`) is acknowledged but ignored; a gap (`seq > applied + 1`) is refused. The primary resends from the replica's acknowledged `applied` until acknowledged. | The primary's log is saved on its named volume (`/data/log.jsonl`), so it survives a restart and is removed only by `down -v`; replicas keep their count in memory and lose it with the container. |
| **ResultFile** (one per run) | See the example below | Written only at the end of a run (or in the `finally` step after a failure), under a new file name `<lab>-<run_id>.json`; never edits an earlier file. `status` is one of `ok, invalid, not_ready, fault_error, interrupted, error`; `valid` is true only for `ok`, and `invalid_reasons` lists the V1 reasons (`timing_out_of_tolerance, cut_not_restored, not_clean_start, applied_decreased`) or, for any other status, the status itself. | A file in the results directory; survives until the user deletes it. |

Example results file (format illustration with rounded, illustrative values; real files, with the two extra fields `sample_count` and `applied_decreased`, are in [evidence/final/T1/results1/](evidence/final/T1/results1/), where for the 30 s lab `writes_total` is 150):

```json
{
  "lab": "replicated-kv", "run_id": "20261220T154501Z-3f9a",
  "run_started": "2026-12-20T15:45:01Z", "run_finished": "2026-12-20T15:45:44Z",
  "status": "ok", "valid": true, "invalid_reasons": [],
  "cut_scheduled_s": 10.0, "cut_start_s": 10.06, "cut_end_s": 20.31,
  "writes_total": 147, "writes_unconfirmed": 0, "writes_during_cut": 49,
  "missing_on_replica": 49,
  "catch_up_seconds": 0.4, "catch_up_to_current_seconds": 0.9,
  "initial_applied": {"primary": 0, "replica1": 0, "replica2": 0},
  "final_applied": {"primary": 147, "replica1": 147, "replica2": 147},
  "final_agreement": true, "sample_count": 21, "applied_decreased": [],
  "tool_versions": {"docker": "29.2.1", "compose": "5.0.2", "runner": "0.1"},
  "notes": []
}
```

**Ownership:** Each fact has one authoritative place. The *primary* owns the order and number of writes (`seq`, `applied`); the runner never invents a `seq`. The *lab author's file* owns what the run should do; the runner only reads it. The *runner* owns timing (cut start and end, catch-up) because it is the only part that decides when to act, and it uses one clock (`time.monotonic`) for all of them so that a change of the laptop's clock cannot reorder events. The *results file* is the only record of a run; `final_agreement` and `final_applied` are written from the same final reads, and `final_agreement` is computed from `final_applied` rather than stored separately, so they cannot disagree. `writes_total` is the count of writes the primary acknowledged to the runner; the primary's final `applied` is the authority for what was really stored, and the difference is reported as `writes_unconfirmed` (a write whose reply was lost).

**Invalid combinations:** Prevented before a run: a missing or unknown field, a target that is not a replica or not in the Compose file, `start_after_seconds + duration_seconds + 5 > total_seconds`, or a Compose file that the safety checks in Section 8 reject (loader, exit 2, nothing started). Detected after the run and before writing: `status: ok` with any requested measure `null` is rejected and the status is changed to `error` with the reason in `notes`; `actual_end_s <= actual_start_s` is an `error`; a `Sample` that decreases adds the reason `applied_decreased` and makes the run `invalid`. A stale lock is the only state that can describe a run that no longer exists, and it is detected by its dead `pid`. `valid` is computed once from `status`, and `invalid_reasons` from the four conditions of V1 (plus the status itself for other statuses), so the two cannot disagree.

**Retention and deletion:** Containers, network and volumes of a run are removed at the end of that run (`down -v`) and again at the start of the next, so nothing carries over (F4). Results files are kept until the user deletes them, because they are the student's evidence; they contain no names or accounts, only lab data and tool versions. With `cleanup.remove_volumes: false` (a lab author's choice) volumes are kept, the results file says so in `notes`, and F4 is then not satisfied for that lab by design. Deleting a results file loses only that run's record; nothing else depends on it.

## 7 Algorithm design and execution

The critical operation is `run_lab` (Section 5). Its correctness rule is C1: after the cut is restored and the workload has stopped, every running node ends with the same stored values, none lost, none applied twice or out of order. Two mechanisms protect it. Inside the lab, the replica's apply rule (accept `seq` only when it is `applied + 1`) and the primary's resend-until-acknowledged make the replicas converge. In the runner, a write is never resent, so it cannot be stored twice, and the runner reads the final counts only after the workload has stopped.

```text
ALGORITHM run_lab(lab_path, results_dir)
    lab <- load_and_validate(lab_path)               # any error: print field name, exit 2; nothing touched
    require docker and compose runnable              # otherwise exit 4
    refuse if project "lab-<lab>" has containers or volumes and no ownership marker   # misuse M2, exit 6
    take_lock(lab_dir/.runner.lock)              # create-exclusive; if it exists and its pid is dead,
                                                     #   replace it; if its pid is alive, exit 6
    result <- new_result(status = "running", every requested measure = null)
    TRY
        compose down -v                              # clean start, F4
        compose up -d --wait --wait-timeout ready_seconds
        if that failed: result.status <- "not_ready"; result.notes += service and reason; GOTO FINALLY
                                                     # no failure is injected before every service is healthy, F1
        result.initial_applied <- applied(every service)   # F4 check: all must be 0 on a clean start
        t0 <- monotonic()                            # workload start; all times below are relative to t0
        start workload thread:                       # runs until total_seconds
            for k = 0, 1, 2, ...:
                wait until t0 + k / writes_per_second            # fixed schedule, so delays do not accumulate
                POST value k to write_service (timeout 2 s)
                record WriteRecord(k, acked with seq, or unknown)   # NO retry: a retry could store the value twice
        wait until t0 + start_after_seconds
        aliases <- network aliases of <target>       # a plain reconnect would lose its service-name alias
        cut.actual_start <- now - t0 ; docker network disconnect <net> <target>
                                                     # on error: result.status <- "fault_error"; GOTO FINALLY
        wait until cut.actual_start + duration_seconds
        cut.primary_at_reconnect <- applied(primary) # read BEFORE reconnecting: a fixed target for catch-up
        cut.target_at_reconnect  <- applied(target)  # read through docker exec, so it works while cut off
        docker network connect --alias <each alias> <net> <target>   # retry up to 3 times; then "fault_error"
        cut.actual_end <- now - t0
        poll applied(target) every 0.1 s until catch_up_seconds timeout:
            if applied(target) >= cut.primary_at_reconnect:
                result.catch_up_seconds <- (now - t0) - cut.actual_end ; stop polling
            record when applied(target) == applied(primary) as catch_up_to_current_seconds
        join workload thread                         # the workload has stopped; only now read final counts
        wait 1 s, then final <- applied(every service)
        result.final_agreement <- (no value is null) and (all values in final are equal)
        compute writes_during_cut, missing_on_replica, writes_unconfirmed
        result.applied_decreased <- decreasing(samples)   # samples = every read from the cut's end on
        result.invalid_reasons <- validity_reasons(cut, initial_applied, restore_skipped, applied_decreased)   # V1
        result.status <- "invalid" if any reasons else "ok"
    CATCH interrupt (Ctrl-C, SIGTERM):  result.status <- "interrupted"
    CATCH other error:                  result.status <- "error"; result.notes += message
    FINALLY                                          # runs on every path above
        if target is still disconnected: docker network connect <net> <target>  (ignore errors)
        check_result(result)                         # status "ok" with a null measure becomes "error"
        write results to a temporary file in results_dir, flush, rename to <lab>-<run_id>.json
                                                     # a reader never sees half a file; if writing fails print the JSON
                                                     #   to standard error and exit 7
        compose down (-v unless remove_volumes is false)
        release_lock
    exit with the code for result.status            # 0 ok, 3 not_ready, 5 fault_error, 8 invalid, 130 interrupted, 1 error
```

*Hidden guarantees, stated.* (1) "Fixed schedule" makes the workload rate independent of how long one request takes, so the number of writes during the cut depends on the cut length and not on laptop speed. (2) Reading `primary_at_reconnect` before the connect command makes catch-up a fixed target; if it were read afterwards, new writes would keep moving the target (this is the error in my Assignment 2 experiment, which timed catch-up after the writer had stopped). (3) Joining the workload thread before the final reads is what lets `final_agreement` mean "all nodes equal after all writes", rather than "equal at some moment". (4) The temporary-file-then-rename step is what makes the results file all-or-nothing on one filesystem. (5) The validity step keeps a run with a late cut, an unrestored cut, leftover data or a decreasing count out of any comparison, instead of letting it pass as an unusual result.

![Sequence diagram of one normal run: the student starts the Runner; the Runner takes a lock, validates the lab file, runs compose down -v and compose up --wait; the workload sends writes to the primary, which acknowledges them and pushes entries to replica1; the Runner disconnects replica1, reads the primary's and the target's applied counts, reconnects after the duration, polls replica1 until it holds the count the primary had at reconnect, reads final counts, writes the results file through a temporary file, removes everything and releases the lock.](assets/sequence.svg)

Figure 3. One normal run of `run_lab`. Editable source: [sequence.mmd](assets/sequence.mmd) (Mermaid, same steps).

**Normal sequence (ordinary example, 5 writes per second for 30 s, cut at 10 s for 10 s):**

1. The student runs `runner run labs/replicated-kv/lab.yaml`. The loader accepts the file (10 + 10 + 5 = 25 is not more than 30). The lock is taken.
2. `down -v` finds nothing; `up --wait` returns after about 3.5 s with the primary healthy and the replicas started after it (Section 9). Phase `workload`.
3. The workload sends value 0 at t = 0 s, value 1 at 0.2 s, and so on; the primary returns `seq` 1, 2, ... and pushes each entry to replica1 and replica2, which apply them in order.
4. At 10.06 s the runner disconnects replica1 (CutRecord `actual_start_s`). The primary keeps accepting writes (about 50 during the cut); replica1 applies none; replica2 keeps up.
5. At 20.1 s the runner reads the primary (99 applied) and replica1 (50 applied), so `missing_on_replica` is 49, then connects replica1 at 20.31 s.
6. The primary's resend delivers entries 51 to 99 in order within about half a second; the poll sees replica1 reach 99 and records `catch_up_seconds` (about 0.4 s in my corrected experiment).
7. The workload stops at 30 s (150 writes). The runner waits 1 s, reads 150, 150, 150, sets `final_agreement` true, writes the file, removes everything and exits 0 after about 38 s in total (measured in Assignment 5, Section 10: 3.5 s start, 30 s workload, 1 s settle, cleanup).

**Interrupted sequence:** The table gives, for each point where a run can stop, what survives and how the system recovers. "Next run" means `runner run` on the same lab.

| Interruption point | State that survives | Recovery and what is verified |
|---|---|---|
| Ctrl-C or SIGTERM at any point (including during the cut) | Nothing after the `finally` step: target reconnected, results file with `status: interrupted` and measures taken so far (others `null`), everything removed, lock released, exit 130 | Automatic. Verified by T3 (variant a): no container, network or volume remains; the file exists and parses |
| Runner killed abruptly (SIGKILL, terminal closed, laptop crash) before the cut | Containers, network, volumes, stale lock; no results file for that run | Next run replaces the stale lock (dead pid), `down -v` removes the leftovers, and the run starts empty. Verified by T3 (variant b) |
| Runner killed abruptly **during the cut** (the selected adverse case, Section 8) | The same, and replica1 is still disconnected from the network; no results file | The next run's `down -v` removes the network and containers, which also removes the disconnected state; after the next run the first read of every node returns no data from the killed run (F4). Verified by T3 (variant b) |
| `up --wait` fails or times out | Some containers running; no failure injected | Exit 3, `status: not_ready`, cleanup runs. T4 |
| `network disconnect` or `connect` fails | Target connected or disconnected, depending on which command failed | Reconnect is tried 3 times, then `status: fault_error`, exit 5, cleanup runs. T5 |
| Failure while writing the results file | A temporary file, which is removed; no half-written result | The JSON is printed to standard error, exit 7, cleanup still runs |
| Failure during final cleanup | Possibly some containers or volumes | The runner prints the command `docker compose -p lab-<lab> down -v` to run by hand; the next run repeats it anyway |

**Overlapping activity:** Three overlaps matter. (1) *Two runs of the same lab at once.* The create-exclusive lock file makes the second runner exit with code 6 before touching Docker; without it both would use the same container names and the same published port and corrupt each other's measures. Two runners that start in the same instant cannot both create the file; a stale lock is replaced only after its `pid` is found not running. (2) *The cut overlapping the workload inside one run.* Writes continue during the cut and after reconnect by design. C1 still holds because replica1 applies only `seq == applied + 1`: entries that arrive late, twice or while it was cut off cannot create a gap or a duplicate, and the primary resends until acknowledged. The runner's catch-up target (`primary_at_reconnect`) is fixed, so later writes cannot make catch-up look slower. (3) *A lost reply (retry).* If the primary stores a value but the reply is lost, the runner records the write as `unknown` and does not resend it, so the value is stored once. At the end the primary's applied count is the authority, and `writes_unconfirmed = primary final applied - acked writes` shows how many replies were lost; a retry with the same value would have had no way to tell the primary "this is the same write", because the sample lab has no request identifier. That is the trade-off: the runner may under-count acknowledged writes, but it never stores one twice.

**Resource estimate:** One run sends about 150 write requests and, during catch-up, at most 300 state reads (0.1 s polling over the 30 s timeout), each a short `docker exec` or HTTP call; the results file is about 1 KB. The three sample containers are small Python processes (their memory was not measured). The estimated run time of about 40 s is well under the Q2 limit of 3 minutes, so no optimization is planned. The measured startup of 3.4 to 3.6 s and the 0.04 to 0.09 s cost of the connect and disconnect calls (Section 9) are the figures this estimate rests on.

## 8 Failures and security

Five adverse scenarios are analysed. A further condition, the laptop going to sleep, is treated as excluded (below).

| Scenario | State that may survive | Expected behavior (what the caller observes) | Check (run in Assignment 5) |
|---|---|---|---|
| **A1. A service never becomes healthy** (for example a replica that crashes at boot, or the primary slow to start) | Some containers running, the network, the lock; no cut was injected | Exit 3 after `ready_seconds`; message "`replica1` not healthy after 60 s"; results file with `status: not_ready`, every measure `null` and the reason in `notes`; cleanup runs; the lock is released | T4 (health check that always fails, `ready_seconds: 10`) |
| **A2. The runner is killed while the target is cut off** (kill -9, terminal closed, laptop crash) | Disconnected target, running containers, network, volumes, stale lock; **no** results file for the run | Caller sees nothing at the time. On the next `runner run`: stale lock replaced (message names it), leftovers removed, new run starts empty and finishes normally. Ctrl-C and SIGTERM do not leave this state (Section 7) | T3 (selected) |
| **A3. A Docker command fails mid-run** (daemon stops, `network connect` returns an error) | Target connected or not; containers present | Exit 5; `status: fault_error`; reconnect tried 3 times; cleanup attempted; if cleanup fails the exact manual command is printed. Measures taken so far are kept, the others are `null` with a reason | T5 (a stand-in `docker` program placed first on `PATH` that fails the connect command) |
| **A4. The results directory cannot be written** (read-only, disk full) | Only a temporary file, which is removed | Exit 7; the results JSON is printed to standard error so the run is not lost; cleanup still runs | T6 (read-only directory) |
| **A5. Old data left by an earlier run** (a volume that a previous run, or a lab that keeps its volumes, did not remove) | A named volume holding the old log, which the primary would load on start | The clean start (`down -v`) removes it, so initial counts are 0 and the run is valid; if the volume is kept on purpose the old data is seen and the run is `invalid` with reason `not_clean_start`, so it is never used in a comparison | T10 (with a control), T13 |

**Selected adverse case for the prototype:** A2, runner killed during the cut. It matters because the whole platform exists to give every student a clean, repeatable start, and this is the case where a leftover cut and leftover data would carry into the next run, which is the problem described in Section 1. It needs no special Docker fault to demonstrate: start a run, wait until the log shows the cut has started, `kill -9` the runner, show that replica1 is still disconnected, run the command again and show the clean second run. The demonstration was carried out in Assignment 5 (T3 in Section 10).

**Excluded conditions and consequences:** (1) *Laptop sleep or a very loaded laptop during a run*: timing stretches; the recorded cut length would fall outside 10 ± 0.5 s, so the run is flagged as not comparable under Q1 rather than prevented. (2) *Docker Desktop or the Docker daemon crashing*: treated as A3 for the runner's own commands; recovery of the daemon itself is the user's. (3) *The primary or a second replica failing during the cut*: not simulated; C1 is then checked only for the nodes that are running. (4) *More than one machine, or a cut between two specific services*: out of scope; needs the Toxiproxy fallback. (5) *A student altering the sample lab's containers by hand during a run*: not defended against; the run is not meaningful, and the results file lists tool versions only.

| Possible misuse and affected asset | Response | Remaining limitation and check |
|---|---|---|
| **M1. A lab folder from someone else is run on the student's laptop.** The Compose file could start a privileged container, share the host network, or mount the student's home directory. Asset: the student's files and laptop | The loader parses the Compose file and rejects (exit 2, naming the line) `privileged: true`, `network_mode: host`, `pid: host`, `cap_add`, host bind mounts whose path is outside the lab folder, and a `compose` path or `extends`/`include` that points outside the lab folder. Names of services and the lab must match `[a-z0-9_-]+`, and all Docker commands are run as argument lists without a shell, so a crafted name cannot add a command. Before starting, the runner prints the images it will use | The check is a list of known dangerous settings, not a proof of safety, and the image itself could be harmful; students should run only labs from the instructor. Check: T7 (lab files with each rejected setting; each must be rejected before any container starts) |
| **M2. Cleanup deletes data that is not the lab's.** A lab named like a student's own Compose project (for example `app`) would make `down -v` remove that project's volumes. Asset: the student's other Docker data | The project name is always `lab-` plus the lab name; before the first start the runner refuses (exit 6) if a project of that name already has containers or volumes and the runner's ownership marker file (written after the runner's own first start) is absent | A student's own project that happens to be named `lab-<lab>` and was created through this runner is treated as the lab's. Check: T7 (create a container labelled with the project name by hand, then run: expected refusal, container untouched) |
| **M3. Results are edited and presented as a run.** A results file is plain JSON, so anyone can change it. Asset: trust in comparing runs | Each file contains tool versions and `run_id`; no protection is claimed | Not defended: the prototype supports comparison between students who cooperate, not grading (Section 1 exclusions). Revisit if the results are ever graded |

## 9 Implementation and feasibility

**Minimal path (working in Assignment 5):** One command, `python3 runner/runner.py run labs/replicated-kv/lab.yaml`, follows Section 7: it validates the lab file and safety rules, takes the lock, starts the three containers with `compose up --wait`, writes 5 values per second for 30 s, cuts replica1 at 10 s for 10 s and reconnects, measures catch-up, writes the results file, and runs `compose down -v`. It exercises F1 to F5 and takes about 38 s (Section 10). Setup and run instructions: [README.md](README.md).

**Feasibility experiment (Assignment 3, unchanged):**

- *Question:* Can Compose and `docker network disconnect` deliver the three things the design depends on: replicas started only after a healthy primary (F1), a cut that isolates only the target and is restored promptly (F2), and cleanup that leaves nothing behind while a plain `down` would keep old data (F4)? Also, can the lab file be read and checked with one small library?
- *Procedure:* [feasibility.py](evidence/feasibility/feasibility.py) runs six times against [compose.yaml](evidence/feasibility/compose.yaml) (primary with a health check and a named volume; two replicas with `depends_on: service_healthy`). Each run: `compose up -d --wait` and time it; compare container start times; write a marker file into the primary's volume; test whether each replica can reach the primary; disconnect replica1 and test again; reconnect and time how long until it can reach the primary; `compose down` and check the marker survives after a new `up`; `compose down -v` and count leftover containers, networks and volumes. Separately, [check_lab.py](evidence/feasibility/check_lab.py) loads [lab.yaml](evidence/feasibility/lab.yaml) with PyYAML and checks required fields.
- *Evidence:* [results.csv](evidence/feasibility/results.csv). macOS, Docker Desktop 29.2.1, Compose 5.0.2.

| Check (6 runs) | Result |
|---|---|
| Replicas started after the primary became healthy | 6 of 6 |
| `up --wait` time until all healthy | 3.4 to 3.6 s |
| Before the cut: replica1 and replica2 reach primary | 6 of 6 both |
| During the cut: replica1 reaches primary / replica2 reaches primary | 0 of 6 / 6 of 6 |
| Time of the disconnect and connect calls | 0.07 to 0.09 s and 0.04 to 0.06 s |
| Time from reconnect until replica1 reaches the primary again | 0.09 to 0.12 s |
| Marker in the named volume survives a plain `down` | 6 of 6 (old data persists) |
| Containers, networks and volumes left after `down -v` | 0, 0, 0 in 6 of 6 |

- *Finding:* All three mechanisms worked as the design assumed, with one gap this experiment could not see: it checked that replica1 could reach the primary *after* reconnecting, but not that the primary could reach replica1 by its service name. The first end-to-end run of the runner exposed it (Section 10, F-1). *Design consequence:* Keep approach 5 and Decisions 1 and 2; reconnect with the recorded aliases; use `compose up --wait` and `down -v` as planned.

**Current implementation (runner revision `0.1+3c1da482`):**

| Status | What |
|---|---|
| **Built** | [runner/runner.py](runner/runner.py) (one file): lab loader and safety checks, lock and ownership marker, environment manager, workload driver, fault injector, observer, results writer, interrupt handling. [labs/replicated-kv/lab.yaml](labs/replicated-kv/lab.yaml) and [compose.yaml](labs/replicated-kv/compose.yaml). Validity rule V1 and the three test-only options (`--test-cut-delay`, `--test-skip-restore`, `--test-seed-leftover`). Tests: [tests/test_loader.py](tests/test_loader.py) and [tests/test_node.py](tests/test_node.py) (31 unit tests, no Docker) and [tests/integration.py](tests/integration.py) (T1 to T13). Benchmark script [scripts/benchmark.py](scripts/benchmark.py) and hand-baseline kit ([procedure](evidence/baseline/procedure.md), [writer script](scripts/baseline_writer.py), [empty table](evidence/baseline/manual-runs.csv)). [README.md](README.md). |
| **Reused** | Docker, Compose (`up --wait`, health checks, `down -v`), `docker network disconnect/connect`, `docker exec`, PyYAML, Python standard library. |
| **Simulated** | The key-value service the lab runs ([node.py](labs/replicated-kv/node.py)): my own simplified replicated log; the primary keeps its log on its volume, replicas keep only a count of applied entries and store no values (Section 6 limit on C1). |
| **Incomplete** | `phase` is only in the log, not stored; the decreasing-count check only sees reads from the cut's end on (6 to 21 reads per run); the hand-run baseline (procedure and empty table ready, not run); Q1 cross-system runs; a second laptop. |
| **Blocked** | Nothing blocks the hosted run any more; what is open is diagnosing the one failed hosted check (F-2, Section 10). |
| **Observed (hosted)** | One GitHub Actions run on Linux, Assignment 5 revision: 19 of 20 checks passed (Section 10, F-2). |
| **Deferred** | Repeated-trial mode, a second failure type, a second lab, Windows, instructor output (Semester II). |

**Reconciliation of the design with the code.** What changed between Sections 4 to 8 and the implementation, and why:

| Design said | Code does | Reason or action |
|---|---|---|
| Lock file and ownership marker in the results directory | Both in the lab folder | An unwritable results directory (A4) would otherwise stop the lock being taken; Sections 5 to 7 updated |
| `connect` after the cut | `connect --alias ...` with aliases recorded before the cut | Failure F-1; Sections 1, 3 and 7 updated |
| Workload reaches the primary through "a published port" | New field `workload.write_port` (required), `state_port` (optional) | The runner cannot know the port otherwise; Sections 1 and 5 updated |
| Results record final counts | Also `initial_applied` | Makes the F4 "first read is empty" check visible in the file; Sections 5 to 7 updated |
| `Run.phase` stored in the lock file; `Sample` records | Phase appears only in the log lines; samples are kept in memory (since Assignment 6) and summarised in the results file as `sample_count` and `applied_decreased`, not stored one by one | Phase is not needed for any test; the decreasing-count check of Section 6 is now implemented, with reason `applied_decreased` in rule V1 (Assignment 6) |
| Runner prints the images it will use | Printed on the first log line | Matches (M1) |
| Exit codes 0, 2 to 7, 130, 1 | As in Section 5, plus 8 for an invalid run | Added with rule V1; T4 to T12 check 2, 3, 4, 5, 6, 7, 8, 130 |
| Primary and replicas keep state in memory | The primary keeps its log on its named volume | Makes the leftover-data requirement (F4) testable: an old volume now changes `initial_applied` (T10, T13); Sections 6 and 8 updated |
| Results: status, measures | Also `valid`, `invalid_reasons`, `test_hooks`; new status `invalid` | Rule V1 (Section 2); Sections 5 to 7 updated |

**Run instructions and CI.** [README.md](README.md) gives requirements, the command, expected output, exit codes and recovery. The check that CI runs is [ci/check.sh](ci/check.sh): the unit tests, T7, T11, T4, T8, and a shortened T1 of one default run. The run with a changed duration was taken out of the CI script after the hosted failure below and still runs in the full T1. The script is run on a hosted Linux runner by [.github/workflows/ci.yml](.github/workflows/ci.yml).

- **Local check (final revision `0.1+3c1da482`).** `sh ci/check.sh` finished with exit 0: 31 unit tests OK and 20 of 20 checks passed ([log](evidence/ci/ci_final_run.log)). The Assignment 5 run, revision `0.1+c5e04296`, is kept in [ci_local_run.log](evidence/ci/ci_local_run.log). A local run is not a hosted result.
- **Hosted check (Linux): one check failed.** The same script ran on GitHub Actions (`ubuntu-latest`) on revision `0.1+c5e04296`: 27 unit tests OK, **19 of 20 checks passed**. The failed check is `catch up <= 1 s` in T1 run 2 (`duration_seconds: 5`); that run still exited 0 and left nothing behind. Everything else passed, including T7 (9 checks), T11, T4, T8, T1 run 1 and the start-order check F1.
- **What is known about the failure.** The hosted runner was slower than my laptop: a T1 run took 56 s of wall time against 38 s on macOS, and T4 took 27 s against 9 s. The log does not print the measured catch-up value, so I do not know by how much 1 s was exceeded, and I have not found the cause. My untested guess is that a shared runner makes the 0.1 s polling and the `docker exec` reads slower. Log excerpt, warning lines omitted: [ci_hosted_run_excerpt.log](evidence/ci/ci_hosted_run_excerpt.log). The commit identifier is on the Actions run page and is supplied through the course channel.
- **What it means.** This is the first Linux data point for A2, and a negative one for Q1- and Q2-style timing on slower machines. The final revision has run only locally; a new hosted run has not been recorded yet.
- **Change made afterwards.** I removed the duration-5 run from the CI script (`T1_SKIP_DURATION=1` in [ci/check.sh](ci/check.sh)). The script now has 19 checks and passed 19 of 19 locally ([log](evidence/ci/ci_local_run_without_duration5.log)). F5 is still tested by the full T1, so this narrows what CI covers; it does not explain F-2.

**Finals demo build (proposed deliverable, built for the recording):** [finals/src/](finals/src/) holds a runnable copy of the prototype (runner, lab, tests, CI script, `requirements.txt`) and [demo.py](finals/src/demo.py), a driver that prints the lab file (input), runs the runner (actions) and prints each expected value next to the observed one (outcome). The recording goes to `finals/video/finals-demo.mp4`. The demo shows the same core workflow as Section 7 and nothing beyond it.

## 10 Testing and verification

Expected results for T1 to T7 were written in Assignment 4, before the runner existed (T3 (a) now uses three trials); T8 to T13 were added in Assignment 5, with their expected results written into the test code before the first run of each. The runner existed in Assignment 5 (revision `0.1+c5e04296`), and the observations are in *Actual results* below. Tolerances for T1 are the Q1 targets.

| Test and requirement | Setup and procedure | Expected result | Status and evidence |
|---|---|---|---|
| **T1 normal operation** (F1, F2, F3, F4, F5, Q1, Q2) | Fresh state; `runner run labs/replicated-kv/lab.yaml` (5 writes per second, 30 s, cut at 10 s for 10 s) with the replicas listed first in the Compose file. Repeat 10 times in a row. Then change only `duration_seconds` to 5 and run once | Every run exits 0 with `status: ok`. `cut_start_s` within 10 ± 1 s; cut length (`cut_end_s - cut_start_s`) within 10 ± 0.5 s; `writes_during_cut` 45 to 55; `missing_on_replica` 45 to 55; `catch_up_seconds` at most 1 s; `final_agreement` true. The log shows the primary healthy before any replica starts. Each run takes under 3 minutes (expected about 40 s). After each run, `docker ps -a`, `docker network ls` and `docker volume ls` show no lab objects. With `duration_seconds: 5` the cut length is 5 ± 0.5 s | Run: passed; [evidence](evidence/tests/T1/) |
| **T2 correctness rule C1** (C1, F2) | Run the lab 12 times with the cut at different scheduled moments (`start_after_seconds` 3, 6, 9, 12, each three times; total 30 s). Compare `final_applied` of all three nodes and the sampled `applied` of each node. Checker sensitivity: in one extra run, `docker stop replica2` during the workload | In the 12 runs, `final_agreement` is true and all three final counts are equal, for each cut moment; the sampled count of each node never decreases. In the extra run the file reports `final_agreement: false` and `final_applied.replica2` is `null` or lower than the primary's, so the check does detect a violation | Run: passed for all 12 runs and the sensitivity run; the "sampled count never decreases" part passed in the Assignment 6 re-run (below); [evidence](evidence/tests/T2/), [re-run](evidence/final/T2/) |
| **T3 adverse scenario A2: runner killed during the cut** (F4, A2) | (a) Start a run; send Ctrl-C 3 s into the cut; repeat 3 times, each followed by a normal run. (b) Start a run; when the log shows the cut has started, `kill -9` the runner; record `docker network inspect` and `docker ps` (replica1 should show as disconnected), then run the command again unchanged | (a) Exit 130 in each trial; a results file with `status: interrupted` exists and parses; no container, network or volume remains; no lock file; the following normal run is valid. (b) After the kill: no results file for that run, replica1 not on the network, lock file present with a dead pid. The second run prints that it replaced a stale lock, ends `status: ok`, `final_agreement` true, its first read of every node shows no values from the killed run (applied 0 before the workload), and afterwards no lab objects remain | Run: passed; [evidence](evidence/tests/T3/) |
| **T4 adverse scenario A1: service never healthy** (F1, Section 5 error table) | Compose file whose replica1 health check always fails; `ready_seconds: 10` | Exit 3 after about 10 s; message names `replica1`; results `status: not_ready`, measures `null`, reason in `notes`; no `network disconnect` command was issued (checked in the runner's log); no lab objects remain | Run: passed; [evidence](evidence/tests/T4/) |
| **T5 adverse scenario A3: Docker command fails** (Section 5 error table) | A stand-in `docker` program first on `PATH` that passes everything through except `network connect`, which it fails the first 3 times | Exit 5; `status: fault_error`; three reconnect attempts logged; the runner then removes everything; results file parses | Run: passed; [evidence](evidence/tests/T5/) |
| **T6 adverse scenario A4: results directory unwritable** | `--results-dir` pointing to a read-only folder | Exit 7; JSON printed to standard error; no partial file in the folder; no lab objects remain | Run: passed; [evidence](evidence/tests/T6/) |
| **T7 input and misuse checks** (Section 2 unsuccessful example, M1, M2) | A set of lab files: each required field missing in turn; `failure.target` unknown or a primary; `start + duration + 5 > total`; Compose files with each setting M1 rejects; a hand-made container carrying the project label `lab-replicated-kv` before the first run | Each bad file is rejected with exit 2 naming the field or line, before any container starts (checked by `docker ps` before and after). The pre-existing project is refused with exit 6 and its container is untouched | Run: passed; [evidence](evidence/tests/T7/) |
| **T8 late cut** (V1) | Default lab with the test option `--test-cut-delay 3` (the cut command is issued 3 s late) | Exit 8; `status: invalid`, `valid: false`, reasons exactly `[timing_out_of_tolerance]`; cut start about 13 s; measures still recorded; nothing left over | Run: passed; [evidence](evidence/tests/T8/) |
| **T9 cut never restored** (V1, C1) | Default lab but `catch_up_seconds: 5`, with `--test-skip-restore` | Exit 8; reasons exactly `[cut_not_restored]`; `final_agreement` false; catch-up and cut end null; the runner reconnects during cleanup; nothing left over | Run: passed; [evidence](evidence/tests/T9/) |
| **T10 leftover data** (F4, V1) | (a) `--test-seed-leftover` leaves an old volume with one log entry before the run. (b) Control: the same with `cleanup.remove_volumes: false` | (a) Exit 0, valid, initial counts all 0, final counts 150 each. (b) Exit 8, reasons exactly `[not_clean_start]`, primary initial count 1 | Run: passed; [evidence](evidence/tests/T10/) |
| **T11 Docker unavailable** (Section 5 error table) | `DOCKER_HOST` set to a socket that does not exist | Exit 4; the message names docker; no results file, no lock; nothing created | Run: passed; [evidence](evidence/tests/T11/) |
| **T12 two runs at once** (Section 7 overlap 1) | A second run of the same lab started during the first run's workload | Second exits 6 naming the lock and writes nothing; first ends exit 0, valid, nothing left over | Run: passed; [evidence](evidence/tests/T12/) |
| **T13 why `down -v`** (F4) | Write 3 entries, plain `docker compose down`, `up`, read the primary's count; 3 trials | Count is 3 in 3 of 3 trials (old data survives a plain `down`); `down -v` leaves nothing | Run: passed; [evidence](evidence/tests/T13/) |

**Baseline and comparison question:** *Does the runner give more similar results across runs, and always start the lab correctly, than the scripted manual procedure it replaces?* The baseline is approach 1 as I performed it in the experiment of Section 1: services started in a fixed order by a script with no readiness wait (or with one), the cut typed at an arbitrary moment (modelled by a random delay of 0 to 5 s), no cleanup between runs except removing the containers. The raw baseline data exist ([results.csv](evidence/experiment/results.csv), corrected in Assignment 4). The comparison uses the same quantities for baseline and runner: the share of runs in which every node started, the spread (largest minus smallest) of cut length, writes during the cut, missing values and catch-up, and the share of run pairs meeting the Q1 conditions (target at least 90%).

**Workload and environment:** 5 writes per second for 30 s (150 values) from one writer; one cut of replica1 for 10 s starting at 10 s; three containers of `python:3.12-alpine` running [node.py](evidence/experiment/node.py); one laptop (macOS, Docker Desktop 29.2.1, Compose 5.0.2) for T1 to T13; the Q1 cross-system check needs a second laptop with another operating system, or a Linux CI runner (Section 9). Before every run the lab is removed with `down -v`; runs are one after another, never overlapping.

**Measurements:**

| Quantity | Unit and resolution | How measured | Population |
|---|---|---|---|
| Cut start and length | seconds, about 0.1 s | Runner's monotonic clock, stamped when each Docker command returns | Every run that reached the cut |
| `writes_during_cut` | count of acknowledged writes | Acknowledgement time inside the cut window | Same |
| `missing_on_replica` | count | `applied(primary) - applied(target)` read just before reconnect | Same |
| `catch_up_seconds` | seconds, about 0.1 s polling plus a read cost of 0.05 to 0.15 s | From the connect command returning until the target's applied count is at least `primary_at_reconnect` | Runs where the target was running; `null` otherwise |
| `final_agreement` | true or false | Final `applied` of all nodes equal and none missing | Every run; an unsuccessful run counts as not agreeing |
| Run time (Q2) | seconds | Wall time from command start to exit | Every run |

Unsuccessful runs (any status other than `ok`) are counted and reported, not dropped; the spread of a quantity is computed over successful runs and the number of unsuccessful ones is stated next to it.

**Actual results (Assignment 5).** All runs below are on one machine (macOS, Docker Desktop 29.2.1, Compose 5.0.2, `python:3.12-alpine`), runner revision `0.1+c5e04296`, one run at a time. Console records: [integration_full.log](evidence/tests/integration_full.log) (all tests) and [integration_T2_full.log](evidence/tests/integration_T2_full.log) (T2, 12 runs); each test's raw files (runner log, results JSON) are in the linked folder. Expected results for T1 to T7 are those of the table above; for T8 to T13 they are the checks written into [tests/integration.py](tests/integration.py) before the first run of each.

| Test | Setup as run | Expected | Observed | Evidence |
|---|---|---|---|---|
| **T1 normal** (F1 to F5, V1, Q1, Q2) | Default lab, 10 consecutive runs, then 1 run with only `duration_seconds: 5` | Exit 0; valid; cut start within 10 ± 1 s; cut length 10 ± 0.5 s; writes during cut 45 to 55; missing 45 to 55; catch-up at most 1 s; agreement; clean start; no leftovers; under 3 minutes | **11 of 11 runs exit 0, valid, every tolerance met.** Cut start 10.13 to 10.17 s; cut length 10.13 to 10.19 s; writes during cut 51 to 51; missing at reconnect 50 to 52; catch-up 0.08 to 0.36 s; all three nodes equal at the end; every run's initial counts 0; no containers, networks or volumes after any run. Wall time 37.7 to 38.5 s; `up --wait` 3.5 to 3.6 s. Docker events show the primary healthy before either replica started. The `duration_seconds: 5` run, with no code change, cut for 5.17 s (F5) | [T1/](evidence/tests/T1/) |
| **T2 correctness** (C1) | Cut at 3, 6, 9 and 12 s, three runs each (12 runs); one sensitivity run with `docker stop replica2` during the workload | Agreement and equal counts in all 12; the check reports a violation when a node is lost | 12 of 12 runs valid with all nodes equal at the end (150 each), at every cut position. Sensitivity run: `final_applied.replica2` null, `final_agreement` false, so the check can fail. The "sampled count never decreases" part of the expectation was not checked on this revision, because the samples were not kept; see the Assignment 6 re-run below | [T2/](evidence/tests/T2/) |
| **T3 adverse A2** (F4), selected | (a) Ctrl-C 3 s into the cut, 3 trials, each followed by a normal run. (b) `kill -9` 3 s into the cut, inspect, run again | As in the table | (a) 3 of 3 trials: exit 130, `status: interrupted`, `valid: false`, reasons ["interrupted"], nothing left over, no lock; the next run valid in 3 of 3. (b) **State after the kill:** on the lab network only primary-1, replica2-1 (replica1 cut off), 3 containers, 1 network, 1 volume, lock file present with a dead pid, no results file. **Second run:** printed "stale lock ... replacing it", exit 0, `status: "ok"`, initial counts [0, 0, 0], agreement true, nothing left over afterwards | [T3/](evidence/tests/T3/) (`b_state_after_kill.json`, logs) |
| **T4 adverse A1** | Replica health check made to fail; `ready_seconds: 10` | Exit 3, `not_ready`, no cut, clean | Exit 3 after 9 s wall time, `status: not_ready`, note "replica1 not healthy after 10 s", no `CUT:` line, nothing left over | [T4/](evidence/tests/T4/) |
| **T5 adverse A3** | `docker` stand-in that fails `network connect` three times | Exit 5, `fault_error`, cleanup | Exit 5, `status: fault_error`, three "connect attempt failed" lines, nothing left over | [T5/](evidence/tests/T5/) |
| **T6 adverse A4** | Read-only results directory | Exit 7, JSON on stderr, cleanup | Exit 7, JSON on stderr, directory still empty, nothing left over | [T6/](evidence/tests/T6/) |
| **T7 inputs and misuse** | 8 bad lab or Compose files; a foreign container carrying the project label | Exit 2 before any container starts; exit 6 and container untouched | 8 of 8 rejected with exit 2 naming the field or setting, container list unchanged; foreign container: exit 6, still running | [T7/](evidence/tests/T7/) (`rejections.txt`, `m2.txt`) |
| **T8 late cut** (V1) | `--test-cut-delay 3` | Exit 8, `invalid`, reason `timing_out_of_tolerance` only, cut start about 13 s, measures still taken | Exit 8, status `"invalid"`, reasons ["timing_out_of_tolerance"], cut start 13.16 s, missing 51, agreement true, nothing left over | [T8/](evidence/tests/T8/) |
| **T9 cut never restored** (V1, C1) | `--test-skip-restore`, `catch_up_seconds: 5` | Exit 8, reason `cut_not_restored`, agreement false, catch-up null, cleanup reconnects | Exit 8, status `"invalid"`, reasons ["cut_not_restored"], `final_agreement` false, catch-up null, cut end null, final counts {"primary": 150, "replica1": 51, "replica2": 150}; nothing left over | [T9/](evidence/tests/T9/) |
| **T10 leftover data** (F4) | `--test-seed-leftover`: an old volume with one entry exists before the run. (b) Control: same with `remove_volumes: false` | (a) Exit 0, valid, initial counts 0, final counts 150. (b) Exit 8, `not_clean_start`, primary initial count 1 | (a) Exit 0, valid true, initial {"primary": 0, "replica1": 0, "replica2": 0}, final {"primary": 150, "replica1": 150, "replica2": 150}. (b) Exit 8, reasons ["not_clean_start"], initial {"primary": 1, "replica1": 1, "replica2": 1} | [T10/](evidence/tests/T10/) |
| **T11 Docker unavailable** | `DOCKER_HOST` points to a socket that does not exist | Exit 4, nothing created, no lock | Exit 4 with the message "docker (or docker compose) is not running"; no results file, no lock, nothing created | [T11/](evidence/tests/T11/) |
| **T12 two runs at once** | Second run started during the first run's workload | Second exits 6 naming the lock; first ends valid | Second exit 6 naming `.runner.lock`, no results written; first run exit 0, valid, nothing left over | [T12/](evidence/tests/T12/) |
| **T13 why `down -v`** | 3 entries written, plain `down`, `up`; 3 trials | Entries still there in 3 of 3 | Applied count after restart: 3, 3, 3 (of 3 written); `down -v` leaves nothing | [T13/](evidence/tests/T13/) |
| **Unit tests** | `python3 -m unittest discover tests` | All pass | 27 of 27 pass on `0.1+c5e04296` (loader and safety checks, node rules and restart, validity rule); 31 of 31 on `0.1+3c1da482` with the decreasing-count rule | [evidence/ci/ci_local_run.log](evidence/ci/ci_local_run.log), [evidence/ci/ci_final_run.log](evidence/ci/ci_final_run.log) |

Check counts (Assignment 5, revision `0.1+c5e04296`): 61 of 61 checks passed in the full integration pass (T7, T11, T4, T5, T6, T8 to T10, T12, T13, T3, T2 with 4 runs, T1); T2 with 12 runs: 13 of 13 checks passed.

**Assignment 6 re-run (revision `0.1+3c1da482`, after adding the decreasing-count check).** The same full pass was repeated on the same laptop and software, with every expected result unchanged; raw output is in [evidence/final/](evidence/final/) ([integration_full.log](evidence/final/integration_full.log)). Result: **69 of 69 checks passed** (T2 now runs all 12 cut positions in the one pass, hence more checks than the 61 above), and `sh ci/check.sh` finished with exit 0 and 20 of 20 checks ([ci_final_run.log](evidence/ci/ci_final_run.log)). Selected observations: T1, 11 of 11 runs exit 0 and valid, cut start 10.13 to 10.16 s, 10-second cuts 10.2 s long (the 5-second run 5.19 s), catch-up 0.09 to 0.38 s, wall time 38 s each, nothing left over; T2, all cut positions valid and agreeing, cut start 3.14 to 12.16 s. In the 33 results files that recorded samples, `applied_decreased` was empty every time, so the new rule raised no false alarm; each run keeps 6 to 21 reads. The rule itself was exercised only by 4 unit tests with made-up samples: the lab cannot be made to lose a count between the reads that are sampled (reads start at the cut's end), so live detection of a real decrease is **not demonstrated**.

**Failures and corrections, stated honestly:**

- **F-1 (runner defect, found by the first end-to-end run).** On revision `0.1+6aa565e8` replica1 never caught up after the cut: it stayed at 51 applied while the primary reached 150, `catch_up_seconds` was null, `final_agreement` false, and the runner reported `status: error` (its own check rejected "ok with a null measure") and still cleaned up. Cause, reproduced separately: `docker network connect` without `--alias` drops the Compose service-name alias, so the primary could not resolve `replica1`. Fix: record aliases before the disconnect and reconnect with them. Evidence: [first_end_to_end_run_alias_bug.md](evidence/tests/failures/first_end_to_end_run_alias_bug.md) and the raw result. This run is not part of the runs reported here. The Assignment 3 feasibility experiment missed it because it only tested that replica1 could reach the primary, not the reverse. A person typing the plain `docker network connect` command would hit the same problem, which the hand-run baseline procedure asks them to record.
- **Resolved in Assignment 6.** The Section 6 rule "a decreasing applied count is a violation" is implemented (`decreasing()`, reason `applied_decreased`, 4 unit tests) and the full pass shows no false alarms. Its limit: it sees only reads from the cut's end onward, and a real decrease was not produced, so only the rule, not the live detection, was exercised.
- **F-2 (hosted run, Linux, not yet diagnosed).** The check `catch up <= 1 s` failed for the `duration_seconds: 5` run of T1 on the first hosted run (Section 9); the same check passed on my laptop in every run. Open possibilities: slower polling on a shared runner, or a real difference in how Linux reconnects. The duration-5 run has been removed from CI for now (Section 9), so the hosted check will not exercise this case. Plan: print the measured values, repeat the duration-5 run on a hosted runner outside the required check, then decide whether the limit, the polling or the runner needs to change.
- **Not done (supported limitation, plan below).** The hand-run baseline has not been run; nothing ran on another laptop or by anyone but me, and the one hosted CI run (Linux) failed a check (F-2).

**Correction plan (status after Assignment 6).** (1) Decreasing-count check: done. (2) The first hosted CI result exists (Linux, Assignment 5 revision, 19 of 20, F-2); diagnose it, repeat the hosted run on the final revision, and record the commit identifier. (3) Run the hand baseline (3 to 5 runs, about 10 minutes each) and ask one other person to follow the README: not done. (4) If the Linux or second-laptop runs show a cut length or reconnect time outside the Q1 tolerance, use the Toxiproxy fallback described in Decision 2.

**Benchmark and baseline (Assignment 5).** *Question:* are runs of the runner more similar to each other, and more often started correctly, than runs of the scripted manual procedure it replaces (the Section 3 baseline, approach 1)? *Method:* 20 consecutive default runs by [scripts/benchmark.py](scripts/benchmark.py), each timed from outside with a monotonic clock around the whole `runner run` process (so startup and cleanup are included); every run is kept ([runs.csv](evidence/benchmark/runs.csv), [logs](evidence/benchmark/logs/), [results](evidence/benchmark/results/), [environment](evidence/benchmark/environment.txt), [summary.txt](evidence/benchmark/summary.txt)). The baseline is the 12 runs of the scripted experiment of Section 1 ([results.csv](evidence/experiment/results.csv)), compared with [analyze.py](evidence/benchmark/analyze.py) ([comparison.md](evidence/benchmark/comparison.md)). Quantities and units are those of the Measurements table above; "pair meets Q1" applies the five Q1 conditions to two runs. *Baseline meaning:* a script that starts containers and cuts the link with the same Docker command, but with the start order and the cut moment not controlled: in 8 runs the primary was started first and the intended cut at 4 s was delayed by a random 0 to 5 s (my model of a student typing the command), and in 4 runs replicas started before the primary.

| Quantity | Runner (20 runs) | Baseline, primary first (8 runs) |
|---|---|---|
| Runs where all nodes started and the run was valid | 20 of 20 | 8 of 8 (and 0 of 4 when replicas started first) |
| Cut start, s (intended: runner 10, baseline 4) | 10.10 to 10.20 | 4.0 to 8.8 |
| Cut length, s (requested 10) | 10.13 to 10.20 | 10.2 to 10.3 |
| Writes during the cut | 51 (all 20 runs) | 49 to 50 |
| Missing on replica1 at reconnect | 50 to 52 | 49 to 50 |
| Catch-up, s (to the count held at reconnect) | 0.09 to 0.37 | 0.1 to 0.4 |
| Run pairs meeting all Q1 conditions | 190 of 190 | 10 of 28; 10 of 66 counting the four failed starts |
| Wall time per run | 37.6 to 38.4 s (median 37.8 s) | not recorded |
| Runs that left containers, networks or volumes | 0 of 20 | not checked |

**Environment and workload.** Same laptop and Docker for both. Runner: 5 writes per second for 30 s, cut at 10 s for 10 s. Baseline: 5 writes per second for 20 s, intended cut at 4 s for 10 s. The baseline script is shorter, so absolute times differ; cut length, rate and counting method are the same.

**Unsuccessful outcomes.** 0 of 20 runner runs. The earlier failed first run (F-1) used an older revision and is reported above, not counted here. In the baseline, the four runs with replicas first ended with no replica running.

**Hand-operated baseline: not run.** The procedure ([procedure.md](evidence/baseline/procedure.md)), the writer script and an empty results table ([manual-runs.csv](evidence/baseline/manual-runs.csv)) are ready. No hand-run numbers exist, and none are claimed.

**What this establishes.** On this laptop the runner starts the lab correctly every time and holds the cut within 0.2 s of its schedule, which is why all 190 pairs meet Q1. The scripted baseline pairs fail Q1 mainly because the cut moment varied (4 to 8.8 s against 4 s) and, when replicas started first, because nothing was running. Q2 (under 3 minutes) is met with a large margin: 37.6 to 38.4 s (median 37.8 s) against 180 s.

**What it does not establish.**

1. The runner does not make the measured quantities less noisy: catch-up spread is 0.28 s against 0.30 s in the baseline, within the same 0.1 s polling resolution.
2. The baseline's 0 to 5 s delay is my assumption, not a measurement of a person, so the pair share is illustrative of that assumption; a hand-run baseline is still needed.
3. All runs are on one laptop with my own lab code, so nothing here shows that two different laptops produce comparable results, which is what Q1 is for.
4. Catch-up of 0.1 to 0.4 s is only a few polling steps and could hide smaller differences.

**Limits and next test:** Nothing here ran on student code, by a person operating the lab by hand, by anyone but me or on another operating system; the only hosted CI run (Linux) failed one check (F-2). The sample lab counts entries instead of storing values on the replicas, so C1 is checked as equal counts under the in-order apply rule. The scripted baseline's cut delay is an assumption. Next tests: the hand-run baseline, a repeat of the hosted CI run (Linux) after diagnosing F-2, a README reproduction by another person, and the Q1 comparison with a second laptop (Semester II).

## 11 Operation maintenance and future work

**Startup and diagnosis:** *Prerequisites:* Docker with Compose running, Python 3.10 or later, `python3 -m pip install pyyaml`, port 18080 free. *Run:* `python3 runner/runner.py run labs/replicated-kv/lab.yaml --results-dir results`; it prints a timestamped log (about 38 s) and writes `results/replicated-kv-<run_id>.json`. *Reading the outcome:* exit 0 and `"status": "ok"` is a good run; otherwise the exit code and `status` name the class of problem (Section 5 error table) and `notes` gives the reason. A run is not comparable (Q1) if `cut_end_s - cut_start_s` is outside 10 ± 0.5 s or `cut_start_s` is more than 1 s from 10, which indicates a busy or sleeping laptop. A line "stale lock ... replacing it" means an earlier run was killed; it is handled automatically. `valid: false` with `invalid_reasons` names the cause: `timing_out_of_tolerance` (busy or sleeping laptop), `cut_not_restored` (see Recovery), `not_clean_start` (leftover volume from an earlier run with `remove_volumes: false`), `applied_decreased` (a node lost data; look at `final_applied`). Exit code 8 accompanies all four. Prototype demo: `python3 finals/src/demo.py` runs the same command and prints expected against observed values.

**Recovery:** *Normal recovery:* run the same command again; it replaces a stale lock, removes leftovers with `down -v` and starts empty (tested in T3b). *By hand if that fails:* `docker compose -p lab-replicated-kv down -v`; delete `labs/replicated-kv/.runner.lock` only if the pid inside it is not running (`ps -p <pid>`); the file `labs/replicated-kv/.runner-owned-lab-replicated-kv` is the marker that lets the runner clean this project and must not be deleted while leftovers exist, or the runner will refuse with exit 6. *Preserved state:* results files of earlier runs are never modified; an abruptly killed run leaves no results file. *Verification:* `docker ps -a`, `docker network ls` and `docker volume ls` show no `lab-replicated-kv` objects, and the next run's `initial_applied` is 0 for every node.

**One future change:** Adding a second failure type, "delay" (for example 500 ms added to the target's traffic), through Toxiproxy. *Components:* the fault injector gets a second implementation and the loader a new allowed `failure.type`. *Interfaces:* new required fields for that type (`delay_ms`) in `lab.yaml`; the services must be pointed at the proxy in the Compose file (Decision 2 consequence). *Data:* `CutRecord` becomes a more general `FaultRecord`; results gain `fault_type`, and `missing_on_replica` is still meaningful but `catch_up_seconds` needs a new definition for delay. *Tests:* T1 and T2 repeated per failure type; T7 gains rejected combinations. The network cut stays unchanged, so existing lab files keep working.

**Update and rollback:** Image tags in the Compose file are pinned (for example `python:3.12-alpine`, not `latest`) and the results file records the Docker, Compose and runner versions, so a surprising run can be compared with an earlier one. The runner is a single Python file and the project lives in a Git repository (the hosted CI run came from it), so rolling back means checking out the previous commit. A lab that stops working after a Docker update is identified by the recorded version and rerun on the earlier Docker Desktop release if that is available; otherwise the lab is marked unsupported for that version rather than changed.

**Responsible design:** *People:* students must be able to run and read the tool without special skill, so the output is one file and an exit code, and error messages name the field or service. *Data:* results files contain no names or accounts; nothing is sent over the network except the image downloads Docker itself performs. *Access and safety:* the runner has the power of the student's Docker user, so a lab from someone else could harm the laptop; M1 limits the known dangerous settings, and the instructor remains the source of labs. *Reuse:* the lab file plus Compose file is the unit shared between instructors; its format is documented by the required-field table in Section 5. *Resources:* each run uses three small containers for under a minute and removes them, which respects a laptop with 8 GB of memory (constraint); long-lived leftovers, the usual cost of manual labs, are removed on every run.

| Risk | Early sign | Response or fallback |
|---|---|---|
| `docker network disconnect` or reconnect behaves differently on Windows or Linux (A2); one such difference (lost alias) already occurred on macOS | Cut length outside 10 ± 0.5 s, or a node that does not catch up after reconnect, on a second system | Run T1 on a Linux CI runner first (free): done once, 19 of 20, catch-up limit missed in the 5-second run (F-2); if a system differs, document it as unsupported or use the Toxiproxy fallback |
| Polling is too coarse for catch-up times of 0.1 to 0.4 s (observed in the runner: 0.10 to 0.36 s) | Catch-up values cluster at multiples of the polling interval, or repeated reads of one state disagree | Poll faster, or have the lab node log the time at which it applied each entry and read that log after the run |
| Students without Python or PyYAML cannot run the tool | Setting up a fresh laptop takes more than about 10 minutes | Provide the runner as a container image run with the Docker socket mounted (with the security cost noted), or a single file with PyYAML vendored |
| The problem is not felt by real students (A3, A4 unchecked) | A TA or two students report that they see no such differences | Reframe the evaluation toward the instructor's need (reproducible grading-free comparison) or ask the course staff which lab matters most |
| Scope grows past six weeks | Loader, environment manager and fault injector not working end to end by the end of week 2 of implementation | Drop the stretch items; keep one lab file and one failure type |
| Timing noise on loaded laptops makes Q1 unattainable | Fewer than 90% of run pairs meet Q1 on one laptop | Widen tolerances after reviewing measured spread, and say so in the results |

| Semester II milestone | Dependency | Completion evidence | Essential or optional |
|---|---|---|---|
| Diagnose F-2 and get a stable hosted Linux result (month 1) | The first hosted run exists (19 of 20); print measured values and upload results files from CI | Several consecutive hosted runs of `ci/check.sh` on the final revision, green, or the difference from macOS explained and the limit revised; each recorded with its commit identifier | Essential |
| Runner runs T1 on macOS, Linux and Windows | Hosted CI result; a Windows machine | Q1 spread table for three systems: at least 90% of run pairs meet Q1 | Essential |
| Student/TA validation of the problem (A3, A4) and README reproduction | A lab and runner that students can run | Notes from two or three students or a TA, and one person who reaches a valid run from the README alone, linked from Section 12 | Essential |
| Hand-run baseline | `evidence/baseline/procedure.md` | 3 to 5 hand runs added to Section 10 with their Q1 pair share | Essential |
| Repeated-trial mode | Runner with stable results format (done: `valid`, `invalid_reasons`) | One command producing a table of N runs, with invalid runs counted | Essential |
| Second failure type (delay or stop container) | Decision 2 revisit; Toxiproxy | Fault injector test T2 per type | Optional |
| Second lab file proving reuse of the format | Stable `lab.yaml` | A second lab runs with no runner code change (F5) | Optional |
| Instructor comparison output | Repeated trials | A summary file comparing runs | Optional |

## 12 Revision history and references

### Feedback received and incorporated

No new feedback was recorded for Assignments 2 to 4. The rows below are the earlier feedback, my own corrections, and their current status.

| Feedback source and date | Feedback or issue | Response and revised section | Status and remaining action |
|---|---|---|---|
| Tanvir Islam, on Assignment 1 | Central claim (setup differences change results) is not supported; Labtainers is about security labs and NSF shows only funding; own test showed only that Compose does not wait for readiness. | Ran the lab 12 times varying start order and cut moment; results in a table with limits ([Section 1 Evidence](#1-problem-research-and-scope), [results.csv](evidence/experiment/results.csv)). Labtainers and NSF are now described as general or funding evidence only. | Partial (Assignment 5: start-order result still holds; runner behaves the same way on one laptop), and weaker than reported: in Assignment 4 I found that the cut-moment result was a measurement error and withdrew it (Section 1); the start-order result stands, on one laptop with my own code. Still to do: ask students or a TA, run on a second operating system. |
| Tanvir Islam | Ask a few students or a TA about their experience. | Added as assumptions A3 and A4 with the check named ([Section 2](#2-requirements-and-system-specification)). | Deferred: still not done; only I have run the tool. README reproduction by another person is on the correction plan (Section 10); a Semester II milestone (Section 11). |
| Tanvir Islam | Define "comparable results" (for example catch-up within X seconds). | Requirement Q1 with five measurable conditions and a 90% target; thresholds explained from the experiment ([Section 2](#2-requirements-and-system-specification)). | Addressed as proposed targets. `catch_up_seconds` is now defined (Section 5) and the Q1 thresholds were re-derived from the corrected data (Section 2). Revise after cross-system runs. |
| Tanvir Islam | Name the cut mechanism and its limits across operating systems. | Chose `docker network disconnect/connect`; limits and the Toxiproxy fallback stated ([Section 1](#1-problem-research-and-scope), approach 5 in [Section 3](#3-alternatives-and-selected-solution)). | Addressed; the selection is now Decision 2 and Section 9 gives timing evidence on macOS. Windows and Linux still untested. |
| Own correction (Assignment 4) | The catch-up times in Assignment 2 were timed after the writer stopped, which produced a spurious fivefold effect of the cut moment. | Corrected script and results ([Section 1](#1-problem-research-and-scope), files kept as `*_assignment2_original`); Q1 and its rationale revised ([Section 2](#2-requirements-and-system-specification)); `catch_up_seconds` defined ([Section 5](#5-component-design-and-interfaces)); Section 3 evidence cell updated. | Addressed. |
| Own correction (Assignment 6) | Section 6 required that a decreasing applied count be treated as data loss, but the runner did not check it (gap carried since Assignment 5). | Implemented `decreasing()` and the reason `applied_decreased`; Sections 6, 9 and 10 updated; the full pass repeated. | Addressed, with a stated limit: only reads from the cut's end are sampled, and a real decrease was not produced. |
| Own correction (Assignment 5) | The first end-to-end run failed: reconnecting dropped the container's network alias (F-1). | Fixed in the runner; the failure is documented with evidence ([Section 10](#10-testing-and-verification)); design sections reconciled ([Section 9](#9-implementation-and-feasibility)). | Addressed. |
| Tanvir Islam | Scope of a general YAML runner plus a working first lab is large; say what is minimum and which YAML fields are required. | Minimum and stretch lists, and required fields marked in the YAML sketch ([Section 1](#1-problem-research-and-scope)). | Addressed; required fields now follow Decision 1 (images and health checks moved to the Compose file). |

### Revision history

| Revision date | Change to my design | Reason and evidence |
|---|---|---|
|  | Added the decreasing-count check (`applied_decreased`, `sample_count`) to the runner and rule V1; 4 unit tests; repeated the full test pass and the CI script (69 of 69, and 20 of 20 for the CI script, now 19 of 19 without the duration-5 run); added the first-hosted-CI, README-reproduction and hand-baseline milestones and invalid-reason diagnosis to Section 11; added `finals/src/` with `demo.py`; reconciled Sections 6, 9, 10 and 12 | Assignment 6; evidence in [evidence/final](evidence/final/) and [ci_final_run.log](evidence/ci/ci_final_run.log) |
|  | First draft of Section 1; scope generalized from a single lab to a YAML-driven runner | Make the platform reusable for other labs; see Section 1 |
|  | Added Sections 2 and 3 (draft); added experiment evidence, cut mechanism, minimum scope and required YAML fields to Section 1 | Assignment 2 and Tanvir Islam's feedback; see the feedback table above |
|  | Selected approach 5 with two decision records (Section 3); added architecture (Section 4, Figure 2), component table and `run_lab` contract (Section 5), minimal path and feasibility experiment (Section 9); linked requirements to design; moved image and health fields from `lab.yaml` to the Compose file | Assignment 3; feasibility results in [results.csv](evidence/feasibility/results.csv) |
|  | Built the runner, lab files, README, unit tests and integration tests T1 to T13 and a CI script (Section 9); added validity rule V1 with exit 8 and test-only options, and a persistent primary log (Sections 2 and 5 to 8); ran the tests, a 20-run benchmark against the scripted baseline, and recorded failure F-1 (Section 10); prepared the hand-baseline kit; refined Section 11 | Assignment 5; evidence in [evidence/tests](evidence/tests/), [evidence/benchmark](evidence/benchmark/), [evidence/baseline](evidence/baseline/), [evidence/ci](evidence/ci/) |
|  | Completed Sections 6 to 8 and 10 to 11; refined Section 9 (build order, Linux CI idea); defined `catch_up_seconds` and allowed ranges (Section 5); corrected the Assignment 2 experiment and revised Q1 (Sections 1 and 2) | Assignment 4; corrected data in [results.csv](evidence/experiment/results.csv) |

### Open questions

| Open question | Why it matters | Next action |
|---|---|---|
| Which setup details (readiness, cut timing and length, versions, container resources, leftover data) must be controlled for comparable results? | Too little control leaves results different; too much makes the tool complicated. | Q1 defines comparable. My corrected experiment shows start order matters and cut moment did not (8 runs); test resources, versions and leftover data one at a time next. |
| Do real students see these differences? | My evidence is from my own model on one laptop; the runner has been run only by me. | Ask two or three students or a TA, and ask one person to follow the README (Section 10 correction plan). |
| Does `docker network disconnect` behave the same on Windows and Linux? | It decides whether approach 5 works for every student. | Run `ci/check.sh` on a second operating system. The hosted Linux run is done once: 19 of 20 checks passed, and F-2 (catch-up limit in the 5-second run) is not yet explained. |
| How far do hand-operated runs differ from the runner's? | The scripted baseline's cut delay is my assumption; only a hand-run baseline shows whether a person's timing matters. | Do the 3 to 5 hand runs of [evidence/baseline/procedure.md](evidence/baseline/procedure.md) and add the numbers to Section 10. |
| Is polling every 0.1 s fine enough for catch-up values of 0.1 to 0.4 s? | Q1 allows 1 s, but small values near the polling resolution may be noisy. | Observed in T1: catch-up 0.10 to 0.36 s with 0.1 s polling, so values are only a few polling steps; read apply times from the lab node if Q1 comparisons turn out noisy (Section 11 risk). |
| Is a Python runner with PyYAML acceptable for students? | Q2 and the Docker-only assumption A1 may not cover installing Python. | Check the cost of installing Python and PyYAML on a fresh laptop, or ship the runner in a container. |

**Assistance and reuse:** The runner, lab code, tests, scripts, diagrams and the demo driver were written with an AI coding assistant (Claude) working from this document, and I directed the design and checked behaviour against the tests and runs reported in Section 10. Docker, Docker Compose, PyYAML and the Python standard library are used as documented in the references. The experiment data are from my own runs.

### References

1. Irvine, C. E., Thompson, M. F., McCarrin, M., Khosalim, J. [Labtainers: A Docker-based Framework for Cybersecurity Labs](https://usenix.org/conference/ase17/workshop-program/presentation/irvine). USENIX ASE Workshop, 2017. Supports: environment differences and infrastructure needs make lab exercises hard to share; Docker gives a consistent environment.
2. Docker Docs. [Control startup and shutdown order in Compose](https://docs.docker.com/compose/how-tos/startup-order/). Supports: Compose waits for running, not ready, unless a health check is added.
3. Docker Docs. [docker compose down](https://docs.docker.com/reference/cli/docker/compose/down/). Supports: named volumes survive unless `-v` is given.
4. National Science Foundation. [CyberTraining: Training-based Workforce Development for Advanced Cyberinfrastructure](https://www.nsf.gov/funding/opportunities/training-based-workforce-development-advanced). Supports: funding exists for training materials in advanced computing (does not mention containers or failure labs).
5. Shopify. [Toxiproxy](https://github.com/Shopify/toxiproxy). Supports: a TCP proxy that can cut or delay connections; requires pointing the app at the proxy.
6. Alexei-led. [Pumba](https://github.com/alexei-led/pumba). Supports: Docker chaos tool for stopping containers and adding network faults; documented as Linux-only.
7. Docker Docs. [docker network disconnect](https://docs.docker.com/reference/cli/docker/network/disconnect/) and [docker network connect](https://docs.docker.com/reference/cli/docker/network/connect/). Supports: removing and adding a container's connection to a network (Decision 2); behaviour confirmed by my experiment.
8. Docker Docs. [docker compose up](https://docs.docker.com/reference/cli/docker/compose/up/) and [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/). Supports: `--wait` and `depends_on` with `service_healthy` (Decision 1); behaviour confirmed by the feasibility experiment.

### Supporting media and evidence

- [Workflow figure](assets/workflow.svg): current versus proposed lab workflow (Figure 1).
- [node.py](evidence/experiment/node.py): small replicated log used as the test lab (my own code).
- [run_trials.py](evidence/experiment/run_trials.py): script that ran the 12 trials with `docker network disconnect/connect` (corrected catch-up timing in Assignment 4).
- [Architecture figure](assets/architecture.svg) and [editable Mermaid source](assets/architecture.mmd): Figure 2.
- [compose.yaml](evidence/feasibility/compose.yaml), [lab.yaml](evidence/feasibility/lab.yaml), [feasibility.py](evidence/feasibility/feasibility.py), [check_lab.py](evidence/feasibility/check_lab.py), [results.csv](evidence/feasibility/results.csv): Assignment 3 feasibility experiment (Section 9).
- [results.csv](evidence/experiment/results.csv) and [run.log](evidence/experiment/run.log): raw output of the 12 runs, corrected in Assignment 4; [original Assignment 2 versions](evidence/experiment/results_assignment2_original.csv) kept with [the original script](evidence/experiment/run_trials_assignment2_original.py) and [log](evidence/experiment/run_assignment2_original.log).
- [runner/runner.py](runner/runner.py), [labs/replicated-kv/](labs/replicated-kv/), [README.md](README.md): the prototype (Section 9).
- [tests/](tests/): unit tests and integration tests T1 to T13; raw results in [evidence/tests/](evidence/tests/) and [evidence/benchmark/](evidence/benchmark/) ([scripts/benchmark.py](scripts/benchmark.py)); hand-baseline kit in [evidence/baseline/](evidence/baseline/); CI script [ci/check.sh](ci/check.sh), workflow [.github/workflows/ci.yml](.github/workflows/ci.yml) and local run log [evidence/ci/ci_local_run.log](evidence/ci/ci_local_run.log).
- [evidence/final/](evidence/final/) and [ci_final_run.log](evidence/ci/ci_final_run.log): the Assignment 6 re-run of the full tests and of the CI script; [finals/src/](finals/src/) with [demo.py](finals/src/demo.py): the demo copy of the prototype.
- [Sequence diagram](assets/sequence.svg) and [editable Mermaid source](assets/sequence.mmd): Figure 3 (Section 7).

### Final document check

- [x] Terms and examples make the project understandable to a beginner.
- [x] All twelve sections contain project-specific content.
- [x] Requirements connect to design and tests.
- [x] Architecture, components, data, and algorithms agree.
- [x] Targets and plans are separate from observations.
- [x] Tables, images, pseudocode, references, and evidence links render correctly.
- [x] Images have alternative text, captions, and readable labels.
- [x] Run instructions and evidence support reproduction.
- [x] I am prepared to present my work in the Finals video.
- [x] Remaining work and maintenance needs are explicit.
- [x] Instructional placeholders are removed from the final submission.
