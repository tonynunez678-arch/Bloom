export type ModeKey = "focus" | "idea" | "connection" | "slow";

export const MODES: { key: ModeKey; name: string; blurb: string }[] = [
  { key: "focus", name: "Focus Bloom", blurb: "Fast Wi-Fi, quiet, outlets" },
  { key: "idea", name: "Idea Bloom", blurb: "Big tables, moderate buzz" },
  { key: "connection", name: "Connection Bloom", blurb: "Warm light, cozy, easy to talk" },
  { key: "slow", name: "Slow Bloom", blurb: "Dim light, soft music, comfy seats" },
];

export type Attribute = {
  value: number | null;
  confidence: number;
  raw: number | null;
  label: string | null;
};

export type AttributeName = "wifi" | "quiet" | "outlets" | "seats" | "vibe";

export type CafeResult = {
  id: number;
  name: string;
  address: string | null;
  lat: number;
  lng: number;
  distance_m: number;
  score: number;
  in_full_bloom: boolean;
  photo_url: string | null;
  // seed: hand-picked; osm: found on OpenStreetMap; user: added by a Bloom user
  source: "seed" | "osm" | "user";
  attributes: Record<AttributeName, Attribute>;
};

export type Discovery = {
  // fetched: looked up new cafes on OpenStreetMap; cached: area checked recently;
  // failed: OpenStreetMap unreachable; skipped: search area too large;
  // limited: too many lookups recently (rate limit)
  // partial: most of the area loaded, part of it failed recently
  status: "fetched" | "cached" | "failed" | "partial" | "skipped" | "limited";
  added: number;
};

/** The API's error message (e.g. "Too many requests. Please try again in about 3 minutes."), or a fallback. */
export async function errorMessage(res: Response, fallback: string): Promise<string> {
  const body = await res.json().catch(() => null);
  return typeof body?.detail === "string" ? body.detail : `${fallback} (${res.status})`;
}

export async function searchCafes(params: {
  lat: number;
  lng: number;
  mode: ModeKey;
  radiusM: number;
}): Promise<{ results: CafeResult[]; discovery: Discovery }> {
  const q = new URLSearchParams({
    lat: String(params.lat),
    lng: String(params.lng),
    mode: params.mode,
    radius_m: String(params.radiusM),
    limit: "50",
  });
  const res = await fetch(`/api/cafes?${q}`);
  if (!res.ok) throw new Error(await errorMessage(res, "Search failed"));
  return res.json();
}

/** True when nobody has reported anything about this cafe recently. */
export function hasNoReports(c: CafeResult): boolean {
  return Object.values(c.attributes).every((a) => a.value === null || a.confidence < MIN_CONFIDENCE);
}

// Below this confidence we say "no recent reports" instead of showing a value.
export const MIN_CONFIDENCE = 0.15;

export function describe(name: AttributeName, a: Attribute): string | null {
  if (a.value === null || a.confidence < MIN_CONFIDENCE) return null;
  switch (name) {
    case "wifi":
      return a.raw === null ? null : `${Math.round(a.raw)} Mbps`;
    case "quiet":
      return a.label;
    case "outlets":
    case "seats":
      return a.label;
    case "vibe":
      return `${Math.round(a.value * 100)}% match`;
  }
}

export function formatDistance(m: number): string {
  return m < 1000 ? `${m} m` : `${(m / 1609.34).toFixed(1)} mi`;
}

export type CafeMatch = { id: number; name: string; address: string | null; lat: number; lng: number; distance_m: number | null };
export type PlaceMatch = { name: string; detail: string; lat: number; lng: number; kind: string };
export type TextSearch = {
  cafes: CafeMatch[];
  places: PlaceMatch[];
  // ok/cached: places looked up; busy: too many place searches this second; failed: lookup failed
  places_status: "ok" | "cached" | "busy" | "failed";
};

/** The search box: cafes by name (nearest first) and places to move the map to. */
export async function searchText(q: string, near: [number, number] | null): Promise<TextSearch> {
  const params = new URLSearchParams({ q });
  if (near) { params.set("lat", String(near[0])); params.set("lng", String(near[1])); }
  const res = await fetch(`/api/search?${params}`);
  if (!res.ok) throw new Error(await errorMessage(res, "Search failed"));
  return res.json();
}
