"use client";

import { useState } from "react";

// One series of weekly counts as thin columns. Follows Bloom's chart rules:
// one hue (validated against the page surface), columns <= 24px with a
// 4px rounded top and square baseline, a hairline baseline, clean y ticks,
// only the latest week labeled, a tooltip on every column, and a table view.
const BAR = "#5a8f4e";      // passes the palette validator on #fffaf3 (brand sage #5f7d5a reads gray)
const INK = "#2b2118";
const MUTED = "#7d6c5e";
const GRID = "#e6d8c6";

type Point = { week: string; value: number };

function niceMax(max: number): number {
  if (max <= 4) return 4;
  const step = Math.pow(10, Math.floor(Math.log10(max)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * step >= max) return m * step;
  return 10 * step;
}

function weekLabel(iso: string): string {
  const d = new Date(iso + "T00:00:00");
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export default function WeeklyColumns({ title, unit, points }: { title: string; unit: string; points: Point[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 320, H = 150, left = 30, right = 8, top = 18, bottom = 22;
  const plotW = W - left - right, plotH = H - top - bottom;
  const max = niceMax(Math.max(0, ...points.map((p) => p.value)));
  const band = plotW / points.length;
  const barW = Math.min(24, band - 2);
  const y = (v: number) => top + plotH - (v / max) * plotH;
  const last = points.length - 1;

  return (
    <figure className="chart">
      <figcaption>{title}</figcaption>
      <div className="chart-plot">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}, last ${points.length} weeks`}>
          {[0, max / 2, max].map((t) => (
            <g key={t}>
              {t > 0 && <line x1={left} x2={W - right} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />}
              <text x={left - 6} y={y(t) + 3} textAnchor="end" fontSize={9} fill={MUTED}>{t.toLocaleString()}</text>
            </g>
          ))}
          {points.map((p, i) => {
            const x = left + i * band + (band - barW) / 2;
            const h = Math.max(0, y(0) - y(p.value));
            const r = Math.min(4, h);
            // 4px rounded top, square at the baseline.
            const d = h <= 0 ? "" : `M${x},${y(0)} V${y(p.value) + r} Q${x},${y(p.value)} ${x + r},${y(p.value)}
              H${x + barW - r} Q${x + barW},${y(p.value)} ${x + barW},${y(p.value) + r} V${y(0)} Z`;
            return (
              <g key={p.week}>
                {d && <path d={d} fill={BAR} opacity={hover === null || hover === i ? 1 : 0.55} />}
                {/* Hit target: the whole column slot, bigger than the bar. */}
                <rect x={left + i * band} y={top} width={band} height={plotH} fill="transparent" tabIndex={0}
                  aria-label={`Week of ${weekLabel(p.week)}: ${p.value} ${unit}`}
                  onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}
                  onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
                {i === last && (
                  <text x={x + barW / 2} y={y(p.value) - 5} textAnchor="middle" fontSize={10} fontWeight={600} fill={INK}>
                    {p.value.toLocaleString()}
                  </text>
                )}
                {(i === 0 || i === last) && (
                  <text x={x + barW / 2} y={H - 6} textAnchor="middle" fontSize={9} fill={MUTED}>
                    {i === last ? "This week" : weekLabel(p.week)}
                  </text>
                )}
              </g>
            );
          })}
          <line x1={left} x2={W - right} y1={y(0)} y2={y(0)} stroke={GRID} strokeWidth={1} />
        </svg>
        {hover !== null && (
          <div className="chart-tip" style={{ left: `${((left + hover * band + band / 2) / W) * 100}%` }}>
            <strong>{points[hover].value.toLocaleString()}</strong> {unit}
            <span>Week of {weekLabel(points[hover].week)}</span>
          </div>
        )}
      </div>
      <details className="chart-table">
        <summary>Show as table</summary>
        <table>
          <thead><tr><th>Week of</th><th>{unit[0].toUpperCase() + unit.slice(1)}</th></tr></thead>
          <tbody>{points.map((p) => <tr key={p.week}><td>{weekLabel(p.week)}</td><td>{p.value}</td></tr>)}</tbody>
        </table>
      </details>
    </figure>
  );
}
