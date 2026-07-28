"""Phase 7: guaranteed single termination point + milestone tasks (PLAN.md).

Covers the two bugs Rudiger hit building a real project network in
our-planner:

1. A project with multiple terminal chains and zero slack before the
   project's own finish left one chain's tail disconnected from the rest
   of the schedule instead of merging into a synthesized FINISH milestone.
2. Every task was required to have a resource, even a pure zero-duration
   milestone task, even though the engine's own internal FINISH node has
   always used exactly that shape (duration 0, no resources).

Also covers the new check.py connectivity rule (E_DISCONNECTED_TASK) added
as a defense-in-depth safety net for the first bug.
"""

from ccpm_scheduler import build_schedule, check_schedule, validate_network
from ccpm_scheduler.model import Link, Network, Resource, Schedule, ScheduleRow, Task


def codes(report):
    return {i.code for i in report.issues}


def test_milestone_task_passes_validation():
    """A duration-0, no-resource task is a milestone (Phase 7) - the same
    convention the engine's own synthesized FINISH node already uses."""
    net = Network(tasks=[Task(id="M", realistic_duration=0)], resources=[])
    report = validate_network(net)
    assert report.ok, [i.message for i in report.errors]
    assert "E_NO_RESOURCE" not in codes(report)
    assert "E_BAD_DURATION" not in codes(report)


def test_positive_duration_still_requires_a_resource():
    """The milestone exemption must not swallow the ordinary case: a real
    (duration > 0) task with no resource is still an error."""
    net = Network(tasks=[Task(id="A", realistic_duration=3)], resources=[])
    report = validate_network(net)
    assert "E_NO_RESOURCE" in codes(report)


def test_negative_duration_still_rejected():
    """Only exactly 0 is a milestone - a negative duration is still bad,
    not a second kind of milestone."""
    net = Network(
        tasks=[Task(id="A", realistic_duration=-1, resource_ids=["r1"])],
        resources=[Resource(id="r1", capacity=1)],
    )
    report = validate_network(net)
    assert "E_BAD_DURATION" in codes(report)


def test_zero_slack_sink_task_connects_to_finish_milestone():
    """Two independent tasks (no link between them) that both fill the
    entire horizon leave the non-critical one with zero slack before the
    project's own finish - a merge with join=None and no room for a
    buffer. Before Phase 7 this left the non-critical task's tail with no
    connection to anything; now it gets a direct (unbuffered) link into a
    synthesized FINISH milestone."""
    net = Network(
        tasks=[
            Task(id="A", realistic_duration=10, resource_ids=["r1"]),
            Task(id="B", realistic_duration=10, resource_ids=["r2"]),
        ],
        resources=[Resource(id="r1", capacity=1), Resource(id="r2", capacity=1)],
    )
    result = build_schedule(net, "Zero slack")
    assert result.stats.finish_milestone
    assert result.stats.unprotected == 1
    finish = next(r for r in result.schedule.rows if r.id == "FINISH")
    assert finish.duration == 0
    preds = {tok.split(":")[0] for tok in finish.predecessor_ids.replace(";", " ").split()}
    assert preds == {"A", "B"}

    verify = check_schedule(result.schedule, net)
    assert verify.ok, [i.message for i in verify.errors]


def test_explicit_milestone_terminus_matches_implicit_shape():
    """An explicit user-authored zero-duration milestone task (used as a
    hand-built project terminus) produces the same single-termination-point
    shape as letting the engine synthesize FINISH implicitly: exactly one
    project buffer, and a schedule that passes check_schedule with no
    disconnected work either way."""
    resources = [Resource(id="r1", capacity=1), Resource(id="r2", capacity=1)]

    implicit_net = Network(
        tasks=[
            Task(id="A", realistic_duration=10, resource_ids=["r1"]),
            Task(id="X", realistic_duration=6, resource_ids=["r2"]),
        ],
        resources=resources,
    )
    implicit_result = build_schedule(implicit_net, "Implicit")
    implicit_pbs = [r for r in implicit_result.schedule.rows if r.type == "project_buffer"]
    assert len(implicit_pbs) == 1
    assert check_schedule(implicit_result.schedule, implicit_net).ok

    explicit_net = Network(
        tasks=[
            Task(id="A", realistic_duration=10, resource_ids=["r1"]),
            Task(id="X", realistic_duration=6, resource_ids=["r2"]),
            Task(id="M", realistic_duration=0, links=[Link(pred_id="A"), Link(pred_id="X")]),
        ],
        resources=resources,
    )
    assert validate_network(explicit_net).ok
    explicit_result = build_schedule(explicit_net, "Explicit")
    explicit_pbs = [r for r in explicit_result.schedule.rows if r.type == "project_buffer"]
    assert len(explicit_pbs) == 1
    assert check_schedule(explicit_result.schedule, explicit_net).ok


def test_check_schedule_catches_disconnected_task():
    """check.py's new connectivity rule (E_DISCONNECTED_TASK) is a
    defense-in-depth safety net: a task with no path - forward or backward
    - to the critical chain is flagged even though every other check
    (arithmetic, precedence, buffer discipline...) is individually satisfied."""
    net = Network(
        tasks=[Task(id="A", realistic_duration=5, resource_ids=["r1"])],
        resources=[Resource(id="r1", capacity=1)],
    )
    result = build_schedule(net, "Orphan check")
    rows = list(result.schedule.rows)
    rows.append(
        ScheduleRow(
            id="ORPHAN",
            name="Orphan",
            type="task",
            chain="feeding-99",
            start=0,
            finish=2,
            duration=2,
            predecessor_ids="",
            resource_ids="",
        )
    )
    report = check_schedule(Schedule(rows=rows), net)
    assert not report.ok
    assert "E_DISCONNECTED_TASK" in codes(report)
    issue = next(i for i in report.issues if i.code == "E_DISCONNECTED_TASK")
    assert issue.task_ids == ("ORPHAN",)


def test_check_schedule_accepts_normal_unbuffered_finish_link():
    """No false positive: the legitimate zero-slack unprotected merge (see
    test_zero_slack_sink_task_connects_to_finish_milestone) must not trip
    the new connectivity rule just because its link into FINISH is a plain
    FS, not a buffer."""
    net = Network(
        tasks=[
            Task(id="A", realistic_duration=10, resource_ids=["r1"]),
            Task(id="B", realistic_duration=10, resource_ids=["r2"]),
        ],
        resources=[Resource(id="r1", capacity=1), Resource(id="r2", capacity=1)],
    )
    result = build_schedule(net, "No false positive")
    report = check_schedule(result.schedule, net)
    assert "E_DISCONNECTED_TASK" not in codes(report)
