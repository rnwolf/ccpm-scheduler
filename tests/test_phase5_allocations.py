"""Phase 5: per-task resource quantity / pooled resources (PLAN.md).

Covers what test_api.py's validation-only tests don't: that the leveling
engine actually treats allocation as summed quantity (not task-count), that
check_schedule verifies it correctly against the *output* schedule.csv
string, that the CSV round trip (tasks.csv in, schedule.csv out) carries a
quantity through via the 'id:qty' notation, and that the default (no
allocations given) is completely unaffected.
"""

import csv
from pathlib import Path

from ccpm_scheduler import build_schedule, check_schedule
from ccpm_scheduler.io import (
    _load_tasks,
    parse_resource_tokens,
    render_resource_tokens,
)
from ccpm_scheduler.model import Link, Network, Resource, Task


def resource_ids_of(schedule, task_id):
    return next(r.resource_ids for r in schedule.rows if r.id == task_id)


class TestPoolQuantityScheduling:
    def test_single_task_pool_draw_schedules_and_round_trips(self):
        """One task drawing 3 of a 4-capacity pool - well within capacity,
        should schedule immediately with no leveling shift needed."""
        net = Network(
            tasks=[Task(id="A", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3})],
            resources=[Resource(id="crew", capacity=4)],
        )
        result = build_schedule(net, "Test")
        row = next(r for r in result.schedule.rows if r.id == "A")
        assert row.start == 0
        assert resource_ids_of(result.schedule, "A") == "crew:3"

        verify = check_schedule(result.schedule, net)
        assert verify.ok, [i.message for i in verify.errors]

    def test_two_independent_tasks_exceeding_pool_are_staggered(self):
        """Two independent (no predecessor relationship) tasks each needing
        3 of a 4-capacity pool cannot run concurrently (3+3=6 > 4) - the
        leveler must not schedule them to overlap, even though each alone
        fits."""
        net = Network(
            tasks=[
                Task(id="A", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3}),
                Task(id="B", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3}),
            ],
            resources=[Resource(id="crew", capacity=4)],
        )
        result = build_schedule(net, "Test")
        starts = {r.id: (r.start, r.finish) for r in result.schedule.rows if r.type == "task"}
        a_start, a_finish = starts["A"]
        b_start, b_finish = starts["B"]
        assert a_finish <= b_start or b_finish <= a_start, starts

        verify = check_schedule(result.schedule, net)
        assert verify.ok, [i.message for i in verify.errors]

    def test_two_tasks_within_combined_pool_capacity_run_concurrently(self):
        """Two independent tasks whose combined quantity fits the pool (2+2
        <= 4) should be free to run at the same time - the leveler must not
        over-stagger when there's no real contention."""
        net = Network(
            tasks=[
                Task(id="A", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 2}),
                Task(id="B", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 2}),
            ],
            resources=[Resource(id="crew", capacity=4)],
        )
        result = build_schedule(net, "Test")
        starts = {r.id: r.start for r in result.schedule.rows if r.type == "task"}
        assert starts["A"] == starts["B"] == 0

    def test_check_schedule_catches_tampered_overload_with_quantities(self):
        """A schedule that build_schedule produced correctly is still
        caught as invalid if hand-edited to overlap two pooled tasks -
        check_schedule must sum quantity, not count rows, when reading the
        output resource_ids string back."""
        net = Network(
            tasks=[
                Task(id="A", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3}),
                Task(id="B", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3}),
            ],
            resources=[Resource(id="crew", capacity=4)],
        )
        result = build_schedule(net, "Test")
        for row in result.schedule.rows:
            if row.id in ("A", "B"):
                row.start, row.finish = 0, 10
        verify = check_schedule(result.schedule, net)
        assert not verify.ok
        codes = {i.code for i in verify.errors}
        assert "E_OVERLOAD" in codes

    def test_fractional_share_schedules_correctly(self):
        """Two tasks each drawing 0.5 (time-share) of a capacity-1 resource
        fit together (0.5 + 0.5 = 1) and may run concurrently."""
        net = Network(
            tasks=[
                Task(id="A", realistic_duration=10, resource_ids=["person"], allocations={"person": 0.5}),
                Task(id="B", realistic_duration=10, resource_ids=["person"], allocations={"person": 0.5}),
            ],
            resources=[Resource(id="person", capacity=1)],
        )
        result = build_schedule(net, "Test")
        starts = {r.id: r.start for r in result.schedule.rows if r.type == "task"}
        assert starts["A"] == starts["B"] == 0
        verify = check_schedule(result.schedule, net)
        assert verify.ok, [i.message for i in verify.errors]

    def test_default_allocation_unaffected(self):
        """No allocations given at all - the pre-Phase-5 default path -
        behaves exactly as before: each task counts as demand 1."""
        net = Network(
            tasks=[
                Task(id="A", realistic_duration=10, resource_ids=["crew"]),
                Task(id="B", realistic_duration=10, resource_ids=["crew"]),
            ],
            resources=[Resource(id="crew", capacity=1)],
        )
        result = build_schedule(net, "Test")
        starts = {r.id: (r.start, r.finish) for r in result.schedule.rows if r.type == "task"}
        a_start, a_finish = starts["A"]
        b_start, b_finish = starts["B"]
        assert a_finish <= b_start or b_finish <= a_start
        for row in result.schedule.rows:
            if row.id in ("A", "B"):
                assert row.resource_ids == "crew"  # bare id, no ':1' clutter


class TestIoTokenParsing:
    def test_parse_resource_tokens_bare_id(self):
        assert parse_resource_tokens("crew") == (["crew"], None)

    def test_parse_resource_tokens_with_quantity(self):
        assert parse_resource_tokens("crew:3") == (["crew"], {"crew": 3.0})

    def test_parse_resource_tokens_mixed(self):
        ids, allocations = parse_resource_tokens("crew:3;other")
        assert ids == ["crew", "other"]
        assert allocations == {"crew": 3.0}

    def test_parse_resource_tokens_malformed_quantity_kept_raw(self):
        """Lenient like the rest of io.py - a bad qty doesn't crash the
        parser, it's kept raw for validate_network to report."""
        ids, allocations = parse_resource_tokens("crew:oops")
        assert ids == ["crew"]
        assert allocations == {"crew": "oops"}

    def test_render_resource_tokens_round_trips(self):
        rendered = render_resource_tokens(["crew", "other"], {"crew": 3.0})
        assert rendered == "crew:3;other"
        ids, allocations = parse_resource_tokens(rendered)
        assert ids == ["crew", "other"]
        assert allocations == {"crew": 3.0}

    def test_render_resource_tokens_whole_float_prints_as_int(self):
        assert render_resource_tokens(["crew"], {"crew": 3.0}) == "crew:3"

    def test_render_resource_tokens_fraction_preserved(self):
        assert render_resource_tokens(["person"], {"person": 0.5}) == "person:0.5"

    def test_csv_tasks_csv_parses_quantity(self, tmp_path: Path):
        """The manual CSV round trip (Export CCPM Network... / external CLI /
        Import CCPM Schedule...) understands 'id:qty' - not just the
        in-process JSON path."""
        path = tmp_path / "tasks.csv"
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "name", "realistic_duration", "predecessor_ids", "resource_ids"])
            w.writerow(["A", "Task A", 10, "", "crew:3;other"])
        tasks, warnings = _load_tasks(str(path))
        assert tasks[0].resource_ids == ["crew", "other"]
        assert tasks[0].allocations == {"crew": 3.0}
        assert warnings == []

    def test_schedule_csv_output_encodes_quantity(self, tmp_path: Path):
        """build_schedule's output resource_ids column carries the quantity
        forward, so a check_schedule/plot/graph run against the *saved*
        schedule.csv (not the in-memory Schedule object) still sees it."""
        net = Network(
            tasks=[Task(id="A", realistic_duration=10, resource_ids=["crew"], allocations={"crew": 3})],
            resources=[Resource(id="crew", capacity=4)],
        )
        result = build_schedule(net, "Test")

        from ccpm_scheduler.io import load_schedule, write_schedule_csv

        out = tmp_path / "schedule.csv"
        write_schedule_csv(result.schedule, str(out))
        reloaded = load_schedule(str(out))
        row = next(r for r in reloaded.rows if r.id == "A")
        assert row.resource_ids == "crew:3"


class TestLinkTypesWithQuantity:
    """Same FS/SS/FF/SF predecessor semantics as without allocations - the
    scheduling *timing* logic shouldn't change just because quantity
    tracking was added alongside it."""

    def _net(self, link_type, lag=0):
        return Network(
            tasks=[
                Task(id="A", realistic_duration=6, resource_ids=["crew"], allocations={"crew": 2}),
                Task(
                    id="B",
                    realistic_duration=4,
                    resource_ids=["crew"],
                    allocations={"crew": 2},
                    links=[Link("A", link_type, lag)],
                ),
            ],
            resources=[Resource(id="crew", capacity=4)],
        )

    def test_fs(self):
        result = build_schedule(self._net("FS"), "Test")
        rows = {r.id: r for r in result.schedule.rows}
        assert rows["B"].start == rows["A"].finish

    def test_ss_with_lag(self):
        result = build_schedule(self._net("SS", 1), "Test")
        rows = {r.id: r for r in result.schedule.rows}
        assert rows["B"].start == rows["A"].start + 1
