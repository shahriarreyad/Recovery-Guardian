from src.monitoring import anomaly as a


def test_threshold_uses_max_of_min_rows_and_pct():
    assert a.threshold_for(3000, 50, 5) == 150      # 5% of 3000
    assert a.threshold_for(200, 50, 5) == 50        # min_rows dominates


def test_mass_delete_flags_only_above_threshold():
    found = a.rule_mass_change({"ENROLLMENTS": 300, "PAYMENTS": 10}, {"ENROLLMENTS": 3000, "PAYMENTS": 2000}, 50, 5)
    assert found == [("ENROLLMENTS", 300, 150)]


def test_failed_logins():
    assert a.rule_failed_logins({"admin": 5, "bob": 2}, 5) == [("admin", 5)]


def test_backup_streak():
    assert a.rule_backup_streak(["FAILED", "FAILED", "SUCCESS"], 2)
    assert not a.rule_backup_streak(["FAILED", "SUCCESS"], 2)
    assert not a.rule_backup_streak(["FAILED"], 2)


def test_burst_start_ignores_earlier_single_changes():
    from datetime import datetime, timedelta
    t0 = datetime(2026, 11, 7, 2, 0, 0, 500000)
    normal = [t0 - timedelta(seconds=70), t0 - timedelta(seconds=40)]      # ordinary deletes a minute earlier
    burst = [t0 + timedelta(microseconds=i) for i in range(249)]            # one DELETE statement
    assert a.burst_start(normal + burst) == t0
    assert a.burst_start([]) is None


def test_change_spike_needs_history():
    assert a.rule_change_spike(500, [10] * 5, 3, 20) == (False, None)
    spike, thr = a.rule_change_spike(500, [10, 12, 8, 11] * 10, 3, 20)
    assert spike and thr >= 20
    assert not a.rule_change_spike(15, [1] * 50, 3, 20)[0]
