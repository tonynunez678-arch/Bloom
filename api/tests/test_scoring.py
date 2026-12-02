from datetime import datetime, timedelta, timezone

import pytest

from app.scoring import (
    MODES, PhotoTags, Report, decay_weight, drop_outliers, noise_band, score,
)

NOW = datetime(2026, 12, 2, 14, 0, tzinfo=timezone.utc)


def ago(**kw):
    return NOW - timedelta(**kw)


def test_mode_weights_sum_to_one():
    for mode in MODES.values():
        assert sum(mode.weights.values()) == pytest.approx(1.0)


def test_decay_halves_at_half_life():
    assert decay_weight(timedelta(hours=3), 3) == pytest.approx(0.5)
    assert decay_weight(timedelta(0), 3) == 1.0


def test_noise_bands():
    assert noise_band(40).value == "quiet"
    assert noise_band(60).value == "moderate"
    assert noise_band(80).value == "loud"


def test_no_data_is_neutral():
    r = score([], [], "focus", NOW)
    assert r.score == 50.0
    assert not r.in_full_bloom


def test_fast_quiet_cafe_beats_slow_loud_cafe_for_focus():
    good = [Report(ago(minutes=10), wifi_down_mbps=120, noise_db=44, outlets="plenty")] * 4
    bad = [Report(ago(minutes=10), wifi_down_mbps=3, noise_db=78, outlets="none")] * 4
    assert score(good, [], "focus", NOW).score > score(bad, [], "focus", NOW).score


def test_recent_reports_outweigh_old_ones():
    reports = [
        Report(ago(hours=12), noise_db=80),   # old and loud
        Report(ago(minutes=5), noise_db=45),  # fresh and quiet
    ]
    attrs = score(reports, [], "focus", NOW).attributes
    assert attrs["quiet"].label == "quiet"


def test_seat_reports_expire_after_two_hours():
    r = score([Report(ago(hours=3), seats="plenty")], [], "idea", NOW)
    assert r.attributes["seats"].value is None
    assert r.attributes["seats"].confidence == 0


def test_low_reputation_counts_less():
    trusted = Report(ago(minutes=1), wifi_down_mbps=100, reputation=1.0)
    spammer = Report(ago(minutes=1), wifi_down_mbps=1, reputation=0.05)
    attrs = score([trusted, spammer], [], "focus", NOW).attributes
    assert attrs["wifi"].raw > 90


def test_outliers_dropped():
    pairs = [(50, 1), (52, 1), (49, 1), (51, 1), (500, 1)]
    assert (500, 1) not in drop_outliers(pairs)
    # Too few readings to judge: keep everything.
    assert drop_outliers([(50, 1), (500, 1)]) == [(50, 1), (500, 1)]


def test_dim_cozy_photos_favor_connection_mode():
    photos = [PhotoTags(ago(days=1), {"dim": 0.9, "cozy": 0.85, "bright": 0.1})] * 3
    conn = score([], photos, "connection", NOW).attributes["vibe"].value
    focus = score([], photos, "focus", NOW).attributes["vibe"].value
    assert conn > focus


def test_in_full_bloom_needs_high_score_and_confidence():
    reports = [Report(ago(minutes=5), wifi_down_mbps=100, noise_db=45, outlets="plenty")] * 6
    photos = [PhotoTags(ago(days=1), {"bright": 0.9, "minimalist": 0.8})] * 3
    assert score(reports, photos, "focus", NOW).in_full_bloom
