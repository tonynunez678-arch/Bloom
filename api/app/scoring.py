"""Match scoring for Bloom.

Pure functions with no database access, so they are easy to test.

How a cafe gets a score for a mode:
1. Every report is weighted by how old it is (exponential decay with a
   per-attribute half-life) and by the reporter's reputation.
2. Outliers are dropped before averaging numeric readings.
3. Each attribute becomes a 0..1 value plus a 0..1 confidence.
4. Low-confidence attributes are pulled toward a neutral 0.5, so a cafe with
   no data is not ranked as if it were perfect or terrible.
5. The mode's preset weights combine the attributes into one score.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

# --- Tunables ---------------------------------------------------------------

# How quickly each kind of report goes stale.
HALF_LIFE_HOURS = {
    "wifi": 24 * 7,      # network speed changes slowly
    "noise": 3,          # crowd noise changes within hours
    "outlets": 24 * 30,  # outlets rarely move
    "seats": 1,          # seating changes fast...
    "vibe": 24 * 90,     # decor and lighting barely change
}
SEATS_EXPIRE_AFTER = timedelta(hours=2)  # ...and is ignored after 2 hours

# Sum of weights at which confidence reaches ~63%. Larger = needs more reports.
CONFIDENCE_SCALE = 1.5

WIFI_GOOD_MBPS = 50.0  # download speed treated as "perfect"

QUIET_MAX_DB = 55.0
MODERATE_MAX_DB = 70.0

AVAILABILITY_VALUE = {"none": 0.0, "few": 0.5, "plenty": 1.0}


class NoiseBand(str, Enum):
    quiet = "quiet"
    moderate = "moderate"
    loud = "loud"


def noise_band(db: float) -> NoiseBand:
    if db < QUIET_MAX_DB:
        return NoiseBand.quiet
    if db < MODERATE_MAX_DB:
        return NoiseBand.moderate
    return NoiseBand.loud


# --- Modes ------------------------------------------------------------------

@dataclass(frozen=True)
class Mode:
    key: str
    name: str
    description: str
    weights: dict[str, float]
    # Ideal noise level for this mode, in dB.
    target_db: float
    # Photo tags that count toward the "vibe" attribute.
    vibe_tags: tuple[str, ...]


MODES: dict[str, Mode] = {
    m.key: m
    for m in [
        Mode("focus", "Focus Bloom", "Fast Wi-Fi, quiet, outlets",
             {"wifi": 0.4, "quiet": 0.3, "outlets": 0.2, "vibe": 0.1},
             target_db=45, vibe_tags=("natural", "bright", "minimalist")),
        Mode("idea", "Idea Bloom", "Big tables, moderate buzz",
             {"seats": 0.3, "quiet": 0.25, "wifi": 0.2, "vibe": 0.25},
             target_db=62, vibe_tags=("natural", "industrial", "bright")),
        Mode("connection", "Connection Bloom",
             "Warm lighting, cozy, conversation-friendly noise",
             {"vibe": 0.5, "quiet": 0.3, "seats": 0.2},
             target_db=58, vibe_tags=("dim", "cozy")),
        Mode("slow", "Slow Bloom", "Dim light, soft music, comfy seats",
             {"vibe": 0.45, "quiet": 0.35, "seats": 0.2},
             target_db=50, vibe_tags=("dim", "cozy")),
    ]
}


# --- Inputs -----------------------------------------------------------------

@dataclass
class Report:
    """One check-in, as the scorer sees it."""
    created_at: datetime
    reputation: float = 1.0
    wifi_down_mbps: float | None = None
    noise_db: float | None = None
    outlets: str | None = None
    seats: str | None = None


@dataclass
class PhotoTags:
    created_at: datetime
    tags: dict[str, float]


@dataclass
class Attribute:
    value: float | None  # 0..1, None when there is no usable data
    confidence: float    # 0..1
    raw: float | None = None  # e.g. Mbps or dB, for display
    label: str | None = None  # e.g. "quiet"


@dataclass
class MatchResult:
    mode: str
    score: float  # 0..100
    attributes: dict[str, Attribute] = field(default_factory=dict)
    in_full_bloom: bool = False


# --- Helpers ----------------------------------------------------------------

def decay_weight(age: timedelta, half_life_hours: float) -> float:
    hours = max(age.total_seconds() / 3600.0, 0.0)
    return 0.5 ** (hours / half_life_hours)


def confidence(total_weight: float) -> float:
    return 1.0 - math.exp(-total_weight / CONFIDENCE_SCALE)


def drop_outliers(values: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop (value, weight) pairs more than 3 scaled MADs from the median.

    Only applied once there are at least 5 readings; with fewer we cannot tell
    an outlier from a real change.
    """
    if len(values) < 5:
        return values
    nums = [v for v, _ in values]
    med = statistics.median(nums)
    mad = statistics.median(abs(v - med) for v in nums) * 1.4826
    if mad == 0:
        return [(v, w) for v, w in values if v == med] or values
    return [(v, w) for v, w in values if abs(v - med) <= 3 * mad]


def weighted_mean(pairs: list[tuple[float, float]]) -> tuple[float | None, float]:
    total = sum(w for _, w in pairs)
    if total <= 0:
        return None, 0.0
    return sum(v * w for v, w in pairs) / total, total


def _collect(reports, now, attr, half_life, expire=None):
    pairs = []
    for r in reports:
        v = getattr(r, attr)
        if v is None:
            continue
        age = now - r.created_at
        if expire is not None and age > expire:
            continue
        pairs.append((v, decay_weight(age, half_life) * r.reputation))
    return pairs


# --- Attribute estimates ----------------------------------------------------

def estimate_attributes(reports: list[Report], photos: list[PhotoTags],
                        mode: Mode, now: datetime | None = None) -> dict[str, Attribute]:
    now = now or datetime.now(timezone.utc)
    out: dict[str, Attribute] = {}

    # Wi-Fi
    pairs = drop_outliers(_collect(reports, now, "wifi_down_mbps", HALF_LIFE_HOURS["wifi"]))
    mbps, w = weighted_mean(pairs)
    out["wifi"] = Attribute(
        None if mbps is None else min(mbps / WIFI_GOOD_MBPS, 1.0), confidence(w), raw=mbps)

    # Noise -> "quiet" fit for this mode (closeness to the mode's target dB)
    pairs = drop_outliers(_collect(reports, now, "noise_db", HALF_LIFE_HOURS["noise"]))
    db, w = weighted_mean(pairs)
    out["quiet"] = Attribute(
        None if db is None else max(0.0, 1.0 - abs(db - mode.target_db) / 25.0),
        confidence(w), raw=db, label=None if db is None else noise_band(db).value)

    # Outlets and seats (categorical -> 0/0.5/1)
    for attr, expire in (("outlets", None), ("seats", SEATS_EXPIRE_AFTER)):
        raw_pairs = _collect(reports, now, attr, HALF_LIFE_HOURS[attr], expire)
        pairs = [(AVAILABILITY_VALUE[v], w) for v, w in raw_pairs]
        val, w = weighted_mean(pairs)
        label = None
        if val is not None:
            label = "plenty" if val >= 0.75 else "few" if val >= 0.25 else "none"
        out[attr] = Attribute(val, confidence(w), label=label)

    # Vibe from photo tags
    pairs = []
    for p in photos:
        if not p.tags:
            continue
        fit = max((p.tags.get(t, 0.0) for t in mode.vibe_tags), default=0.0)
        pairs.append((fit, decay_weight(now - p.created_at, HALF_LIFE_HOURS["vibe"])))
    val, w = weighted_mean(pairs)
    out["vibe"] = Attribute(val, confidence(w))

    return out


def score(reports: list[Report], photos: list[PhotoTags], mode_key: str,
          now: datetime | None = None) -> MatchResult:
    mode = MODES[mode_key]
    attrs = estimate_attributes(reports, photos, mode, now)
    total = 0.0
    for name, weight in mode.weights.items():
        a = attrs[name]
        value = 0.5 if a.value is None else a.value
        # Shrink toward neutral when we're unsure.
        total += weight * (a.confidence * value + (1 - a.confidence) * 0.5)
    pct = round(total * 100, 1)
    overall_conf = sum(mode.weights[n] * attrs[n].confidence for n in mode.weights)
    return MatchResult(mode=mode_key, score=pct, attributes=attrs,
                       in_full_bloom=pct >= 80 and overall_conf >= 0.5)
