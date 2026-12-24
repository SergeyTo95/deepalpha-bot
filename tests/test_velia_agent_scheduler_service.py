from datetime import datetime, timezone

import pytest

from services import velia_agent_runtime_service as runtime
from services import velia_agent_scheduler_service as scheduler
from services import velia_agent_tool_registry_service as registry


def _reset_tools():
    registry.clear_registry_for_tests()
    runtime._BUILTINS_READY = False


def test_next_run_supports_daily_weekly_and_interval_with_timezone():
    after = datetime(2026, 8, 5, 8, 0, tzinfo=timezone.utc)

    daily = scheduler.next_run_at(
        {"kind": "daily", "time": "12:30"},
        "Europe/Istanbul",
        after=after,
    )
    assert daily == datetime(2026, 8, 5, 9, 30)

    weekly = scheduler.next_run_at(
        {"kind": "weekly", "time": "09:00", "weekdays": [3]},
        "Europe/Istanbul",
        after=after,
    )
    assert weekly == datetime(2026, 8, 6, 6, 0)

    interval = scheduler.next_run_at(
        {"kind": "interval_hours", "hours": 4},
        "Europe/Istanbul",
        after=after,
    )
    assert interval == datetime(2026, 8, 5, 12, 0)


def test_schedule_action_templates_are_fail_closed_and_mark_writes_for_approval():
    _reset_tools()
    actions = scheduler.normalize_action_templates(
        [
            {"tool_name": "velia.tasks.list", "arguments": {"limit": 5}},
            {
                "tool_name": "velia.tasks.create_draft",
                "arguments": {"title": "Review weekly report"},
            },
        ]
    )
    assert actions[0]["requires_approval"] is False
    assert actions[1]["requires_approval"] is True
    assert actions[1]["risk"] == "write_reversible"


def test_schedule_validation_rejects_invalid_cadence_and_timezone():
    with pytest.raises(scheduler.AgentScheduleError) as exc:
        scheduler.normalize_schedule({"kind": "interval_hours", "hours": 0})
    assert exc.value.code == "velia_agent_schedule_interval_invalid"

    with pytest.raises(scheduler.AgentScheduleError) as exc:
        scheduler.next_run_at(
            {"kind": "daily", "time": "09:00"},
            "Not/A_Real_Zone",
        )
    assert exc.value.code == "velia_agent_schedule_timezone_invalid"


def test_claimed_read_schedule_executes_but_write_schedule_waits_for_approval(monkeypatch):
    finished = []
    executed = []
    monkeypatch.setattr(
        scheduler,
        "_finish_run",
        lambda run_id, schedule_id, user_id, **kwargs: finished.append(kwargs),
    )

    planned = {
        "run_id": "run-read",
        "schedule_id": "schedule-read",
        "user_id": 7,
        "instruction": "List tasks",
        "scheduled_for": datetime(2026, 8, 5, 9, 0),
        "actions_json": '[{"tool_name":"velia.tasks.list","arguments":{}}]',
    }
    monkeypatch.setattr(
        runtime,
        "plan_job",
        lambda *args, **kwargs: {"job_id": "job-read", "status": "planned"},
    )
    monkeypatch.setattr(
        runtime,
        "execute_job",
        lambda user_id, job_id: executed.append((user_id, job_id)) or {
            "job_id": job_id,
            "status": "completed",
        },
    )
    result = scheduler._execute_claimed(planned)
    assert result["status"] == "completed"
    assert executed == [(7, "job-read")]
    assert finished[-1]["status"] == "completed"

    approval = {
        **planned,
        "run_id": "run-write",
        "schedule_id": "schedule-write",
        "actions_json": '[{"tool_name":"velia.tasks.create_draft","arguments":{"title":"Draft"}}]',
    }
    monkeypatch.setattr(
        runtime,
        "plan_job",
        lambda *args, **kwargs: {"job_id": "job-write", "status": "awaiting_approval"},
    )
    result = scheduler._execute_claimed(approval)
    assert result["status"] == "awaiting_approval"
    assert executed == [(7, "job-read")]
    assert finished[-1]["status"] == "awaiting_approval"


def test_scheduler_tick_is_noop_when_disabled(monkeypatch):
    monkeypatch.delenv("VELIA_AGENT_SCHEDULER_ENABLED", raising=False)
    monkeypatch.setattr(
        scheduler,
        "_claim_due_runs",
        lambda now: (_ for _ in ()).throw(AssertionError("must not claim")),
    )
    assert scheduler.run_due_schedules() == []


def test_monthly_skips_missing_dates_and_supports_last_day_and_ordinal():
    jan31 = datetime(2028, 1, 31, 9)
    assert scheduler.next_run_at({"kind": "monthly", "time": "09:00", "monthday": 31}, "UTC", after=jan31) == datetime(2028, 3, 31, 9)
    assert scheduler.next_run_at({"kind": "monthly", "time": "09:00", "monthday": -1}, "UTC", after=jan31) == datetime(2028, 2, 29, 9)
    assert scheduler.next_run_at({"kind": "monthly", "time": "09:00", "weekday": 0, "ordinal": -1}, "UTC", after=jan31) == datetime(2028, 2, 28, 9)
    assert scheduler.next_run_at({"kind": "monthly", "time": "09:00", "weekday": 0, "ordinal": 5}, "UTC", after=jan31) == datetime(2028, 5, 29, 9)


def test_wallclock_dst_gaps_skipped_and_overlap_not_repeated():
    daily = {"kind": "daily", "time": "02:30"}
    # Zurich March 28 2027: 02:30 doesn't exist.
    assert scheduler.next_run_at(daily, "Europe/Zurich", after=datetime(2027, 3, 27, 2)) == datetime(2027, 3, 29, 0, 30)
    # October 31 2027: 02:30 occurs twice, at 00:30 and 01:30 UTC.
    assert scheduler.next_run_at(daily, "Europe/Zurich", after=datetime(2027, 10, 31, 0)) == datetime(2027, 10, 31, 0, 30)
    assert scheduler.next_run_at(daily, "Europe/Zurich", after=datetime(2027, 10, 31, 0, 30)) == datetime(2027, 11, 1, 1, 30)


def test_local_date_exceptions_and_end_inclusive():
    rule = {"kind":"weekly","weekdays":[0,2,4],"time":"09:00","exclude_dates":["2026-12-28"],"until":"2026-12-30"}
    assert scheduler.next_run_at(rule, "Pacific/Auckland", after=datetime(2026,12,27)) == datetime(2026,12,29,20)
    assert scheduler.next_run_at(rule, "Pacific/Auckland", after=datetime(2026,12,29,20)) is None


@pytest.mark.parametrize("rule", [
    {"kind":"weekly","weekdays":[True],"time":"09:00"},
    {"kind":"monthly","monthday":32,"time":"09:00"},
    {"kind":"monthly","monthday":1,"ordinal":1,"weekday":1,"time":"09:00"},
    {"kind":"daily","time":"09:00","until":"2026-02-30"},
    {"kind":"daily","time":"09:00","exclude_dates":["2027-01-01"]*32},
    {"kind":"interval_hours","hours":24,"until":"2027-01-01"},
])
def test_invalid_dates_and_rules_fail_closed(rule):
    with pytest.raises(scheduler.AgentScheduleError):
        scheduler.normalize_schedule(rule)


def test_due_claim_disables_after_final_occurrence_and_does_not_replay_overdue(monkeypatch):
    import json
    now = datetime(2027,1,31,12)
    rows = [
        {"schedule_id": "done", "user_id": 1, "timezone": "UTC", "instruction": "Done",
         "schedule_json": json.dumps({"kind":"monthly","monthday":31,"time":"09:00","until":"2027-01-31"}),
         "actions_json": "[]", "next_run_at": datetime(2027,1,31,9)},
        {"schedule_id": "expired", "user_id": 2, "timezone": "UTC", "instruction": "Expired",
         "schedule_json": json.dumps({"kind":"daily","time":"09:00","until":"2027-01-30"}),
         "actions_json": "[]", "next_run_at": datetime(2027,1,28,9)},
        {"schedule_id": "catchup", "user_id": 3, "timezone": "UTC", "instruction": "Current",
         "schedule_json": json.dumps({"kind":"daily","time":"09:00"}),
         "actions_json": "[]", "next_run_at": datetime(2027,1,1,9)},
    ]
    statements = []
    class Cursor:
        def execute(self, sql, args):
            statements.append((sql,args))
        def fetchone(self):
            return (True,) if "pg_try_advisory_lock" in statements[-1][0] else ("run",)
        def fetchall(self):
            return rows
        def close(self):
            pass
    class Connection:
        def cursor(self):
            return Cursor()
        def commit(self):
            pass
        def rollback(self):
            pass
        def close(self):
            pass
    monkeypatch.setattr(scheduler, "ensure_agent_scheduler_tables", lambda:None)
    monkeypatch.setattr(scheduler, "get_connection", Connection)
    claims = scheduler._claim_due_runs(now)
    assert [r["schedule_id"] for r in claims] == ["done", "catchup"]
    updates = [args for sql,args in statements if "UPDATE velia_agent_schedules" in sql]
    assert updates == [
        (None, datetime(2027,1,31,9), now, False, "done"),
        (now, "expired"),
        (datetime(2027,2,1,9),datetime(2027,1,1,9),now,True,"catchup"),
    ]
