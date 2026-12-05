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
  attributes: Record<AttributeName, Attribute>;
};

export async function searchCafes(params: {
  lat: number;
  lng: number;
  mode: ModeKey;
  radiusM: number;
}): Promise<CafeResult[]> {
  const q = new URLSearchParams({
    lat: String(params.lat),
    lng: String(params.lng),
    mode: params.mode,
    radius_m: String(params.radiusM),
    limit: "50",
  });
  const res = await fetch(`/api/cafes?${q}`);
  if (!res.ok) throw new Error(`Search failed (${res.status})`);
  const body = await res.json();
  return body.results as CafeResult[];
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
