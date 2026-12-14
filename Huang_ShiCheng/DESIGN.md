# Predictive Autoscaling for Resource Usage (CPU and memory)

**Author:** Shi Cheng Huang  
**Course:** CSC 59866  
**Selected project and option:** Build or improve a distributed system tool (option 1) - a predictive autoscaling for Kubernetes on resource usage to improve existing HPA before threshold is breached.   
**Current assignment:** 6     
**Friday commit deadline:** December 14 at 6:30 p.m. New York time  
**Monday presentation:** December 14 at 6:30 p.m. New York time  
**Last updated:** 12/14/26  
**Document status:** ready for review

## Progress note

This week, reconciled all twelve sections of DESIGN.md on MSResource_0.csv (588 training samples, 252 test cycles) using a 1.3 interval safety multiplier, REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6, `try...except` reactive HPA fallback, chronological ordering ($t_{\text{feature}} \le t$), and freshness checks ($\Delta t \le 30.0\text{s}$; $\Delta t \gt 30.0\text{s}$ STALE_DROPPED). Completed Section 11 startup, diagnosis, recovery, future-change analysis, responsible design, and Semester II KWOK milestones. Applied Assignment 3 feedback: Section 4 separates Python modules from the KWOK process/cluster; Section 5 defines the critical operation with 3 CPU lag columns (`cpu_lag_1`–`cpu_lag_3`, `n_features_in_ = 3`), CPU utilization fraction, 1-row example, and `FEATURE_DIMENSION_MISMATCH`; Section 6 names the 3 lag fields; Section 9 makes the feasibility experiment repeatable (100 rows, 1 lag, N = 100, raw durations) and latency-only (scaling quality untested); Section 10 T3 names `FEATURE_DIMENSION_MISMATCH`. KWOK execution and memory series remain Deferred; real container HTTP traffic serving stays Blocked. (12/14/26)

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

**Problem and affected people:** The problem that I am investigating is the reactive autoscaling for resource usage, which means giving computer resources including CPU (central processing unit that processes instructions), memory (which stores active data) only after a threshold is crossed while working on a workload. As a reactive method, the system watches resource usage and only adds resources when CPU or memory crosses a threshold. This is inefficient when many different workloads must be managed, which leads to consequences such as slowing down the process and performance degradation within distributed computing systems.  
### The affected people are:
| Stakeholders | Type | Responsibility/Need | Source link |
|:---|:---|:---|:---|
| Cloud operators, platform engineers, and the organization | Internal | Responsible for the cluster and for allocating resources to avoid SLO violations | https://trepo.tuni.fi/handle/10024/238698#1 |
| Users and clients | External | Access the service and need fast responses without degradation | https://www.jisem-journal.com/index.php/journal/article/view/13473/6334 |

SLO is a target for service performance and a violation occurs when performance fails to meet that target within a given time window.

This problem matters because it costs money and hurts users' experience when workloads receive the wrong amount of resources. The problem occurs under conditions where resource demand changes so quickly that the system is unable to react, especially with unpredictable workloads. When demand for a workload is steady, the reactive method can function properly, but this is not always the case when demand is bursty.

**Current workflow:** To understand why this problem matters, consider a concrete example. A web service normally receives 100 requests per second. At a certain time, the traffic to the web service jumps to 500 requests per second within 30 seconds. The Horizontal Pod Autoscaler (HPA), a Kubernetes (a system for automating deployment and scaling of containerized applications) component that automatically adds or removes application instances when resource usage rises above or falls below a target threshold, checks metrics every 15–30 seconds [1]. Thirty seconds later, it detects CPU above 80% [3], and 15 seconds after that, it starts scaling [1]. Each new instance takes 60–120 seconds to start [1], after which new capacity is available. During the waiting period, existing instances are overloaded and lack resources. Response times increase, and some requests time out.    
- 100-to-500 requests/s burst is the illustrative setting   

![Diagram showing the HPA control loop, where HPA checks metrics every 15–30 seconds, decides whether the threshold is breached, and adds replicas.](assets/workflow.png)     
Figure 1. The HPA control loop checks metrics every 15–30 seconds and adds replicas when the threshold is breached.

### Conditions and difficulty:
- Under normal conditions, reactive autoscaling works when resources are sufficient. 
- It fails when resources are insufficient (under-provisioning), causing slowdowns and timeouts.
- It wastes money when resources are excessive (over-provisioning), even though the service itself continues to function. 

Therefore, the right number of resources is required for service-level objective. 

**Evidence:** 
- Reactive autoscaling is structurally lagging, "the metric-scrape interval (15-30 s), the HPA reconciliation cycle (15-45 s), and pod cold-start time (60-120 s) execute sequentially". This leads to a three-to-five-minute timing period spent waiting to scale resources after the threshold is breached. During this window, it leads to tail-latency degradation (the slowest performance) and service-level objective (SLO) violations. [Documented] This claim is documented by the thesis of Tran, Duy Anh. [1]
- Conventional autoscaling, which is a reactive method, scales workloads based on the resource utilization of CPU and memory, which can lead to a failure to anticipate the burst demand of these workloads. This means that with the reactive method, the resources used for certain workloads cannot handle the burst demand for immediate changes in resources to achieve better performance. [Documented] This claim is documented by the abstract by Karthik Chakravarthy Cheekuri. [2]
- With sudden load spikes, Horizontal Pod Autoscaler will trigger the threshold and wait for the new resource, which can cause cold starts (the delay before a new instance is ready to serve requests), temporary under-provisioning, and frequent SLO violations. The baseline HPA uses "current CPU utilization with different target values such as 80 percent," which is the threshold used in the concrete example in Section 1.[Documented] This claim is documented by the poster by Hyunsu Jeong and others. [3]   
- AROF, a peer-reviewed journal article, states that "Traditional Kubernetes autoscaling struggles with dynamic workloads, causing SLA violations and inefficiency". This shows the reactive problem of autoscaling exists. This article measures SLA (stands for Service Level Agreement, a contractual commitment to a customer) violations, not SLO violations, but the underlying failure is the same with unable to provide service to the user/client. [Documented] This claim is documented by Patel and Makwana [5]

**Six-week contribution:** The baseline CPU trace-replay prototype on MSResource_0.csv (588 training samples and 252 test cycles, Random Forest with a 1.3 interval safety multiplier, `REACTIVE_STARTUP_LAG = 6`, `COOLDOWN_LIMIT = 6`, and `try...except` reactive HPA fallback) is Implemented in simulation; live KWOK cluster execution is Deferred, and real container HTTP traffic serving is Blocked because KWOK simulates Kubernetes API node and pod lifecycles without running real containers. The prototype targets one specific workload: a single CPU-demand series for one microservice from the Alibaba 2021 trace. The forecast horizon is one sampling interval ahead. The prototype predicts CPU demand, and makes a scaling decision to add replicas in the stated capacity model (as 80% target utilization threshold [3]). The success thresholds are that the pipeline produces a forecast and a scaling decision for each interval, and that the forecast can be compared against reactive HPA on the same demand series. 

**Semester II scope:** In semester II, I will add to the complete project in five sequential milestones while enforcing $t_{\text{feature}} \le t$ and freshness filtering ($\Delta t \le 30.0\text{s}$ normal spacing; $\Delta t > 30.0\text{s}$ STALE_DROPPED):
- **Trace inspection (Implemented in simulation / Deferred on KWOK):** Pick a bursty CPU series from MSResource_0.csv and split it into train and test segments.
- **Forecasting (Implemented in simulation / Deferred on KWOK):** Train a Random Forest model for point and interval forecasts (1.3 multiplier) one step ahead (horizon=60s).
- **Allocation simulation (Implemented in simulation / Deferred on KWOK):** Apply the 80% utilization threshold [3] and startup/cooldown timing (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6; 60–120s cold-start reference [1]) to pick replica counts.
- **Policy comparison (Implemented in simulation / Deferred on KWOK):** Compare point and interval forecast policies against reactive HPA on the same demand series.
- **KWOK cluster application (Deferred):** Run these steps on a KWOK control-loop and scaling setup on Kubernetes using MSResource_0.csv trace records and simulated pod state.     
These five milestones will then be repeated on the memory demand series for the same microservice (Deferred).  

The project reports three core evaluation measurements:
- **SLO Violation Count:** The discrete frequency of operational cycles where actual workload demand exceeds active provisioned capacity. 
- **Resource Shortfall (Magnitude and Duration):**
    - **Capacity Shortfall (Magnitude):** The total volume of missing resource units (CPU/memory) when actual demand exceeds active provisioned capacity during spike.
    - **Shortfall Duration (Time below modeled required capacity):** The cumulative duration during which the actual demand exceeds active provisioned capacity. Since this project is trace-replay simulation tracking resource supply and demand rather than simulating new request-level queuing latency, shortfall duration is reported as a proxy for SLO violations.  
- **Allocated resource-time:** The total compute capacity used, subject to a proposed limit of no more than 10% additional resource cost compared with the point prediction policy.  

**Expected operator improvement:** Compared with reactive HPA, an operator using the proactive policy should observe substantially less time below modeled required capacity (fewer proxy SLO violations) during the sudden spikes, alongside a lower overall SLO violation count, while staying within the 10% resource-time limit.

**Exclusions:** I will not build a production-ready system, modify the Kubernetes control plane, address GPU scheduling, train deep learning models, or consider I/O.

## 2 Requirements and system specification

| ID | Required behavior and conditions | Acceptance check | Design and test reference |
|---|---|---|---|
| F1 | Predict future CPU and memory demand to scale resources before the 80% utilization threshold [3] is crossed, using a forecast horizon of t + 60 seconds (one sampling interval ahead). | Given a trace where demand rises above the 80% threshold, verify that the system outputs a forecast for t + 60 seconds and initiates scaling before breach. | Test T1 (normal operation) |
| F2 | Support two decision policies: scale on the point prediction (single number), and scale on the prediction interval (the upper bound of the range, using the 1.3 interval safety multiplier), with `try...except` fallback to reactive HPA. | Both policies will be run on the same trace (alongside reactive HPA) and produce scaling decisions that can be compared. | Test T1 (normal operation) includes policy comparison; Test T3 (adverse scenario) — validates try...except fallback to reactive HPA |
| F3 | Measure for each policy: discrete SLO violation count (frequency), capacity shortfall magnitude (total numerical volume of missing resource units), shortfall duration (cumulative time steps below required capacity, reported as proxy SLO violations), and allocated resource-time cost. | Reports total discrete under-provisioning breaches, missing resource volume (demand - capacity), cumulative violating time steps, and total resource-seconds (number of replica * seconds used) for reactive HPA and both forecast policies on the same workload. | Test T1 (normal operation) includes measurement |
| F4 | Reject stale metric data that is older than 30 seconds ($\Delta t \gt 30.0\text{s}$, flagged as STALE_DROPPED) and accept normal spacing ($\Delta t \le 30.0\text{s}$). | A sample with a timestamp older than 30 seconds from current time t is explicitly rejected (STALE_DROPPED), and the system waits for fresh data. | Test T4 (stale data) |
| C1 | Use only data from before the prediction time t to prevent data leakage ($t_{\text{feature}} \le t$). | Assert that training uses a strict chronological split (588 training samples and 252 test cycles on the baseline `MSResource_0.csv` CPU run; exact counts may vary for other microservices or the memory series) and test inference accesses no future timestamps. Test T2 injects a future-dated sample requiring immediate rejection. | Test T2 (correctness rule) |
| Q1 | Reduce discrete SLO violation counts, capacity shortfall magnitude and shortfall duration (proxy SLO violations) compared to reactive HPA while keeping interval policy within 10% of the point policy. | **Definition:** An SLO violation occurs whenever actual demand exceeds active allocated capacity, and proxy version —shortfall duration— is the time step (cycle) that the system remains in an under-provisioned state. **Target:** Achieve at least 20% fewer violating time steps (proxy SLO violations), violations count (frequency), and shortfall magnitude than the reactive baseline, with no more than 10% additional resource-seconds for the interval policy; for the point policy, the target is >0% reduction. Workload: Alibaba 2021 trace (MSResource_0.csv, baseline CPU run; other microservices or memory series are Deferred and may have different sample counts) | Test T1 (normal operation) with Q1 target in Section 10 Actual results (compare reactive HPA, point, and interval). |

**Inputs and outputs:**
- Ordinary example: At time t, the system receives fresh CPU and memory usage samples (within 30 seconds of t). It predicts demand for t + 60 seconds using only samples that are $\le t$. If predicted demand exceeds the 80% utilization thresholds [3], it outputs a decision to scale up replicas (applying REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6).
- Unsuccessful example: The system receives a metric sample that is older than 30 seconds ($\Delta t \gt 30.0\text{s}$, STALE_DROPPED) or contains a future timestamp ($t_{\text{feature}} > t$), or encounters an inference error, it immediately rejects invalid data or falls back via `try...except` to reactive HPA rather than making a decision on stale or leaked information.

**Assumptions:**
| Assumptions | How to check it |
|---|---|
| KWOK simulates Kubernetes API node and pod lifecycles on a laptop without real containers (Implemented for CPU simulation / Deferred on KWOK; live container HTTP traffic serving is Blocked) | Verify KWOK node/pod objects reconcile in the simulated cluster setup while confirming live container HTTP traffic serving stays Blocked |
| Prediction will reduce SLO violation counts, shortfall magnitude and shortfall duration (proxy SLO violations) compared with reactive HPA | Compare deficit volumes and shortfall durations on the same trace (MSResource_0.csv, baseline CPU run is Implemented in simulation; KWOK and memory series are Deferred) |
| The Alibaba 2021 trace represents bursty workloads | Check the trace's workload description and chronological train/test split (588 training / 252 test cycles on the baseline CPU series; other series may differ) |
| The simulator reproduces the 60-120 second pod cold-start time [1] via simulated startup/cooldown timing (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6) to act like real Kubernetes | Run one test scaling event and time it across simulation cycles and KWOK pod readiness transitions |

**Constraints:** 
- Time: One student with two semesters to work on. 
- Tools: Python, scikit-learn, Random Forest model (1.3 interval safety multiplier), KWOK. No production cluster (real); live container HTTP traffic serving is Blocked.
- Data: Alibaba 2021 trace. No live cluster data.
- Resources: The simulator runs on a laptop, which is not a cloud platform.

## 3 Alternatives and selected solution

| Approach and source| Useful behavior | Limitation | Evidence or assumption |
|---|---|---|---|
| Simple baseline: Reactive HPA [1] | Built into Kubernetes, works for steady workloads | Scales only after the 80% threshold is crossed, resulting in a large capacity shortfall magnitude and 3-to-5 minutes shortfall duration (proxy SLO violation); modeled with REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6 in simulation. | https://trepo.tuni.fi/handle/10024/238698#1 |
| Proposed RF Point Policy | Anticipates demand 60 seconds ahead using single-value point forecast to trigger proactive scaling. | May still incur minor shortfall magnitude during extreme variance spikes; newly added replicas still incur startup lag (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6) and falls back to reactive HPA via `try...except` on error. | Evaluated locally on Alibaba 2021 trace (MSResource_0.csv, 588 training samples and 252 test cycles; KWOK and memory Deferred) | 
| Proposed RF Interval Policy | Uses the upper prediction interval (1.3 interval safety multiplier) as a safety buffer to cover the 60-120 seconds pod cold-start lag (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6). | Higher allocated resource-time cost, bounded by the proposed $\le 10%$ extra resource-second ceiling; falls back to reactive HPA via `try...except` on error. | Evaluated locally on Alibaba 2021 trace (MSResource_0.csv, 588 training samples and 252 test cycles; KWOK and memory Deferred) |
| Kairos operator [4] | Predicts future CPU and memory usage and adjusts resource allocation, using AI, before demand arrives. Allows multiple scaling modes, avoids conflicts with other Kubernetes autoscaling tools. | Needs an external AI service; relies on historical patterns; does not report shortfall magnitude or duration. | https://operatorhub.io/operator/kairos-operator |
| AROF (Adaptive Resource Optimization Framework) [5] | Combines hybrid classification (clustering and tagging) and multi-horizon LSTM forecasting with cost optimization. It uses multi-horizon forecasting, which produces predictions over multiple future time horizons. | Complex model; LSTM increases training cost; long-term predictions are uncertain. Reports SLA violations rather than resource-level capacity shortfall magnitude and duration. | https://www.tandfonline.com/doi/full/10.1080/17445760.2025.2605532?scroll=top&needAccess=true |

LSTM stands for Long Short-Term Memory, a type of neural network that learns patterns in sequences over time.   
SLA stands for Service Level Agreement, a contractual commitment to a customer.

### Comparison Table
| Approach | F1 | F2 | F3 | F4 | Q1 |
|---|---|---|---|---|---|
| Simple baseline: Reactive HPA | No | No | Partial (provides raw metrics, not shortfall magnitude, duration, or cost) | No | Reference baseline (0% reduction) |
| Proposed RF Point Policy | Yes | Yes (point value, with `try...except` fallback) | Yes (SLO violation counts, shortfall magnitude, proxy SLO violation, and cost) | Yes | Target: > 0% reduction in both shortfall magnitude and duration |
| Proposed RF Interval Policy | Yes | Yes (interval bound with 1.3 multiplier and `try...except` fallback) | Yes (SLO violation counts, shortfall magnitude, proxy SLO violation, and cost) | Yes | Target: $\ge 20\%$ reduction in both shortfall magnitude and duration; with at most 10% additional resource cost. |
| Kairos operator | Yes | No (focuses on multiple modes) | No (reports cost estimation without shortfall metrics) | Not documented | Not measured |
| AROF (Adaptive Resource Optimization Framework) | Yes | No (focuses on cost optimization) | No (reports SLA, not proxy SLO) | Not documented | Not measured |

**Requirement key:**
- **F1:** Forecast before threshold breach (t + 60 seconds horizon)
- **F2:** Two decision policies (point vs. interval)
- **F3:** Measure SLO violation counts, capacity shortfall magnitude, shortfall duration and cost
- **F4:** Reject stale data ($\Delta t > 30.0\text{s}$, flagged as STALE_DROPPED)
- **Q1:** Reduce capacity shortfall magnitude, shortfall duration compared with reactive HPA

**Choice and reason:** I choose the Random Forest point and interval policies because they meet the requirements and fit my project constraint better than reactive HPA, Kairos, and AROF.
- Meet all requirements: Random Forest can forecast demand 60 seconds ahead (F1), provide both single-point and interval ranges (using a 1.3 interval safety multiplier, F2), track shortfall and resource costs (F3), and filter out stale data ($\Delta t > 30.0\text{s}$ STALE_DROPPED, F4). The training data set can be used on chronological split ($t_{\text{feature}} \le t$; 588 training samples and 252 test cycles on the MSResource_0.csv CPU baseline) to prevent data leakage for Random Forest model (C1). The interval policy acts as a safety buffer to hit Q1 goal, reducing proxy SLO violations and SLO violation counts by at least 20% while keeping extra resource costs under 10%.
- Fit the constraints: Unlike AROF's complex neural network or Kairos's dependence on cloud AI service, Random Forest trains quickly on a local, standard laptop and works with the KWOK simulator without needing a real production cloud platform (KWOK cluster runs and memory series are Deferred, and live container HTTP traffic serving is Blocked).

### Decision 1

**Context and requirement:** To have a machine learning model that can forecast CPU and memory demand 60 seconds ahead (F1) and provide both point and interval predictions (F2) while running locally on a standard laptop.    
**Options:** Kairos operator (cloud AI), AROF (LSTM neural network), and Random Forest regressor.   
**Decision and reason:** I select Random Forest regressor. It effectively captures non-linear Alibaba workload patterns without requiring heavy cloud infrastructure or complex neural network tuning, while supporting interval scaling via a 1.3 safety multiplier and `try...except` reactive HPA fallback.  
**Consequences:**
- Benefits: Low resource needed, robust to outliers, and straightforward interval scaling using the 1.3 safety multiplier.
- Costs/Limitations: Tree-based models cannot extrapolate trends outside the numerical range seen during training.      

**Status and revisit condition:** Accepted (Implemented in CPU simulation; KWOK and memory Deferred), it would change if the trace required deep sequential memory like LSTM.   

### Decision 2

**Context and requirement:** To measure if proactive scaling works (F3, Q1) in a local trace simulation where live request latency isn't available.     
**Options:** Live P95 latency (duration), simple binary failure counts (SLO violation count), or resource-level metrics (SLO violation count, shortfall magnitude, shortfall duration/proxy SLO violations, and resource-time cost).    
**Decision and reason:** I select resource-level metrics because the simulation tracks supply and demand. SLO violation count measures failure frequency, shortfall magnitude measures deficit size, duration measures proxy SLO violations, and cost limits over-provisioning.    
**Consequences:**
- Benefits: Measure user-facing reliability (duration) and capacity shortfall (magnitude) without over-provisioning.
- Costs/Limitations: These are simulated approximations rather than a live production network of servers; live container HTTP traffic serving is Blocked in KWOK.

**Status and revisit condition:** Proposed (Implemented for CPU simulation; KWOK and memory Deferred), it would change when moving to a live cluster environment.

## 4 Architectural design

**Boundary and outside participants:**
- System boundary: Local Python/Colab simulation on MSResource_0.csv (588 train, 252 test cycles) comparing reactive HPA against Random Forest point and 1.3 interval policies (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6, try...except reactive HPA fallback, $t_{\text{feature}} \le t$, $\Delta t \le 30.0\text{s}$ vs. $\Delta t \gt 30.0\text{s}$ STALE_DROPPED). CPU trace-replay is Implemented; KWOK cluster runs and memory demand are Deferred; real container HTTP traffic serving is Blocked. 
- Outside participants: Remote Alibaba (open source software) hosting the 2021 microservice trace logs (MSResource_0.csv).

**Main parts and messages:**    
![Diagram showing the architectural design with the main parts and arrow between them with the flow](assets/architecture.png)     
Figure 2. Architecture in two blocks. Python modules (in-process, Colab): Alibaba Trace → Feature Extraction → Baseline (reactive HPA) / Random Forest → Policy control → Point & Interval policy → Metrics Evaluator. KWOK process/cluster (external): KWOK Simulator (60–120s cold start [1]). Feature Extraction feeds actual demand to Metrics Evaluator and lag features to Random Forest; Baseline, Point, and Interval policies send replica-scaling calls to KWOK Simulator; KWOK Simulator returns pod lifecycle state (capacity) to Metrics Evaluator. In the implemented simulation this boundary is a mock; on KWOK (Deferred) it is the Kubernetes API.  
- The Python modules run in-process in Colab; KWOK Simulator is a separate external process. Feature Extraction sends actual demand to Metrics Evaluator and features to Random Forest; Baseline, Point, and Interval policies send replica-scaling calls down across the boundary into KWOK Simulator; KWOK Simulator sends pod lifecycle state (capacity) back up to Metrics Evaluator, which compares demand against capacity.

**Python modules (in-process, Colab runtime):**
- Alibaba Trace: Raw historical logs (MSResource_0.csv; CPU Implemented in simulation, 588 train and 252 test cycles; memory Deferred).
    - Arrow from Alibaba Trace to Feature Extraction: raw resource used records (CPU and memory) into the processing pipeline (CPU Implemented; memory Deferred).
- Feature Extraction: Sliding window processor that extracts **3 CPU lag columns** (`cpu_lag_1`–`cpu_lag_3`) while enforcing chronological ordering ($t_{\text{feature}} \le t$). Maintains temporary in-memory buffers during execution.
    - Arrow to Baseline: current utilization metrics straight to the reactive path.
    - Arrow to Metrics Evaluator: **actual demand** (for shortfall = demand − capacity).
    - Arrow to Random Forest: rejects stale data ($\Delta t \gt 30.0\text{s}$, STALE_DROPPED), otherwise ($\Delta t \le 30.0\text{s}$) feeds historical feature vectors (**features**) into the ML model.
- Baseline (reactive HPA): Standard threshold-based autoscaling to react to resource usage when the threshold is crossed, using REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6 in simulation.
    - Arrow to KWOK Simulator: Sends reactive scaling actions (Implemented for CPU trace-replay; KWOK Deferred).
- Random Forest (t + 60s horizon): Predicts demand 60 seconds ahead and keeps model weights in memory.
    - Arrow to Policy control: Passes point prediction and interval forecast (1.3 interval safety multiplier), with `try...except` fallback to reactive HPA on error or invalid data.
- Policy control: Decision engine that evaluates forecasts and routes scaling actions to either the Point policy or Interval policy, falling back to reactive HPA via `try...except` if needed.
    - Arrows to Point policy & Interval policy: Sends forecast outputs to each policy.
- Point policy: Scales from the single-point prediction; added replicas still incur REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6.
- Interval policy: Scales from the upper bound (1.3 safety multiplier) to buffer sudden load spikes, also subject to REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6.
    - Arrows to KWOK Simulator: Sends proactive scaling actions (Implemented for CPU trace-replay; KWOK Deferred).
- Metrics Evaluator: Computes SLO violation count, capacity shortfall magnitude, shortfall duration (proxy SLO violations), and allocated resource-time cost across policies.

**KWOK process/cluster (external):**
- KWOK Simulator (60–120s cold start [1]): Simulates pod provisioning delays and active cluster capacity in memory using REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6 (Implemented for CPU trace-replay; KWOK cluster execution Deferred; live container HTTP traffic serving Blocked). Receives replica-scaling calls from Baseline / Point policy / Interval policy and returns pod lifecycle state (capacity) to Metrics Evaluator.   

**Where parts run:**
- Shared Execution Environment: Local Python/Colab runtime executes the Implemented CPU trace-replay simulation; KWOK cluster execution and memory demand are Deferred, and real container HTTP traffic serving is Blocked.
- Dependencies: Relies on CPU threads and memory, along with Python computing libraries (scikit-learn, pandas, numpy) and the KWOK binary/control loop (Deferred).

**What I build reuse or simulate:** In the Implemented CPU trace-replay simulation on MSResource_0.csv (588 train, 252 test cycles), I model real-world pod cold-start provision delays (60-120s [1]; REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6) to evaluate and compare reactive and proactive autoscaling policies using Alibaba 2021 trace data; KWOK cluster runs and memory demand are Deferred, and real container HTTP traffic serving is Blocked.

## 5 Component design and interfaces

| Component | Responsibility | Input | Output or state change |
|---|---|---|---|
| Feature Extractor | Parse raw trace logs (MSResource_0.csv; 588 train and 252 test cycles for baseline CPU; memory Deferred), compute lag features while enforcing chronological order ($t_{\text{feature}} \le t$), and enforces the data freshness guard ($\Delta t \le 30.0\text{s}$). | Raw CSV trace files (pd.DataFrame) and current timestamp (float) | Validated feature vector array (np.ndarray); updates in-memory sliding window buffer state. |
| Predictive Model (Random Forest) | Processes lag features to forecast resource demand 60 seconds ahead (t + 60s) with a 1.3 interval safety multiplier. | Feature vector array (np.ndarray) and horizon (int) | Point forecast and upper-bound interval (using 1.3 multiplier), (Tuple[float, float]) |
| Policy Controller | Evaluates metrics or model forecasts to compute target pod replica counts across reactive and proactive modes, applying REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6 with try...except fallback to reactive HPA. | Demand metrics (float), current replica (int), mode (str) | Target replica count (int); updates active replica state. |
| KWOK Simulator | Models Kubernetes cluster capacity and pod cold-start provisioned delays (60-120s [1]; REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6 in simulation; CPU trace-replay Implemented, KWOK cluster execution Deferred, live container HTTP traffic serving Blocked). | Target replicas (int) and timestamp (int). | Updated cluster inventory state (ClusterState); output pod status timelines. |
| Metrics Evaluator | Evaluates capacity shortfall magnitude and duration (proxy SLO violation), discrete SLO violation counts, and resource utilization cost | Simulation history logs ( List[ClusterState] ) | Summary evaluation dictionary ( Dict[str, float] ); writes performance logs to disk.|

**Critical operation:** predict_resource_demand - Executes inference using the RandomForestRegressor to generate future resource demand estimates ($\hat{y}_{t+60}$) for proactive autoscaling, which meet the system's requirement on the 60-second forecast prediction (F1).

**Input:** 
- **features:**  2D NumPy array (`np.ndarray`) of **3 lag columns** (`cpu_lag_1`, `cpu_lag_2`, `cpu_lag_3` — CPU demand at t−30s, t−60s, t−90s), **unit: CPU utilization fraction** (the MSResource_0.csv unit; not requests/second). (CPU Implemented; memory Deferred with the same amount of columns).
    - Allowed values: Non-NaN floats sampled at or before time t ($t_{\text{feature}} \le t$).
    - Caller identity: PolicyController (or the main simulation loop).
    - Example (1 sample, 3 lag features): `np.array([[0.40, 0.42, 0.45]])`
    - **Validation result:** a feature array with the wrong number of columns (e.g., missing a lag column) raises `ValueError` from `.predict()` — named result `FEATURE_DIMENSION_MISMATCH` — and the caller routes to the reactive HPA fallback for that cycle (Test T3).
- **horizon:** Integer (int), representing prediction time offset.
    - Allowed value: Fixed at 60 seconds.
    - Caller identity: Passed along by the PolicyController, or the main simulation loop when it invokes the predict_resource_demand function.
    - Example: 60   

**Output:** 
- Fields & meanings: Return a tuple containing point_forecast (expected resource utilization) and upper_bound_forecast (upper confidence interval using the 1.3 interval safety multiplier to prevent under-provisioning).
- Example: (0.58, 0.65) 
- **Units and horizon:** input and output are in CPU utilization fraction; the forecast is for **t + 60s** (one sampling interval ahead), in the same unit. (CPU Implemented; memory Deferred).

**State Change:** Stateless inference operation. State remains read-only, which cannot modify the state. 

**Errors:** 
- Condition 1 (Stale data): Handled at the boundary by the preceding FeatureExtractor checking the data timestamp against the 30-second freshness threshold ($\Delta t \le 30.0\text{s}$) and raises a StaleMetricException if outdated.
    - Caller action: The main simulation loop catches StaleMetricException via `try...except`, halts the proactive path and defaults to the reactive HPA baseline for that time. 
- Condition 2 (Dimension mismatch): If the input feature array does not have the trained model's 3 lag columns, a `ValueError` is raised — named result `FEATURE_DIMENSION_MISMATCH`.
    - Caller action: Catch `ValueError` via `try...except`, log the features mismatch, and safely fall back to the reactive baseline for the current simulation (Test T3).

**Successful example:** 
- Call: predict_resource_demand(features=np.array([[0.40, 0.42, 0.45]]), horizon=60)
- Result: Returns (0.50, 0.57) successfully within ~3.94 ms.

**Unsuccessful example:**
- Call: Input array with an incorrect column count (e.g., `np.array([[0.40, 0.42]])` — missing `cpu_lag_3`).
- Result:Raises `ValueError` (**`FEATURE_DIMENSION_MISMATCH`**), triggering the simulation fallback handler to the reactive HPA baseline for that cycle.

**Repeated or overlapping calls:** Thread-safe stateless execution, without modifying the state. Multiple calls with the same input will safely get identical, deterministic result without race condition.

## 6 Data structure design

| Record or structure | Fields and example values | Relationships and rules | Persistence |
|---|---|---|---|
| TraceRecord | timestamp: 270.0 (seconds) <br> ms_id: "ms_service_a" <br> instance_cpu_usage: 0.131 <br> instance_memory_usage: 0.421 (Deferred) <br> cpu_lag_1: 0.144 <br> cpu_lag_2: 0.139 <br> cpu_lag_3: 0.131 <br> memory_lag_1: 0.415 (Deferred with 2 more lag columns) <br> status: "COMMITTED" | Relationship: Must satisfy Guardrail F4 ($\Delta t \le 30.0\text{s}$). `cpu_lag_1`–`cpu_lag_3` capture the previous three CPU usage samples (the 3 lag features the RandomForestRegressor consumes; `n_features_in_ = 3`; MSResource_0.csv, 588 train / 252 test cycles, Implemented). `memory_lag_1` (Deferred) captures the immediate previous memory usage. Status tagged COMMITTED, STALE_DROPPED, or REJECTED. <br> Uniqueness rule: UNIQUE(ms_id, timestamp) prevents duplicate metric ingestion. | Since this is a volatile memory cache, it will not survive after restart. |
| SlidingWindowBuffer | window_id: "win_01" <br> ms_id: "ms_service_a" <br> records: [TraceRecord_1, ...] <br> max_size: 100 | Relationship: Maintains rolling history for feature extraction (lag_1, $t_{\text{feature}} \le t$); time gaps exceeding 30.0 seconds ($\Delta t \gt 30.0\text{s}$, STALE_DROPPED) trigger a session break and reset the history. <br> Uniqueness rule: UNIQUE(ms_id, window_id) | Clear on restart, and requires a brief warm-up phase. |
| ScalingDecision | decision_id: "dec_992" <br> ms_id: "ms_service_a" <br> action: "SCALE_UP" <br> target_replicas: 4 <br> timestamp: 270.0 (seconds) | Relationship: Triggered by model inference evaluations (point or 1.3 interval safety multiplier, with `try...except` reactive HPA fallback) from the valid TraceRecord windows, applying REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6 in simulation (KWOK cluster runs Deferred; live container HTTP traffic serving Blocked); action tagged as SCALE_UP, SCALE_DOWN or NO_OP. <br> Uniqueness rule: UNIQUE(decision_id) prevents duplicate replica commands. | The state change will survive after restart with the target number of replicas and action as the persistent storage (in simulation logs; KWOK cluster persistence Deferred). | 

**Ownership:**
- **Data ingestion service:** Authoritative owner of the TraceRecord stream, responsible for parsing raw Alibaba trace chunks (MSResource_0.csv; CPU Implemented, memory Deferred), enforcing validations in chronological order and fresh data, and routing clean records. 
- **Autoscaling controller:** Authoritative owner of the SlidingWindowBuffer state and ScalingDecision audit logs, responsible for computing cpu_lag_1–cpu_lag_3 and memory_lag_1 (Deferred), executing machine learning inference (1.3 interval safety multiplier, with `try...except` reactive HPA fallback), and activating replicas adjustments (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6 in simulation).

**Invalid combinations:**
- REJECTED: Fails structural schema validation (missing fields and invalid data type), which are dropped immediately after detection (with try...except fallback to reactive HPA when needed).
- STALE_DROPPED: Violated Guardrail F4 (with $\Delta t > 30.0\text{s}$), excluded from sliding windows.

**Retention and deletion:** 
- **Transient Data (TraceRecord & SlidingWindowBuffer):**
    - How long it is needed: Kept only in temporary memory for immediate feature calculations (such as cpu_lag_1 with $t_{\text{feature}} \le t$).
    - What deletion changes: It will clear the short-term memory, and require a brief warm-up phase to gather fresh data before model inference resumes.
- **Audit Logs (ScalingDecision):**
    - How long it is needed: Kept long-term in an external state store (or simulation log output) to maintain a permanent history of past scaling actions. 
    - What deletion changes: It will remove the historical tracking and audit trails, but no impact toward live model inference. 


## 7 Algorithm design and execution

```text
predict_resource_demand(features, horizon=60)
    if horizon != 60:
        raise ValueError("Horizon must be fixed at 60 seconds to satisfy requirement F1.")
    if features is None or not isinstance(features, np.ndarray):
        raise TypeError("Features input must be a valid 2D NumPy ndarray.")
    
    try:
        point_forecast = random_forest_model.predict(features)[0]
        
        tree_predictions = np.array([tree.predict(features)[0] for tree in random_forest_model.estimators_])
        upper_bound_forecast = point_forecast + (1.3 * np.std(tree_predictions))
        
        return (float(point_forecast), float(upper_bound_forecast))
        
    except ValueError as e:
        raise ValueError(f"Feature dimension mismatch during inference: {e}")
```

![Diagram showing the flow of the predict_resource_demand in sequence of normal case to predict successfully](assets/sequence_diagram_normal.png)     
Figure 3. The sequence diagram for normal case

**Normal sequence:** Numbered steps or an explained sequence diagram.
1. **Input Validation:** The calling policy controller passes the historical sliding-window lag feature array (np.ndarray) and horizon=60 into the predict_resource_demand function (MSResource_0.csv, 588 train and 252 test cycles for baseline CPU Implemented; memory and KWOK Deferred; live container HTTP traffic serving Blocked).
2. **Horizon & Type Verification:** The function checks that the input is a valid 2D NumPy array and the horizon parameter equals 60 seconds to satisfy the requirement F1.
3. **Model Inference Execution:** The pre-trained RandomForestRegressor evaluates the feature vector statelessly, producing the point forecast ($\hat{y}_{t+60}$). 
4. **Confidence Interval Calculation:** The function computes the upper-bound forecast using ensemble tree variance across estimators scaled by the 1.3 interval safety multiplier `(1.3 * np.std(tree_predictions))` to prevent under-provisioning. 
5. **Successful Return:** The function successfully returns the final forecast tuple (point_forecast, upper_bound_forecast).

![Diagram showing the flow of the predict_resource_demand in sequence of interrupted case due to shape of features mismatch, and fall back to reactive HPA baseline](assets/sequence_diagram_interrupted.png)     
Figure 4. The sequence diagram for unsuccessful (interrupted) case

**Interrupted sequence:** 
- Failure point: A ValueError occurs if the shape or dimensions of the input feature array do not match the feature dimension expected by the pre-trained RandomForestRegressor model. 
- Surviving state: Since predict_resource_demand is stateless and read-only function, no internal system states, memory caches, or data buffers are modified or corrupted during execution.
- Recovery: When the function raises a ValueError, the calling simulation loop or policy controller catches the exception via `try...except`, logs the feature mismatch, and safely falls back to reactive HPA baseline (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6 in simulation) for the current execution cycle.

**Overlapping activity:** A conflicting execution occurs when multiple parallel worker threads or controller tasks call predict_resource_demand simultaneously using overlapping or identical feature arrays. Since the operation is fully stateless and read-only, no mechanism (such as synchronization locks) is required, safely yielding identical, deterministic results across all threads.

**Resource estimate:** A small justified estimate of ~3.94 ms execution time per inference call with minimal CPU and memory overhead. This lightweight footprint proves that predict_resource_demand can run continuously at every ingestion interval without introducing latency bottlenecks into the autoscaling control loop.

## 8 Failures and security

| Scenario | State that may survive | Expected behavior | Planned check |
|---|---|---|---|
| Telemetry Stream Interruption (Stale Data) | Historical records in the SlidingWindowBuffer until session expiration. | Drop stale records (STALE_DROPPED), trigger a session reset; accept $\Delta t \le 30.0\text{s}$ and enforce $t_{\text{feature}} \le t$ and fall back via `try...except` to the reactive HPA baseline (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6 in simulation). | Timestamp validation against Guardrail F4 ($\Delta t > 30.0\text{s}$ vs. $\Delta t \le 30.0\text{s}$). |
| Feature Dimension Mismatch (Inference Failure) | Immutable pre-trained RandomForestRegressor model weights and current window buffers. | Catch the `ValueError` (`FEATURE_DIMENSION_MISMATCH`) via `try...except`, log the dimension mismatch, and safely fall back to the reactive HPA baseline (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6 in simulation) for the current execution cycle. | Array shape verification against model feature requirements before .predict(). |
| External State Store Outage (Audit Log Failure) | In-memory SlidingWindowBuffer and volatile runtime memory (for CPU trace-replay on MSResource_0.csv, 588 train and 252 test cycles; KWOK cluster runs and memory demand Deferred). | Log persistence failure (loss of connection to the database or log target), temporarily skip audit logging, and maintain the live simulation scaling loop without crashing the system. | Database connection timeout and health-check wrapper around persist_decision(). |

- Database Connection Timeout: Sets a strict time limit to cut the connection, ensuring the application does not hang indefinitely waiting to reach an offline database.
- Health-Check Wrapper (persist_decision()): Verifies whether the database is online and reachable before attempting to write audit data.

**Selected adverse case for the prototype:** The case is Feature Dimension Mismatch during Model Inference on the MSResource_0.csv CPU baseline (588 train and 252 test cycles; Implemented), where predict_resource_demand fails rather than producing a valid forecast, proving that an unexpected feature shape will not crash the control loop and will reliably fall back via try...except to a safe reactive HPA baseline (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6).

**Excluded conditions and consequences:** The excluded conditions are physical server hardware failures, hypervisor-level crashes, and cloud provider region-wide network blackouts, as they require infrastructure-level multi-region failover outside the application control scope. 

| Possible misuse and affected asset | Response | Remaining limitation and check |
|---|---|---|
| **Metric Spoofing / Telemetry Flooding** <br> (Injecting fake or manipulated metric payloads into the pipeline.) <br> Affected asset: TraceRecord stream & SlidingWindowBuffer | Enforce strict structural schema validation, reject malformed payloads (returning REJECTED status), and apply Guardrail F4 freshness checks to filter out manipulated data with timestamps. | Valid-looking spoofed metric values that fall within normal numerical ranges cannot be automatically distinguished from legitimate load without deep application-level tracing. |
| **High-Frequency Inference Spamming** <br> (Flooding the prediction endpoint with rapid requests to trigger a Denial-of-Service.) <br> Affected asset: predict_resource_demand compute worker | Implement API gateway rate-limiting and thread-level queue throttling to protect inference workers from resource exhaustion. | Legitimate microservices scaling concurrently under extreme load might experience minor request queueing delays during traffic spikes. |


## 9 Implementation and feasibility

**Minimal path:** 
- Data ingestion: Load a 1-hour slice of the Alibaba 2021 microservice trace logs (MSResource_0.csv; 588 training samples and 252 test cycles for the baseline CPU run; memory demand and KWOK cluster execution are Deferred, and real container HTTP traffic serving is Blocked).
- Feature extraction: Implement the sliding-window lag feature generator producing 3 CPU lag columns (cpu_lag_1–3) while enforcing chronological order ($t_{\text{feature}} \le t$) from C1, and the 30-second freshness validation guard($\Delta t \le 30.0\text{s}$ normal spacing; $\Delta t \gt 30.0\text{s}$ STALE_DROPPED) from F4. 
- Baseline and Model setup: Implement the reactive HPA baseline and compare it with a trained, lightweight local RandomForestRegressor (with a 1.3 interval safety multiplier and try...except reactive HPA fallback in the full simulation).
- Simulation loop: Run a short execution check on a held-out sample (X_new), with full tick-loop metric reporting, policy switching, and startup/cooldown lag evaluated in the simulation comparison.

**Feasibility experiment (inference latency only):**
- **Question:** Can a local Random Forest return one forecast in under 10 ms on this trace slice?
- **Saved for repetition (experiment settings, separate from the full simulation):** exact trace slice (MSResource_0.csv, 100 CPU rows), lag count = 1 (`lag_1` only), experiment model settings (`RandomForestRegressor(n_estimators=10, random_state=42)`, actual values saved in the run log), N = 100 repetitions, raw durations.
- **Result:** mean ≈ 3.94 ms per call; memory < 0.1 MB.
- **Does not measure:** scaling quality (SLO violations, shortfall, cost) — that is tested in Section 10 (T1–T4).

**Current implementation:** 
- Implemented: 
    - Sliding-window lag feature generator ($\Delta t \le 30.0\text{s}$ freshness guard, $t_{\text{feature}} \le t$ chronological check) producing 3 CPU lag columns (cpu_lag_1–3, n_features_in_ = 3) on MSResource_0.csv (588 training samples and 252 test cycles for the baseline CPU run).
    - Multi-instance session splitting with per-instance lag fallbacks
    - Local RandomForestRegressor trained and 60-second (2-cycle) horizon prediction wrapper (predict_resource_demand with a 1.3 interval safety multiplier and `try...except` reactive HPA fallback).
    - Trace-replay execution engine targeting specific microservice subsets with up to 1000-cycle windows.
    - Operational performance metrics engine tracking SLO violations (count), shortfall magnitude, shortfall duration (consecutive cycle streaks), and the $\le 10\%$ resource cost constraint validator across Reactive HPA, Point Prediction, and Interval Prediction policies.
- Reused: Standard machine learning and numerical utilities from scikit-learn (RandomForestRegressor) and numpy/pandas.
- Simulated: Kubernetes control plane scheduling loops with 6-cycle reactive pod startup lag (REACTIVE_STARTUP_LAG = 6, representing 3 minutes at 30-second intervals), 6-cycle scale-down cooldown stabilization window (COOLDOWN_LIMIT = 6), and offline Alibaba trace-replay dynamics.
- Blocked: Real container HTTP traffic serving (because KWOK simulates Kubernetes API node and pod lifecycles without running real containers).
- Deferred: KWOK Kubernetes API control-loop integration and simulated pod scaling tests.

**Run instructions and CI:**
- [https://github.com/ShiChengH05/CSc59866_Group5/blob/main/Huang_ShiCheng/README.md]
- [https://github.com/ShiChengH05/CSc59866_Group5/blob/main/.github/workflows/ci-Huang.yml]

## 10 Testing and verification

| Test and requirement | Setup and procedure | Expected result | Status and evidence |
|---|---|---|---|
| T1 normal operation (F1, F2, F3, Q1) | Pass a valid historical sliding-window lag feature array and horizon=60 into predict_resource_demand across 252 test cycles (after 588 chronological training samples). | Returns a valid float tuple (point_forecast, upper_bound_forecast) without throwing exceptions. | **Passed.** Executed across 252 test cycles (time.perf_counter()) with zero fallback errors. Standalone 100-row lag_1 feasibility check on X_new (time.time()) separately measured ~3.94 ms latency and less than 0.1 MB execution memory. |
| T2 correctness rule (C1: Data Leakage Prevention) | Enforce strict chronological splits (588 training samples / 252 test cycles) and test inference using only historical data ($t_{\text{feature}} \le t$). | Immediately detects and rejects the future-dated sample ($t_{\text{feature}} > t$) to prevent data leakage. | **Passed.** Injected future-dated test vectors ($t_{\text{feature}} \gt t$) triggered immediate constraint violations, preventing leakage while preserving $t_{\text{feature}} \le t$ ordering. |
| T3 adverse scenario (Shape Mismatch) | Inject a malformed feature array with incorrect dimensions into predict_resource_demand. | Catches the `ValueError` (`FEATURE_DIMENSION_MISMATCH`), logs the dimension mismatch, preserves prior valid state, and safely falls back to the reactive HPA baseline for the current execution cycle without crashing the system. | **Passed.**  Simulated dimension mismatches raised `ValueError` (`FEATURE_DIMENSION_MISMATCH`), safely routing execution to the reactive HPA fallback handler while preserving prior valid sliding-window buffers. |  
| T4 stale data (F4) | Inject records with $\Delta t > 30.0\text{s}$ (stale) plus controls with $\Delta t \le 30.0\text{s}$ (fresh). | Stale records rejected (STALE_DROPPED) and excluded from the sliding window; fresh records accepted; fallback to reactive HPA on stale cycles. | **Passed.** Stale records ($\Delta t > 30.0\text{s}$) dropped (STALE_DROPPED); fresh records ($\Delta t \le 30.0\text{s}$) accepted; reactive fallback engaged; 0 crashes. |

**Adverse Test Recovery & Code Revision:** When malformed feature arrays trigger a `ValueError` during inference (Test T3), the simulation runtime executes a code revision utilizing a `try...except` wrapper that logs the dimension mismatch, discards invalid inputs while preserving prior valid sliding-window buffers and error counters, and immediately routes execution to the reactive HPA baseline for that cycle as the caller-visible fallback, ensuring system stability without crashing.

**Baseline and comparison question:** Baseline is the standard Kubernetes reactive HPA, which triggers scaling replicas when resource usage crosses an 80% [3] threshold using 15-30s metrics checking interval [1], without predictive forecasting. The comparison question is whether the proactive predict_resource_demand model (point and interval forecasts, using a 1.3 safety multiplier for interval) will reduce under-provisioning and latency spikes during sudden traffic bursts compared to reactive method within 10% of additional resource-time cost (from point to interval predictions).

**Workload and environment:**
- Inputs: Sliding-window lag feature arrays from MSResource_0.csv.
- Counts: 588 chronological training samples and 252 simulation test cycles per benchmark run.
- Timing: Fixed 60-second horizon forecasting intervals evaluated at every ingestion, with a 6-cycle pod startup lag (REACTIVE_STARTUP_LAG = 6) and a 6-cycle scale-down cooldown (COOLDOWN_LIMIT = 6).
- Overlap: 10 concurrent parallel worker threads calling predict_resource_demand simultaneously to test stateless thread-safety and race-condition resistance.
- Versions: Python 3.10, NumPy 1.25+, scikit-learn 1.3+
- Machine: Google Colab cloud-hosted Jupyter runtime (~2 vCPU, 12.7 GB RAM, ephemeral Linux instance)
- Reset State: Notebook kernel restarts, in-memory sliding window buffers, log caches, and mock state stores are fully re-initialized between individual test suites.

**Measurements:**
- Units: 
    - **Execution Latency:** Measured in milliseconds per inference call using time.perf_counter() as timer. 
    - **Forecasting Accuracy:** Evaluated through Mean Absolute Error (MAE) to measure the distance between predicted and actual values; and Root Mean Square Error (RMSE) to penalize larger prediction misses to protect against catastrophic under-provisioning during traffic spikes. 
    - **Operational Status:** Binary pass/fail counter for error handling and constraint checks.
- Populations: Evaluated across a standardized population of 252 test cycles (following 588 chronological training samples) representing diverse workload conditions and concurrency levels. 
- Unsuccessful operations: Explicitly tracked and counted within the test population with malformed feature array shape mismatches triggering ValueError exceptions (Adverse scenario T3); 
future-dated timestamp injections ($t_{\text{feature}} > t$) intercepted by chronological constraint C1 (Test T2); Stale telemetry records dropped (STALE_DROPPED) due to gap exceeding 30.0s   ($\Delta t > 30.0\text{s}$) for Test T4.

**Actual results:** 
- **Reduction in SLO violations (count):** Dropped from 42 (Reactive HPA) to 20 (Point) and 4 (Interval); the interval policy achieves a 90.5% reduction versus reactive HPA (42 → 4, for Q1 pass).
- **Shortfall reduction (magnitude and duration):** Mean shortfall duration reduced 38.3% (1.62 → 1.00 cycles, for Q1 pass); mean shortfall magnitude reduced 71.4% (0.0843 → 0.0241, for Q1 pass)
    - Reactive HPA: Mean magnitude is 0.0843 (max 0.4275); mean duration is 1.62 cycles (max 4.00 cycles).
    - Point Prediction: Mean magnitude is 0.0525 (max 0.1521); mean duration is 1.25 cycles (max 2.00 cycles).
    - Interval Prediction: Mean magnitude is 0.0241 (max 0.0362); mean duration is 1.00 cycle (max 1.00 cycle).
- **Resource Trade-off:** Average over-provisioning increased from 18.84% (reactive) to 42.95% (interval prediction) to buffer the pod startup lag; for point prediction it is 31.27%.
- **Cost Constraint:** Verified at +9.34% (Interval vs. Point), within the 10% Q1 cost ceiling (PASSED).
- **Forecast Error:**  Point error is MAE 0.4668 / RMSE 0.5994; Interval upper-bound error relative to actual demand is MAE 0.6433 / RMSE 0.7240, reflecting the 1.3 safety multiplier trading higher upper-bound deviation for fewer SLO violations.

**Limits and next test:** Remaining uncertainties include single-microservice trace replay (MSResource_0.csv), deterministic startup and cooldown timing (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6), and absence of live cluster scheduling. Memory-demand series repetition and KWOK cluster execution are Deferred (KWOK testing is planned for Semester II), and real container HTTP traffic serving is Blocked. 

**Requirement support status:** All six requirements (F1–F4, C1, Q1) are supported by CPU trace-replay evidence (T1–T4 test table and the Section 10 Actual results). Live-KWOK evidence for the same requirements is **not yet established**; the concrete work to establish it is M1–M3 (Section 11: KWOK cluster wiring → controller integration → scaling/reconciliation benchmarking).

## 11 Operation maintenance and future work

**Startup and diagnosis:** For startup, run the predictive control loop and telemetry ingestion engine within the Google Colab cloud-hosted runtime environment (Huang_ShiCheng/README.md setup steps) on MSResource_0.csv (588 training samples and 252 test cycles for the implemented baseline CPU simulation; memory demand and KWOK cluster execution are Deferred, and real container HTTP traffic serving is Blocked). For diagnosis, recognize problems by monitoring for execution latency spikes (such as 50 ms or more), unhandled exception logs, or active reactive fallback.

**Recovery:** 
- Action: Intercept exceptions using `try...except` blocks, log the failure event, and smoothly (safely) transfer control execution to the reactive HPA baseline.
- Preserved state: In-memory sliding-window buffers and error counters are preserved, excluding invalid or malformed records.
- Verification of recovery: Only when confirming that the next incoming telemetry tick successfully processes with forecast (predict_resource_demand with the 1.3 interval safety multiplier), and recover to predictive mode.

**One future change:** Migrating from simulated trace replay (MSResource_0.csv with REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6) to Deferred KWOK control-loop and scaling tests on Kubernetes (while real container HTTP traffic serving remains Blocked).
- Components: Replace simulated clock and replica step helpers with a Kubernetes controller/autoscaler loop targeting KWOK-simulated nodes and pods.
- Interfaces: Map predict_resource_demand outputs (with the 1.3 interval safety multiplier) to Kubernetes API replica scaling updates while keeping the reactive HPA fallback path.
- Data: Ingest microservice trace demand records (from MSResource_0.csv and trace inputs), together with KWOK-simulated pod replica and lifecycle state while enforcing chronological order, and freshness checks for testing. 
- Tests: Extend T1–T4 and cost/SLO checks with KWOK scaling and reconciliation (compare current replica with desired replica to create or delete pod) runs under REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6.

**Update and rollback:** For update, test new model versions in a staging environment using tests T1–T4 before deploying them to production for forecast. For rollback, if unexpected scaling behavior occurs, instantly switch the predictive model using a configuration flag to revert back to the standard reactive HPA baseline.   

**Responsible design:** 
- People (service operators and end users): Benefit from fewer SLO violations and burst latency without manual scaling work.
- Data: Use only historical microservice trace records up to the current time ($t_{\text{feature}} \le t$) and drop stale gap ($\Delta t > 30.0\text{s}$)
- Access: Limit to controlled staging/CI checks and configuration flag for safe fallback, rather than live cluster writes or real container HTTP traffic serving (Blocked). 
- Reuse: Share the same feature extraction, $t_{\text{feature}} \le t$ check, $\Delta t \le 30.0\text{s}$ / STALE_DROPPED freshness guard, and `try...except` reactive HPA fallback code across tests.
- Resource use: Trade extra replica over-provisioning and a +9.34% interval cost increase (within the 10% limit) for far fewer SLO violations.


| Risk | Early sign | Response or fallback |
|---|---|---|
| **Model Drift & Workload Shifts** <br> Occurs when user behavior creates unexpected traffic spikes, making old training data ineffective for forecasting. | Increasing the MAE/RMSE metrics; under-provisioning during traffic spikes. | Trigger automated offline retraining pipeline or fallback to reactive HPA baseline. |
| **Telemetry Pipeline Starvation** <br> Occurs when service lags interrupt or delay the data stream. | Many data for the timestamp exceeding the limit of 30s in difference ($\Delta t > 30.0\text{s}$). | Drop stale data records (STALE_DROPPED) and engage fallback control loop. |
| **State Store Contention** <br> Occurs when multiple parallel worker threads or concurrent control loops attempt to write to the database simultaneously. | High database write latency or connection timeout exceptions during persist_decision(). | Activate connection pooling limits, log warnings, and buffer decisions locally in memory. |

| Semester II milestone | Dependency | Completion evidence | Essential or optional |
|---|---|---|---|
| **M1: KWOK cluster and trace-telemetry wiring** | Complete simulation baseline and DESIGN.md | Running KWOK cluster ingesting microservice trace records (MSResource_0.csv) and simulated pod state into the feature pipeline (memory demand remains Deferred; real container HTTP traffic serving remains Blocked). | Essential |
| **M2: Controller integration and fallback parity** | M1, forecast and `try...except` fallback logic, chronological and freshness rules in prediction. | Kubernetes controller invokes predict_resource_demand, enforces $t_{\text{feature}} \le t$ and $\Delta t \le 30.0\text{s}$, and falls back to reactive HPA on error or stale data. | Essential |
| **M3: KWOK scaling and reconciliation benchmarking** | M2 and baseline metrics | Benchmark logs comparing reactive HPA, point, and interval forecasts (1.3 safety multiplier) on SLO violations, latency, and change in cost under REACTIVE_STARTUP_LAG = 6 and COOLDOWN_LIMIT = 6. | Essential |
| **M4: Retraining trigger and multi-service stress test** | M3 and CI setup | Drift and stress test report with rollback check and CI pass. | Optional |


## 12 Revision history and references

| Revision date | Change to my design | Reason and evidence |
|---|---|---|
| 11/13/2026 | Add more evidences to show the reactive problem exists in the autoscaling for resource usage (in section 1) | See others have multiple evidences provided |
| 11/18/2026 | Add in-text citations, defined the capacity and start-up delay parameter within the design, updated measurements to include capacity shortfall magnitude, shortfall duration (proxy SLO violations) and allocated resource-time cost, and tie the open question to the 3-to-5 minutes scaling lag | Revisions based on instructor feedback from Assignment 1. | 
| 11/20/2026 | Revise section 2 with clarified the correctness rule (using a chronlogical split on trace for acceptance check); updated functional requirements (adding a forecast horizon of t + 60s with an 80% target threshold, defining capacity shortfall magnitude, duration, and cost metrics for acceptance checks, and setting the stale data threshold to 30 seconds for rejection); updated quality constraints (adding the resource-time cost limit of within 10% for the interval policy, and targeting at least a 20% reduction in shortfall duration compared to the reactive baseline); revised the successful and unsucessful examples to align with F1, F3, and F4; integrated KWOK as the Kubernetes simulator within constraints. Revise section 3 with added the proposed policy approaches (point and interval predictions) detailing useful behavior and limitation; added them to the requirement comparison table; updated requirement keys to match the current design. | Revisions based on instructor feedback from Assignment 2. |
| 11/22/2026 | Refined inequality constraint for stale data as ($\Delta t \ge 30.0\text{s}$), and for freshness validation as ($\Delta t < 30.0\text{s}$); updated all references to chronological order to $t_{\text{feature}} \le t$, added this to the responsibility of the Feature Extractor in Section 5; fixed the formatting for the unsuccessful example in Section 5. | Internal consistency, correctness, and format check for Assignment 3 |
| 11/22/2026 | Corrected spelling typos and standardized verb tenses and grammar across Sections 1, 2, 3, 4, and 9. | Final proofreading, grammar, and typo check for Assignment 3. |
| 11/28/2026 | Fixed the formatting of the design document | Internal checking for the format across the document for consistency. |
| 12/5/2026 | Revised the safety factor for interval prediction from 1.96 to 1.3, removed pytest from the design document, added discrete SLO violation counts to the metric evaluations, and revised the corresponding design sections and grammar. Change from 1000 to 252 test cycles (with 588 training sample cycles) for the simulation. Change from planned until test to testing results. | Adjusted the multiplier hyperparameter for the Random Forest regressor to keep interval predictions cost-effective. Because the project runs entirely as a Google Colab notebook, pytest is unnecessary. Added discrete SLO violation counts alongside shortfall duration/magnitude and performed a full grammar check. |
| 12/13-14/2026 | Revise Section 9 with blocked to live traffic and deferred to KWOK Kubernetes without real/live, revise Section 10 after testing with procedure, revise the equation for accepting data sample as $\Delta t \le 30.0\text{s}$, which means to reject $\Delta t > 30.0\text{s}$ across the design document, revise Section 11 with new things added to the design document. Add a new milestone in Semester II scope in Section 1 to test on KWOK. Reconcile across 12 sections. | Internal checking, assignment 6 requirement. | 
| 12/14/2026 | Revision toward Sections 4 and 5 with architecture diagram with 2 blocks (Python modules and KWOK process/cluster) and the critical operation (3 lag columns, CPU utilization fraction, `FEATURE_DIMENSION_MISMATCH` validation result); Section 9 feasibility experiment made repeatable and latency-only (1 lag, 100 rows, N = 100, raw durations; scaling quality untested); Section 6 reconciled to `cpu_lag_1`–`cpu_lag_3`; T3 names `FEATURE_DIMENSION_MISMATCH`. | Feedback received for Assignment 3. |


| Open question | Why it matters | Next action |
|---|---|---|
| Does the 1.3 prediction-interval multiplier add enough buffer over the 3-to-5-minute scaling lag [1] (REACTIVE_STARTUP_LAG = 6, COOLDOWN_LIMIT = 6) to reduce SLO violation counts, capacity shortfall magnitude, and shortfall duration (proxy SLO violations) within the at most 10% allocated resource-time cost limit when extended beyond the baseline CPU replay (MSResource_0.csv, 588 train / 252 test cycles)? | If the buffer is too small, spikes still fail with scaling lag; if it is too large, it wastes money. This decides whether we keep the interval policy | Execute the Deferred KWOK control-loop runs and memory-demand series on MSResource_0.csv in Semester II (keeping real container HTTP traffic serving Blocked), enforcing $t_{\text{feature}} \le t$ and $\Delta t \le 30.0\text{s}$ (STALE_DROPPED) with `try...except` reactive HPA fallback, then compare shortfall and cost across reactive HPA, point, and interval policies. |

**Assistance and reuse:** Attribute sources, code, data, diagrams, and assistance under course policy.

### References

[1] Tran, Duy Anh. "Predictive autoscaling for kubernetes using machine learning workload forecasting", Tampere University, June 2026, https://trepo.tuni.fi/handle/10024/238698#1  
[2] Karthik Chakravarthy Cheekuri. "SLO-First Autoscaling for Multi-Tenant Microservices: A Control-Theoretic Approach to P95/P99 Latency", Journal of Information Systems Engineering and Management, Oct 2025, https://www.jisem-journal.com/index.php/journal/article/view/13473/6334  
[3] Jeong et al. "SLO-Aware and Cost-Efficient Predictive Autoscaling for Kubernetes Microservices", Jeju National University, 2026, https://www.sc-asia.org/2026/data/poster/post240.pdf#1#1   
[4] Kairos Operator. OperatorHub, July 2026, https://operatorhub.io/operator/kairos-operator   
[5] Patel, Ravi, and Ashwin Makwana. "AROF: adaptive resource optimization framework for Kubernetes cluster using workload forecasting", International Journal of Parallel, Emergent and Distributed Systems, 2025, https://www.tandfonline.com/doi/full/10.1080/17445760.2025.2605532

### Supporting media and evidence

- Figure 1 (Section 1): workflow diagram of the HPA control loop. The image is stored at `assets/workflow.png` and shows how HPA checks metrics every 15–30 seconds, detects a threshold breach, and adds replicas that take 60–120 seconds to start. This illustrates the three-to-five-minute lag that the project addresses.
- Figure 2 (Section 4): architectural design as a diagram showing how the main components connect using arrows. The image is stored at `assets/architecture.png`.   
- Figure 3 (Section 7): sequence diagram of critical operation in normal case. The image is stored at `assets/sequence_diagram_normal.png`.
- Figure 4 (Section 7): sequence diagram of critical operation in interrupted case. The image is stored at `assets/sequence_diagram_interrupted.png`.

### Final document check

- [ ] Terms and examples make the project understandable to a beginner.
- [ ] All twelve sections contain project-specific content.
- [ ] Requirements connect to design and tests.
- [ ] Architecture, components, data, and algorithms agree.
- [ ] Targets and plans are separate from observations.
- [ ] Tables, images, pseudocode, references, and evidence links render correctly.
- [ ] Images have alternative text, captions, and readable labels.
- [ ] Run instructions and evidence support reproduction.
- [ ] I am prepared to present my work and orally review the same selected group mate.
- [ ] Remaining work and maintenance needs are explicit.
- [ ] Instructional placeholders are removed from the final submission.