# Network Layout & Scheduling Engine Rules

This document describes the deterministic algorithm and rules used by `ccpm-scheduler` to level resources, identify the Critical Chain, place buffers, and lay out project networks into scheduled timelines.

---

## High-Level Pipeline Architecture

The scheduling engine operates in 6 sequential, deterministic steps:

```mermaid
flowchart TD
    S1["1. Estimate Normalization<br/>(Derived optimal/realistic/delta)"] --> S2["2. ALAP Baseline &<br/>Deadline Search (T*)"]
    S2 --> S3["3. Calendar-Aware<br/>Resource Leveling"]
    S3 --> S4["4. Critical Chain<br/>Identification"]
    S4 --> S5["5. Feeding Chains &<br/>Buffer Insertion"]
    S5 --> S6["6. Output Generation<br/>(schedule.csv & summary.md)"]

    %% Styling
    classDef step fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e,stroke-width:2px;
    class S1,S2,S3,S4,S5,S6 step;
```

---

## 1. Estimate Normalization

Before scheduling, every task is normalized into a triple `(optimal_duration, realistic_duration, delta)`:

- **Optimal Duration (`dur`)**: The padding-free, aggressive duration used for actual calendar placement.
- **Realistic Duration (`realistic`)**: The estimate including safety padding.
- **Per-Task Safety (`delta`)**: The safety removed from the task, calculated as `delta = realistic - optimal`.

If `optimal_duration` is omitted in the input network, it is derived as `ceil(realistic / 2)`.

---

## 2. Late-Start (ALAP) Baseline & Deadline Search

CCPM schedules tasks **As Late As Possible (ALAP)** to minimize work-in-progress (WIP) and defer capital expenditure.

1. **Trial Deadline (`T`)**: The engine tests project deadlines starting at the un-leveled ALAP finish date.
2. **Backward Pass**: For a given trial deadline `T`, late-start dates `S_i` and finish dates `F_i` are computed recursively from project end to entry tasks:
    - **Finish-to-Start (`FS+lag`)**: `F_A <= S_B - lag`
    - **Start-to-Start (`SS+lag`)**: `S_A <= S_B - lag`
    - **Finish-to-Finish (`FF+lag`)**: `F_A <= F_B - lag`
    - **Start-to-Finish (`SF+lag`)**: `S_A <= F_B - lag`

---

## 3. Calendar-Aware Resource Leveling

Resource leveling guarantees that total daily resource demand does not exceed resource capacity on any day `t` in `[0, T*)`.

### Resource Capacity Overrides
For each resource `r`, per-day capacity `C_r(t)` is defined by the base resource capacity modified by half-open calendar windows `[from, to)`:
- Capacity `0`: Resource unavailable (e.g., weekends, holidays, maintenance).
- Tasks execute **contiguously**: A task requiring `D` working days must find a contiguous `D`-day window where daily capacity is available.

### Shift-Earlier Leveling Algorithm

Leveling processes days backward from `T* - 1` down to `0`:

1. **Identify Over-Allocated Days**: If resource demand on day `t` exceeds `C_r(t)`, the engine identifies all overlapping tasks assigned to resource `r`.
2. **Apply Tie-Breaking Rules**: Tasks are prioritized for retention (remaining at their current schedule) based on:
    - Longest total precedence path length through task.
    - Latest scheduled finish date.
    - Task ID (alphabetical deterministic fallback).
3. **Shift Lower-Priority Tasks**: Over-allocated tasks are shifted **earlier** to the latest available contiguous window that satisfies both precedence constraints and resource capacity.
4. **Extend Deadline if Infeasible**: If no feasible leveling exists under deadline `T`, deadline `T` is incremented (`T = T + 1`), and the leveling pass retries.

---

## 4. Critical Chain Identification

Once a resource-feasible schedule is found under minimum deadline `T*`, the engine traces the **Critical Chain**:

1. **Traceback**: Starts at project deadline `T*` and moves backward to day `0`.
2. **Constraint Link Resolution**: At each step, the engine determines *why* a critical task ended at its scheduled time:
    - **Precedence Constraint**: Pushed by a predecessor task's completion.
    - **Resource Constraint**: Pushed by resource contention with another task on the same resource pool.
    - **Calendar Constraint**: Pushed by a calendar outage window.
3. **Chain Designation**: The resulting contiguous sequence of precedence links and resource links forms the **Critical Chain** (`chain = "critical"`).

---

## 5. Feeding Chains & Buffer Insertion

Tasks not on the Critical Chain belong to **Feeding Chains** (`chain = "feeding-1"`, `"feeding-2"`, etc.).

```mermaid
flowchart LR
    subgraph FeedingChain["Feeding Chain (chain = feeding-1)"]
        F1["Feeder Task 1"] --> F2["Feeder Task 2"]
    end

    subgraph CriticalChain["Critical Chain (chain = critical)"]
        C1["Critical Task 1"] --> C2["Critical Task 2 (Merge Node)"] --> C3["Critical Task 3"]
    end

    F2 --> FB["Feeding Buffer (FB)<br/><i>Rerouted `<FB_id>:FB` Link</i>"]
    FB --> C2

    C3 --> PB["Project Buffer (PB)<br/><i>`<PB_id>:PB` Link</i>"]
    PB --> Promise(("Promise Date<br/>Milestone"))

    %% Styling definitions for high contrast & accessibility
    classDef critical fill:#fee2e2,stroke:#dc2626,color:#7f1d1d,stroke-width:2px;
    classDef feeding fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e,stroke-width:2px;
    classDef buffer fill:#fef3c7,stroke:#d97706,color:#78350f,stroke-width:2px;
    classDef milestone fill:#dcfce7,stroke:#16a34a,color:#14532d,stroke-width:2px;

    class C1,C2,C3 critical;
    class F1,F2 feeding;
    class FB,PB buffer;
    class Promise milestone;
```

### Buffer Sizing & Attachment Rules

1. **Project Buffer (PB)**:
    - Placed at the end of the Critical Chain.
    - Sized over the Critical Chain tasks using the selected `--buffer-method` (`cap`, `hchain`, or `rsem`).
    - Protects the project promise date: `Promise Date = T* + PB`.

2. **Feeding Buffers (FB)**:
    - Placed wherever a non-critical chain merges into the Critical Chain.
    - **Link Rerouting**: The direct dependency link between feeder and critical successor is rerouted through the feeding buffer row (`<FB_id>:FB`).
    - Sized over the feeding chain tasks up to the merge point.
    - **Gap Bridging & Shortfalls**: If a feeding chain finishes earlier than the merge point, the feeding buffer absorbs the gap. If the available gap is smaller than the calculated buffer, the summary reports `N (method wanted M)` to highlight the shortfall.


    !!! warning "Unprotected Merges (Feeding Chains Without Buffers)"

        If a feeding chain cannot be shifted earlier (due to resource capacity limits or predecessor constraints), its finish date lands tight against the start of its critical successor (`gap = 0`).
        Because `ccpm-scheduler` enforces a policy to **never emit a zero-length (0-day) buffer row**, the feeding buffer is omitted entirely and flagged as an **unprotected merge**.
        In `summary.md` and CLI build stats, this path is reported with an explicit warning:
        *"Warning: the merge ... has no room for a feeding buffer — that path is effectively critical. Watch it as closely as the critical chain."*

3. **FINISH Milestone**:
    - If non-critical feeding chains run all the way to project completion without merging into a critical task, they anchor to a synthetic zero-duration `FINISH` milestone at the end of the Critical Chain before the Project Buffer.

---

### Guaranteed Single Termination Point

A network is allowed to have **multiple terminal tasks** — several chains that end without a common successor. `ccpm-scheduler` always converges these to exactly **one** termination point immediately before the Project Buffer, so `PB` never has more than one predecessor:

- If only the Critical Chain itself reaches project completion, its own terminal task is that single point — no `FINISH` row is emitted, and `PB` attaches directly to it (`<last_cc_id>:PB`).
- If one or more non-critical chains *also* run to project completion (rather than merging into a real Critical Chain task), the engine synthesizes a zero-duration `FINISH` milestone on the Critical Chain, and every such chain's tail attaches to it instead of to `PB` directly. `PB` then attaches to `FINISH` alone (`FINISH:PB`).

Each chain reaching `FINISH` attaches the same way any other merge into the Critical Chain does:

- **Room for a buffer** (the chain's finish lands at least 1 day before the project's own finish): a Feeding Buffer is inserted and merges into `FINISH` via `<FB_id>:FB`, exactly like a merge into a real critical task.
- **No room for a buffer** (the chain finishes with zero slack before the project's own finish — a *zero-slack sink*): there is no room for even a 1-day buffer, so the chain's tail gets a direct, unbuffered `FS` link straight into `FINISH` instead of being dropped. This case is still flagged in `summary.md` as an **unprotected merge** ("that path is effectively critical") — the only difference from the buffered case is that there's no buffer row protecting the connection, not that the connection is missing.

Either way, every task in the network ends up connected to the single termination point, directly or through a chain of `FS`/buffer links. `check_schedule` verifies this independently of whatever internal logic `build_schedule` used to get there: it walks the produced `schedule.csv` backward from the Critical Chain (and `FINISH`, when present) over predecessor links, and flags any task row it can't reach with `E_DISCONNECTED_TASK` — a defense-in-depth check against a disconnected task ever reaching `schedule.csv` silently, not something a correctly-built schedule should ever trigger.

#### Declaring your own milestone

A task doesn't have to rely on the engine's implicit `FINISH` synthesis. You can declare your **own** milestone task — a phase gate, a project terminus, a hand-authored "all done" marker — by giving it:

- `realistic_duration` (or `optimal_duration`) of **`0`**, and
- **no resources** (an empty `resources`/`resource_ids` list).

This is exactly the convention the engine's own internal `FINISH` node has always used: `validate_network` treats a task with a duration that resolves cleanly to `0` as a milestone and skips the usual `E_NO_RESOURCE` check for it (a milestone can still list resources if you want it to — the exemption only *permits* an empty list, it doesn't forbid resources). There's no separate "task type" field; any 0-duration task is a milestone, so nothing else in the input format changes. `network.html`'s dependency graph already renders any zero-duration row — synthetic or user-declared — as a diamond, so a hand-authored milestone looks identical to the engine's own `FINISH`.

Point every terminal chain's last task at your milestone as an ordinary `FS` predecessor and the engine schedules it like any other task; it just contends for nothing and takes no time. Note that this does **not** suppress the engine's own `FINISH` synthesis — if your milestone itself isn't on the Critical Chain, or other chains still reach project completion independently, `FINISH` is still synthesized around it the same way it would be around any other non-critical task.

---

## 6. Output Generation (`schedule.csv` & `summary.md`)

The final layout produces two core artifacts:

- **`schedule.csv`**: Contains every scheduled row (`task`, `project_buffer`, `feeding_buffer`), start/finish offsets, chain designations, resource assignments, and predecessor link strings.
- **`summary.md`**: Provides full human-readable audit telemetry, including total project duration `T*`, Critical Chain length, buffer sizes, merge counts, and calendar constraint statistics.
