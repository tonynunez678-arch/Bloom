"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  MODES, describe, formatDistance, hasNoReports, searchCafes,
  type AttributeName, type CafeResult, type Discovery, type ModeKey,
} from "@/lib/api";

// Leaflet touches `window`, so the map only renders in the browser.
const CafeMap = dynamic(() => import("@/components/CafeMap"), {
  ssr: false,
  loading: () => <div className="status">Loading map…</div>,
});

// Downtown San Jose, used until the browser shares a location.
const DEFAULT_CENTER: [number, number] = [37.3352, -121.8811];
const RADIUS_M = 5000;

const ATTRS_BY_MODE: Record<ModeKey, AttributeName[]> = {
  focus: ["wifi", "quiet", "outlets", "vibe"],
  idea: ["seats", "quiet", "wifi", "vibe"],
  connection: ["vibe", "quiet", "seats"],
  slow: ["vibe", "quiet", "seats"],
};

const ATTR_LABEL: Record<AttributeName, string> = {
  wifi: "Wi-Fi", quiet: "Noise", outlets: "Outlets", seats: "Seats", vibe: "Vibe",
};

export default function Home() {
  const [mode, setMode] = useState<ModeKey>("focus");
  const [center, setCenter] = useState<[number, number]>(DEFAULT_CENTER);
  const [cafes, setCafes] = useState<CafeResult[] | null>(null);
  const [discovery, setDiscovery] = useState<Discovery | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const cardRefs = useRef(new Map<number, HTMLElement>());

  useEffect(() => {
    let cancelled = false;
    setError(null);
    searchCafes({ lat: center[0], lng: center[1], mode, radiusM: RADIUS_M })
      .then((r) => { if (!cancelled) { setCafes(r.results); setDiscovery(r.discovery); } })
      .catch((e: Error) => { if (!cancelled) setError(e.message); });
    return () => { cancelled = true; };
  }, [mode, center]);

  const locate = () => {
    navigator.geolocation?.getCurrentPosition(
      (p) => setCenter([p.coords.latitude, p.coords.longitude]),
      () => setError("Couldn't get your location; showing downtown San Jose."),
    );
  };

  const selectFromMap = useCallback((id: number) => {
    setSelectedId(id);
    cardRefs.current.get(id)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, []);

  return (
    <div className="app">
      <header className="header">
        <span className="logo">Bloom</span>
        <span className="tagline">Find where you bloom.</span>
        <button className="locate" onClick={locate}>Use my location</button>
      </header>

      <nav className="modes" aria-label="Mode">
        {MODES.map((m) => (
          <button key={m.key} className="mode" aria-pressed={mode === m.key} onClick={() => setMode(m.key)}>
            {m.name}
            <small>{m.blurb}</small>
          </button>
        ))}
      </nav>

      <main className="main">
        <section className="list" aria-label="Cafes ranked by match">
          {error && <p className="status error">{error}</p>}
          {cafes === null && !error && <p className="status">Finding cafes…</p>}
          {discovery?.status === "fetched" && discovery.added > 0 && (
            <p className="status discovery">Found {discovery.added} new {discovery.added === 1 ? "cafe" : "cafes"} nearby.</p>
          )}
          {discovery?.status === "failed" && (
            <p className="status">Couldn&apos;t reach OpenStreetMap to look for new cafes, so this shows the cafes Bloom already knows.</p>
          )}
          {discovery?.status === "limited" && (
            <p className="status">Bloom has looked up a lot of new areas recently, so this shows the cafes it already knows. Try again in a bit.</p>
          )}
          {cafes?.length === 0 && <p className="status">No cafes found within {RADIUS_M / 1000} km.</p>}
          {cafes?.map((c) => {
            const noReports = hasNoReports(c);
            return (
            <article
              key={c.id}
              ref={(el) => { if (el) cardRefs.current.set(c.id, el); else cardRefs.current.delete(c.id); }}
              className="card"
              aria-current={c.id === selectedId}
              tabIndex={0}
              onClick={() => setSelectedId(c.id)}
              onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) setSelectedId(c.id); }}
            >
              {c.photo_url && <img className="card-photo" src={`/api${c.photo_url}`} alt={`Inside ${c.name}`} loading="lazy" />}
              <div className="card-top">
                <span className="card-name">{c.name}</span>
                {c.in_full_bloom && <span className="bloom-badge">In full bloom</span>}
                {/* With no reports the score is just the neutral default, so don't show it. */}
                <span className="card-score">{noReports ? "–" : Math.round(c.score)}</span>
              </div>
              <div className="card-meta">{[formatDistance(c.distance_m), c.address].filter(Boolean).join(" · ")}</div>
              {!noReports && <div className="bar" aria-hidden><span style={{ width: `${c.score}%` }} /></div>}
              <div className="chips">
                {noReports
                  ? <span className="chip unknown">No reports yet. Be the first!</span>
                  : ATTRS_BY_MODE[mode].map((name) => {
                      const text = describe(name, c.attributes[name]);
                      return (
                        <span key={name} className={text ? "chip" : "chip unknown"}>
                          {ATTR_LABEL[name]}: {text ?? "no recent reports"}
                        </span>
                      );
                    })}
              </div>
              <div className="card-actions">
                <Link className="plant-link" href={`/checkin/${c.id}`} onClick={(e) => e.stopPropagation()}>
                  Plant a bloom here
                </Link>
              </div>
            </article>
            );
          })}
          {cafes !== null && (
            <footer className="list-footer">
              <p>Missing a cafe? <Link href="/add">Add it</Link></p>
              <p className="attribution">
                Cafe data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>
              </p>
            </footer>
          )}
        </section>
        <section className="map" aria-label="Map">
          <CafeMap center={center} cafes={cafes ?? []} selectedId={selectedId} onSelect={selectFromMap} />
        </section>
      </main>
    </div>
  );
}
