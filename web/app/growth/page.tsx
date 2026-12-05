"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import WeeklyColumns from "@/components/WeeklyColumns";

type Speed = { searches: number; p50_ms: number | null; p95_ms: number | null };
type Summary = {
  weekly: { week: string; checkins: number; active_people: number }[];
  freshness: { cafes_with_reports: number; median_age_hours: number | null; share_reported_last_24h: number | null };
  search_speed: { known_area?: Speed; new_area?: Speed };
  photos: { tagged: number; waiting: number; failed: number; median_tagging_seconds: number | null };
  cafes: { total: number; hand_picked: number; from_openstreetmap: number; added_by_users: number; with_any_report: number };
  accounts: number;
};

function compact(n: number): string {
  return n >= 10000 ? `${(n / 1000).toFixed(n >= 100000 ? 0 : 1)}K` : n.toLocaleString();
}

function hours(h: number | null): string {
  if (h === null) return "–";
  if (h < 1) return `${Math.round(h * 60)} min`;
  if (h < 48) return `${h.toFixed(h < 10 ? 1 : 0)} h`;
  return `${Math.round(h / 24)} days`;
}

function ms(v: number | null | undefined): string {
  if (v === null || v === undefined) return "–";
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <strong className="tile-value">{value}</strong>
      {note && <span className="tile-note">{note}</span>}
    </div>
  );
}

export default function GrowthPage() {
  const [s, setS] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/metrics/summary", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`Couldn't load metrics (${r.status})`))))
      .then(setS)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="checkin growth">
      <nav className="checkin-nav"><Link href="/" className="logo">Bloom</Link></nav>
      <header className="checkin-head">
        <p className="eyebrow">Growth Rings</p>
        <h1>How Bloom is growing</h1>
        <p className="muted">Totals only; nothing here identifies anyone.</p>
      </header>
      {error && <p className="error">{error}</p>}
      {!s && !error && <p className="status">Loading…</p>}
      {s && (
        <>
          <section className="charts">
            <WeeklyColumns title="Check-ins per week" unit="check-ins"
              points={s.weekly.map((w) => ({ week: w.week, value: w.checkins }))} />
            <WeeklyColumns title="Active people per week" unit="people"
              points={s.weekly.map((w) => ({ week: w.week, value: w.active_people }))} />
          </section>

          <h2 className="growth-title">Freshness</h2>
          <section className="tiles">
            <Tile label="Median age of newest report" value={hours(s.freshness.median_age_hours)}
              note={`across ${s.freshness.cafes_with_reports} cafes with reports`} />
            <Tile label="Cafes reported on in the last 24 hours"
              value={s.freshness.share_reported_last_24h === null ? "–" : `${Math.round(s.freshness.share_reported_last_24h * 100)}%`} />
          </section>

          <h2 className="growth-title">Search speed, last 7 days</h2>
          <section className="tiles">
            <Tile label="Known area, typical" value={ms(s.search_speed.known_area?.p50_ms)}
              note={`slowest 5%: ${ms(s.search_speed.known_area?.p95_ms)} · ${s.search_speed.known_area?.searches ?? 0} searches`} />
            <Tile label="New area (asks OpenStreetMap), typical" value={ms(s.search_speed.new_area?.p50_ms)}
              note={`slowest 5%: ${ms(s.search_speed.new_area?.p95_ms)} · ${s.search_speed.new_area?.searches ?? 0} searches`} />
          </section>

          <h2 className="growth-title">Cafes and photos</h2>
          <section className="tiles">
            <Tile label="Cafes" value={compact(s.cafes.total)}
              note={`${s.cafes.hand_picked} hand-picked · ${s.cafes.from_openstreetmap} from OpenStreetMap · ${s.cafes.added_by_users} added by people`} />
            <Tile label="Cafes with any report" value={compact(s.cafes.with_any_report)} />
            <Tile label="Photos tagged" value={compact(s.photos.tagged)}
              note={`${s.photos.waiting} waiting · ${s.photos.failed} failed · typical wait ${s.photos.median_tagging_seconds === null ? "–" : `${Math.round(s.photos.median_tagging_seconds)} s`}`} />
            <Tile label="Accounts" value={compact(s.accounts)} />
          </section>
          <p className="muted">
            Photo-tagging accuracy needs hand-labeled photos, so it isn&apos;t shown here. Measure it with
            {" "}<code>python -m scripts.eval_tagger labels.csv</code>.
          </p>
        </>
      )}
    </div>
  );
}
