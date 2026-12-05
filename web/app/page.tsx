"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  MODES, describe, formatDistance, hasNoReports, searchCafes, searchText,
  type AttributeName, type CafeResult, type Discovery, type ModeKey, type TextSearch,
} from "@/lib/api";
import { fetchMe, gardenIds, setSaved, type Me } from "@/lib/auth";
import { useLiveCafes } from "@/lib/live";

// Leaflet touches `window`, so the map only renders in the browser.
const CafeMap = dynamic(() => import("@/components/CafeMap"), {
  ssr: false,
  loading: () => <div className="status">Loading map…</div>,
});

// Used only when the browser can't or won't share a location.
const FALLBACK_CENTER: [number, number] = [37.3352, -121.8811];
const FALLBACK_NAME = "downtown San Jose";
const RADIUS_M = 5000;
// Scores fade as reports age, so refresh the list now and then even without news,
// and more often when live updates aren't available on this connection.
const REFRESH_MS = 5 * 60 * 1000;
const REFRESH_WITHOUT_LIVE_MS = 60 * 1000;

const ATTRS_BY_MODE: Record<ModeKey, AttributeName[]> = {
  focus: ["wifi", "quiet", "outlets", "vibe"],
  idea: ["seats", "quiet", "wifi", "vibe"],
  connection: ["vibe", "quiet", "seats"],
  slow: ["vibe", "quiet", "seats"],
};

const ATTR_LABEL: Record<AttributeName, string> = {
  wifi: "Wi-Fi", quiet: "Noise", outlets: "Outlets", seats: "Seats", vibe: "Vibe",
};

// Where the list and map are centered.
type Area =
  | { kind: "locating" }
  | { kind: "you"; at: [number, number] }
  | { kind: "place"; at: [number, number]; name: string }
  | { kind: "fallback"; at: [number, number]; reason: string };

function locationError(err: GeolocationPositionError | null): string {
  if (!err) return "This browser can't share its location.";
  if (err.code === err.PERMISSION_DENIED) return "Location is turned off for Bloom.";
  if (err.code === err.TIMEOUT) return "Finding your location took too long.";
  return "Your location isn't available right now.";
}

export default function Home() {
  const [mode, setMode] = useState<ModeKey>("focus");
  const [area, setArea] = useState<Area>({ kind: "locating" });
  const [cafes, setCafes] = useState<CafeResult[] | null>(null);
  const [discovery, setDiscovery] = useState<Discovery | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [pendingSelect, setPendingSelect] = useState<number | null>(null);
  const cardRefs = useRef(new Map<number, HTMLElement>());

  // Search box: typing filters the list; Enter searches cafes and places.
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<TextSearch | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  // Signed-in user and the cafes in their garden.
  const [me, setMe] = useState<Me | null>(null);
  const [saved, setSavedIds] = useState<Set<number>>(new Set());
  useEffect(() => {
    fetchMe().then((m) => { setMe(m); if (m) gardenIds().then(setSavedIds); });
  }, []);
  const toggleSaved = async (id: number) => {
    const next = !saved.has(id);
    setSavedIds((s) => { const n = new Set(s); if (next) n.add(id); else n.delete(id); return n; });
    try { await setSaved(id, next); }
    catch { setSavedIds((s) => { const n = new Set(s); if (next) n.delete(id); else n.add(id); return n; }); }
  };

  const locate = useCallback(() => {
    setArea({ kind: "locating" });
    if (!navigator.geolocation) {
      setArea({ kind: "fallback", at: FALLBACK_CENTER, reason: locationError(null) });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => setArea({ kind: "you", at: [p.coords.latitude, p.coords.longitude] }),
      (err) => setArea({ kind: "fallback", at: FALLBACK_CENTER, reason: locationError(err) }),
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 5 * 60 * 1000 },
    );
  }, []);

  // Open on the user's location.
  useEffect(() => { locate(); }, [locate]);

  const center = area.kind === "locating" ? null : area.at;

  useEffect(() => {
    if (!center) return;
    let cancelled = false;
    setError(null);
    setCafes(null);
    searchCafes({ lat: center[0], lng: center[1], mode, radiusM: RADIUS_M })
      .then((r) => { if (!cancelled) { setCafes(r.results); setDiscovery(r.discovery); } })
      .catch((e: Error) => { if (!cancelled) setError(e.message); });
    return () => { cancelled = true; };
    // center is derived from area; depend on its coordinates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, center?.[0], center?.[1]]);

  // Quiet refresh: keep the current list on screen while new scores load.
  const [liveOk, setLiveOk] = useState(true);
  useEffect(() => {
    if (!center) return;
    const timer = setInterval(() => {
      searchCafes({ lat: center[0], lng: center[1], mode, radiusM: RADIUS_M })
        .then((r) => setCafes(r.results)).catch(() => { /* keep what we have */ });
    }, liveOk ? REFRESH_MS : REFRESH_WITHOUT_LIVE_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, center?.[0], center?.[1], liveOk]);

  // Live Bloom: when someone checks in at a cafe on screen, refresh just that card.
  const [freshIds, setFreshIds] = useState<Set<number>>(new Set());
  const liveNow = useLiveCafes(cafes?.map((c) => c.id) ?? [], async ({ cafe_id }) => {
    const res = await fetch(`/api/cafes/${cafe_id}?mode=${mode}`, { cache: "no-store" });
    if (!res.ok) return;
    const fresh = await res.json();
    setCafes((list) => list?.map((c) => c.id === cafe_id
      ? { ...c, score: fresh.score, in_full_bloom: fresh.in_full_bloom, attributes: fresh.attributes, photo_url: fresh.photo_url }
      : c) ?? null);
    setFreshIds((s) => new Set(s).add(cafe_id));
    setTimeout(() => setFreshIds((s) => { const n = new Set(s); n.delete(cafe_id); return n; }), 4000);
  });
  useEffect(() => { setLiveOk(liveNow); }, [liveNow]);

  const select = useCallback((id: number) => {
    setSelectedId(id);
    cardRefs.current.get(id)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, []);

  // After jumping to a cafe from search, select it once the new list arrives.
  useEffect(() => {
    if (pendingSelect !== null && cafes?.some((c) => c.id === pendingSelect)) {
      select(pendingSelect);
      setPendingSelect(null);
    }
  }, [cafes, pendingSelect, select]);

  const submitSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (q.length < 2) return;
    setSearching(true);
    setSearchError(null);
    try {
      setResults(await searchText(q, center));
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : String(err));
    } finally {
      setSearching(false);
    }
  };

  const closeSearch = () => { setResults(null); setSearchError(null); setQuery(""); };

  const goToCafe = (id: number, at: [number, number], name: string) => {
    closeSearch();
    if (cafes?.some((c) => c.id === id)) { select(id); return; }
    setPendingSelect(id);
    setArea({ kind: "place", at, name });
  };

  const goToPlace = (at: [number, number], name: string) => {
    closeSearch();
    setSelectedId(null);
    setArea({ kind: "place", at, name });
  };

  const needle = query.trim().toLowerCase();
  const shown = cafes && needle && !results ? cafes.filter((c) => c.name.toLowerCase().includes(needle)) : cafes;

  const heading =
    area.kind === "locating" ? "Finding your location…"
      : area.kind === "you" ? "Cafes near you"
        : area.kind === "place" ? `Cafes near ${area.name}`
          : `Cafes near ${FALLBACK_NAME}`;

  return (
    <div className="app">
      <header className="header">
        <span className="logo">Bloom</span>
        <span className="tagline">Find where you bloom.</span>
        <form className="search" role="search" onSubmit={submitSearch}>
          <input
            type="search"
            value={query}
            onChange={(e) => { setQuery(e.target.value); setResults(null); setSearchError(null); }}
            onKeyDown={(e) => { if (e.key === "Escape") closeSearch(); }}
            placeholder="Search cafes or places"
            aria-label="Search cafes or places"
            maxLength={100}
          />
          <button type="submit" disabled={searching || query.trim().length < 2}>{searching ? "…" : "Search"}</button>
          {(results || searchError) && (
            <div className="search-results" role="listbox">
              {searchError && <p className="error">{searchError}</p>}
              {results && results.cafes.length > 0 && (
                <>
                  <p className="search-group">Cafes</p>
                  {results.cafes.map((c) => (
                    <button type="button" key={`c${c.id}`} className="search-item" onClick={() => goToCafe(c.id, [c.lat, c.lng], c.name)}>
                      <span>{c.name}</span>
                      <small>{[c.distance_m !== null ? formatDistance(c.distance_m) : null, c.address].filter(Boolean).join(" · ")}</small>
                    </button>
                  ))}
                </>
              )}
              {results && results.places.length > 0 && (
                <>
                  <p className="search-group">Places</p>
                  {results.places.map((p, i) => (
                    <button type="button" key={`p${i}`} className="search-item" onClick={() => goToPlace([p.lat, p.lng], p.name)}>
                      <span>{p.name}</span>
                      <small>{p.detail}</small>
                    </button>
                  ))}
                </>
              )}
              {results && results.places_status === "busy" && (
                <p className="search-note">Place search is busy. Try again in a second.</p>
              )}
              {results && results.places_status === "failed" && (
                <p className="search-note">Couldn&apos;t search places right now. Cafe names still work.</p>
              )}
              {results && results.cafes.length === 0 && results.places.length === 0 && results.places_status !== "busy" && results.places_status !== "failed" && (
                <p className="search-note">Nothing found for &ldquo;{query.trim()}&rdquo;.</p>
              )}
            </div>
          )}
        </form>
        <button className="locate" onClick={() => { closeSearch(); locate(); }} disabled={area.kind === "locating"}>
          Near me
        </button>
        {me
          ? <Link className="account-link" href="/garden">Your garden</Link>
          : <Link className="account-link" href="/signin">Sign in</Link>}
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
          <h1 className="list-heading">{heading}</h1>
          {area.kind === "fallback" && (
            <p className="status">{area.reason} Showing {FALLBACK_NAME}; search for a place to look somewhere else.</p>
          )}
          {error && <p className="status error">{error}</p>}
          {area.kind !== "locating" && cafes === null && !error && <p className="status">Finding cafes…</p>}
          {discovery?.status === "fetched" && discovery.added > 0 && (
            <p className="status discovery">Found {discovery.added} new {discovery.added === 1 ? "cafe" : "cafes"} nearby.</p>
          )}
          {discovery?.status === "failed" && (
            <p className="status">Couldn&apos;t reach OpenStreetMap to look for more cafes here, so this shows the cafes Bloom already knows. It will try again in a few minutes.</p>
          )}
          {discovery?.status === "partial" && (
            <p className="status">Part of this area couldn&apos;t be loaded from OpenStreetMap yet, so a few cafes may be missing. Bloom will try again in a few minutes.</p>
          )}
          {discovery?.status === "limited" && (
            <p className="status">Bloom has looked up a lot of new areas recently, so this shows the cafes it already knows. Try again in a bit.</p>
          )}
          {cafes?.length === 0 && <p className="status">No cafes found within {RADIUS_M / 1000} km.</p>}
          {needle && !results && cafes && shown?.length === 0 && (
            <p className="status">No cafes here match &ldquo;{query.trim()}&rdquo;. Press Search to look further.</p>
          )}
          {shown?.map((c) => {
            const noReports = hasNoReports(c);
            return (
              <article
                key={c.id}
                ref={(el) => { if (el) cardRefs.current.set(c.id, el); else cardRefs.current.delete(c.id); }}
                className={freshIds.has(c.id) ? "card fresh" : "card"}
                aria-current={c.id === selectedId}
                tabIndex={0}
                onClick={() => setSelectedId(c.id)}
                onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) setSelectedId(c.id); }}
              >
                {c.photo_url && <img className="card-photo" src={`/api${c.photo_url}`} alt={`Inside ${c.name}`} loading="lazy" />}
                <div className="card-top">
                  <span className="card-name">{c.name}</span>
                  {freshIds.has(c.id) && <span className="fresh-badge" role="status">Just updated</span>}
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
                  {me
                    ? <button className="save-btn" aria-pressed={saved.has(c.id)}
                        onClick={(e) => { e.stopPropagation(); toggleSaved(c.id); }}>
                        {saved.has(c.id) ? "Saved" : "Save"}
                      </button>
                    : <Link className="save-btn" href="/signin?next=/" onClick={(e) => e.stopPropagation()}>Save</Link>}
                </div>
              </article>
            );
          })}
          {cafes !== null && (
            <footer className="list-footer">
              <p>Missing a cafe? <Link href="/add">Add it</Link> · <Link href="/growth">Growth Rings</Link></p>
              <p className="attribution">
                Cafe and place data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors</a>
              </p>
            </footer>
          )}
        </section>
        <section className="map" aria-label="Map">
          {center
            ? <CafeMap center={center} centerLabel={area.kind === "you" ? "You are here" : heading.replace("Cafes near ", "")}
                cafes={shown ?? []} selectedId={selectedId} onSelect={select} />
            : <div className="status map-wait">Finding your location…</div>}
        </section>
      </main>
    </div>
  );
}
