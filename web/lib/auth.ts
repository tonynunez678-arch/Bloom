import { errorMessage } from "./api.ts";

export type Me = {
  id: number;
  username: string;
  reputation: number;
  blooms_planted: number;
  garden_size: number;
};

export type GardenCafe = { id: number; name: string; address: string | null; lat: number; lng: number; saved_at: string };

export async function fetchMe(): Promise<Me | null> {
  const res = await fetch("/api/me", { cache: "no-store" });
  if (!res.ok) return null;
  return res.json();
}

export async function authenticate(kind: "signin" | "signup", username: string, password: string): Promise<void> {
  const res = await fetch(`/api/auth/${kind}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error(await errorMessage(res, kind === "signin" ? "Couldn't sign in" : "Couldn't create the account"));
}

export async function signOut(): Promise<void> {
  await fetch("/api/auth/signout", { method: "POST" });
}

export async function gardenIds(): Promise<Set<number>> {
  const res = await fetch("/api/me/garden/ids", { cache: "no-store" });
  return new Set(res.ok ? await res.json() : []);
}

export async function listGarden(): Promise<GardenCafe[]> {
  const res = await fetch("/api/me/garden", { cache: "no-store" });
  if (!res.ok) throw new Error(await errorMessage(res, "Couldn't load your garden"));
  return res.json();
}

export async function setSaved(cafeId: number, saved: boolean): Promise<void> {
  const res = await fetch(`/api/me/garden/${cafeId}`, { method: saved ? "PUT" : "DELETE" });
  if (!res.ok) throw new Error(await errorMessage(res, "Couldn't update your garden"));
}

/** Plain-language trust level for a reputation multiplier. */
export function trustLabel(rep: number): string {
  if (rep >= 1.5) return "Highly trusted";
  if (rep >= 1.1) return "Trusted";
  if (rep >= 0.9) return "New gardener";
  return "Reports count less for now";
}
