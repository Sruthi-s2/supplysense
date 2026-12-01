"""The reminder schedule and aging buckets on their own (no database)."""

from app.modules.collections.services import bucket, stage_reached


def test_stage_reached_follows_the_schedule():
    assert [stage_reached(d) for d in (-10, -3, -1, 0, 6, 7, 13, 14, 29, 30, 90)] == [
        None, "before_due", "before_due", "due", "due", "overdue_7", "overdue_7", "overdue_14", "overdue_14",
        "overdue_30", "overdue_30"]


def test_aging_buckets():
    assert [bucket(d) for d in (-5, 0, 1, 7, 8, 14, 15, 30, 31)] == [
        "not_due", "not_due", "days_1_7", "days_1_7", "days_8_14", "days_8_14", "days_15_30", "days_15_30",
        "days_over_30"]
