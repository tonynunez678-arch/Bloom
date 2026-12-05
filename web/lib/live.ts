import { useEffect, useRef } from "react";

export type LiveEvent = { cafe_id: number; reason: "checkin" | "photo" };

/**
 * Live Bloom: get told when any of these cafes changes (someone checked in,
 * or a photo was added or tagged). Uses Server-Sent Events; the browser
 * reconnects on its own if the connection drops.
 */
export function useLiveCafes(cafeIds: number[], onUpdate: (e: LiveEvent) => void): void {
  const handler = useRef(onUpdate);
  handler.current = onUpdate;
  const key = [...cafeIds].sort((a, b) => a - b).join(",");

  useEffect(() => {
    if (!key || typeof EventSource === "undefined") return;
    const source = new EventSource(`/api/live?cafes=${key}`);
    source.addEventListener("update", (msg) => {
      try { handler.current(JSON.parse((msg as MessageEvent).data)); } catch { /* ignore bad events */ }
    });
    return () => source.close();
  }, [key]);
}
