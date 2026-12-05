"""Reputation: how much a user's reports count in scoring.

Each report is compared with what *other people* reported at the same cafe
around the same time. Agreeing with them earns a little trust; being far
off loses more. A report is only judged when at least MIN_OTHERS other
reports exist to compare with. Reputation starts at 1.0 and stays within
[MIN_REP, MAX_REP]. Anonymous reports count ANONYMOUS_WEIGHT.

    python -m app.reputation      # recompute everyone (the worker also does this)
"""
from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from datetime import timedelta

from .db import conn

log = logging.getLogger("bloom.reputation")

ANONYMOUS_WEIGHT = 0.5
START, MIN_REP, MAX_REP = 1.0, 0.2, 2.0
AGREE_BONUS, OUTLIER_PENALTY = 0.05, 0.25
MIN_OTHERS = 2
LOOKBACK = timedelta(days=90)

LEVEL = {"none": 0, "few": 1, "plenty": 2}


@dataclass(frozen=True)
class Rule:
    window: timedelta


RULES = {
    "noise_db": Rule(timedelta(hours=1)),
    "wifi_down_mbps": Rule(timedelta(days=3)),
    "seats": Rule(timedelta(minutes=30)),
    "outlets": Rule(timedelta(days=30)),
}


def judge(field: str, mine, others: list) -> str | None:
    """'agree', 'outlier', 'unsure', or None when there's too little to compare."""
    if len(others) < MIN_OTHERS:
        return None
    if field == "noise_db":
        gap = abs(mine - statistics.median(others))
        return "agree" if gap <= 8 else "outlier" if gap > 15 else "unsure"
    if field == "wifi_down_mbps":
        med = statistics.median(others)
        if med <= 0 or mine <= 0:
            return "unsure"
        ratio = mine / med
        return "agree" if 0.5 <= ratio <= 2 else "outlier" if ratio < 0.2 or ratio > 5 else "unsure"
    # seats / outlets: none < few < plenty
    gap = abs(LEVEL[mine] - statistics.median(LEVEL[o] for o in others))
    return "agree" if gap <= 1 else "outlier"


def score(verdicts: list[str]) -> float:
    rep = START + AGREE_BONUS * verdicts.count("agree") - OUTLIER_PENALTY * verdicts.count("outlier")
    return round(min(MAX_REP, max(MIN_REP, rep)), 3)


def verdicts_for(c, user_id: int) -> list[str]:
    out = []
    for field, rule in RULES.items():
        col = f"{field}::text" if field in ("seats", "outlets") else field
        rows = c.execute(
            f"""SELECT mine.{col} AS mine,
                       array_agg(other.{col}) FILTER (WHERE other.id IS NOT NULL) AS others
                FROM checkins mine
                LEFT JOIN checkins other
                  ON other.cafe_id = mine.cafe_id
                 AND other.{field} IS NOT NULL
                 AND other.created_at BETWEEN mine.created_at - %(w)s AND mine.created_at + %(w)s
                 -- only other people (anonymous reports from other devices count as other people)
                 AND other.user_id IS DISTINCT FROM mine.user_id
                 AND (other.device_id IS NULL OR mine.device_id IS NULL OR other.device_id <> mine.device_id)
                WHERE mine.user_id = %(u)s AND mine.{field} IS NOT NULL
                  AND mine.created_at > now() - %(lb)s
                GROUP BY mine.id, mine.{col}""",
            {"u": user_id, "w": rule.window, "lb": LOOKBACK}).fetchall()
        for r in rows:
            v = judge(field, r["mine"], r["others"] or [])
            if v:
                out.append(v)
    return out


def recompute(user_id: int) -> float:
    with conn() as c:
        rep = score(verdicts_for(c, user_id))
        c.execute("UPDATE users SET reputation = %s, reputation_at = now() WHERE id = %s", (rep, user_id))
    return rep


def recompute_all() -> int:
    with conn() as c:
        ids = [r["id"] for r in c.execute(
            "SELECT DISTINCT user_id AS id FROM checkins WHERE user_id IS NOT NULL").fetchall()]
    for uid in ids:
        recompute(uid)
    log.info("recomputed reputation for %s users", len(ids))
    return len(ids)


if __name__ == "__main__":
    from .db import close_pool
    logging.basicConfig(level=logging.INFO)
    try:
        print(f"Recomputed {recompute_all()} users")
    finally:
        close_pool()
