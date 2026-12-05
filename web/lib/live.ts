import { useEffect, useRef, useState } from "react";

export type LiveEvent = { cafe_id: number; reason: "checkin" | "photo" };

// Some connections can't carry a long-lived stream (for example a Cloudflare
// Quick Tunnel). If the stream fails this many times before it ever works,
// stop trying for the rest of the visit and let the page refresh on a timer.
const MAX_FAILED_TRIES = 3;
// A stream that connects but never delivers the "ready" event (a proxy
// buffering it) counts as failed after this long.
const READY_TIMEOUT_MS = 10_000;

let unavailable = false; // shared across the page, so a new cafe list doesn't retry

/**
 * Live Bloom: get told when any of these cafes changes (someone checked in,
 * or a photo was added or tagged). Uses Server-Sent Events. Returns whether
 * live updates are working; when they aren't, callers should refresh more often.
 */
export function useLiveCafes(cafeIds: number[], onUpdate: (e: LiveEvent) => void): boolean {
  const handler = useRef(onUpdate);
  handler.current = onUpdate;
  const [live, setLive] = useState(!unavailable);
  const key = [...cafeIds].sort((a, b) => a - b).join(",");

  useEffect(() => {
    if (!key || unavailable || typeof EventSource === "undefined") {
      if (typeof EventSource === "undefined") setLive(false);
      return;
    }
    let failures = 0;
    let ready = false;
    let source: EventSource | null = null;
    let readyTimer: ReturnType<typeof setTimeout> | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let closed = false;

    const giveUp = () => {
      unavailable = true;
      setLive(false);
      source?.close();
    };

    const fail = () => {
      source?.close();
      clearTimeout(readyTimer);
      if (closed) return;
      failures += 1;
      if (failures >= MAX_FAILED_TRIES) giveUp();
      else retryTimer = setTimeout(connect, 3000 * failures);
    };

    function connect() {
      ready = false;
      source = new EventSource(`/api/live?cafes=${key}`);
      readyTimer = setTimeout(() => { if (!ready) fail(); }, READY_TIMEOUT_MS);
      source.addEventListener("ready", () => {
        ready = true;
        failures = 0;
        clearTimeout(readyTimer);
        setLive(true);
      });
      source.addEventListener("update", (msg) => {
        try { handler.current(JSON.parse((msg as MessageEvent).data)); } catch { /* ignore bad events */ }
      });
      // We manage retries ourselves so a broken connection can't retry forever.
      source.onerror = () => { if (!ready) fail(); else { source?.close(); retryTimer = setTimeout(connect, 3000); } };
    }

    connect();
    return () => {
      closed = true;
      clearTimeout(readyTimer);
      clearTimeout(retryTimer);
      source?.close();
    };
  }, [key]);

  return live;
}
