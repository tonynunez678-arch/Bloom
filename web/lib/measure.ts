// Measurement helpers for check-ins. The pure functions at the top are unit
// tested in measure.test.ts; the browser-only parts are below them.

import { errorMessage } from "./api.ts";

// --- Pure helpers -----------------------------------------------------------

export const MAX_CHECKIN_DISTANCE_M = 50;

/** Great-circle distance in meters. */
export function distanceM(a: [number, number], b: [number, number]): number {
  const R = 6371000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b[0] - a[0]);
  const dLng = toRad(b[1] - a[1]);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a[0])) * Math.cos(toRad(b[0])) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

export function mbps(bytes: number, seconds: number): number {
  if (seconds <= 0) return 0;
  return (bytes * 8) / seconds / 1e6;
}

/**
 * Transfer sizes to try, smallest first. We stop as soon as one transfer takes
 * long enough to give a stable reading, so slow connections finish quickly
 * and fast ones still get a big enough sample.
 */
export const DOWNLOAD_SIZES = [250_000, 1_000_000, 4_000_000, 16_000_000];
export const UPLOAD_SIZES = [250_000, 1_000_000, 4_000_000];
export const MIN_SAMPLE_SECONDS = 1.5;

export async function rampedSpeed(
  sizes: number[],
  transfer: (bytes: number) => Promise<number>, // returns seconds taken
): Promise<number> {
  let best = 0;
  for (const size of sizes) {
    const seconds = await transfer(size);
    best = Math.max(best, mbps(size, seconds));
    if (seconds >= MIN_SAMPLE_SECONDS) break;
  }
  return best;
}

/**
 * Rough conversion from the microphone's digital level (dBFS) to sound level
 * (dB SPL). Real offsets differ by phone, so this is a starting point. Each
 * reading is stored with a device id so the server can correct per device
 * later.
 */
export const CALIBRATION_OFFSET_DB = 110;

/** Equivalent continuous level (Leq) of a set of sample frames, in dBFS. */
export function leqDbfs(frames: Float32Array[]): number {
  let sumSq = 0;
  let n = 0;
  for (const f of frames) {
    for (let i = 0; i < f.length; i++) sumSq += f[i] * f[i];
    n += f.length;
  }
  if (n === 0 || sumSq === 0) return -Infinity;
  return 10 * Math.log10(sumSq / n);
}

export function dbfsToSpl(dbfs: number, offset = CALIBRATION_OFFSET_DB): number {
  if (!Number.isFinite(dbfs)) return 0;
  return Math.min(140, Math.max(0, dbfs + offset));
}

export type NoiseBand = "quiet" | "moderate" | "loud";

// Same thresholds as api/app/scoring.py.
export function noiseBand(db: number): NoiseBand {
  if (db < 55) return "quiet";
  if (db < 70) return "moderate";
  return "loud";
}

// --- Browser-only -----------------------------------------------------------

export async function measureDownload(apiBase = "/api"): Promise<number> {
  return rampedSpeed(DOWNLOAD_SIZES, async (bytes) => {
    const t0 = performance.now();
    const res = await fetch(`${apiBase}/speedtest/download?bytes=${bytes}&r=${Math.random()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(await errorMessage(res, "Download test failed"));
    await res.arrayBuffer();
    return (performance.now() - t0) / 1000;
  });
}

export async function measureUpload(apiBase = "/api"): Promise<number> {
  return rampedSpeed(UPLOAD_SIZES, async (bytes) => {
    const payload = new Uint8Array(bytes);
    // crypto.getRandomValues fills at most 65,536 bytes per call.
    for (let i = 0; i < bytes; i += 65536) crypto.getRandomValues(payload.subarray(i, i + 65536));
    const t0 = performance.now();
    const res = await fetch(`${apiBase}/speedtest/upload`, { method: "POST", body: payload });
    if (!res.ok) throw new Error(await errorMessage(res, "Upload test failed"));
    await res.json();
    return (performance.now() - t0) / 1000;
  });
}

/**
 * Listen for `seconds` and return the average sound level in dB.
 * Only the number leaves this function: no audio is recorded or sent, and the
 * microphone is released as soon as the measurement ends.
 */
export async function measureNoise(seconds = 5, onLevel?: (db: number) => void): Promise<number> {
  const stream = await navigator.mediaDevices.getUserMedia({
    // Turn off processing that would flatten the level we're trying to measure.
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  const ctx = new AudioContext();
  try {
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const frames: Float32Array[] = [];
    const end = performance.now() + seconds * 1000;
    while (performance.now() < end) {
      const frame = new Float32Array(analyser.fftSize);
      analyser.getFloatTimeDomainData(frame);
      frames.push(frame);
      onLevel?.(dbfsToSpl(leqDbfs([frame])));
      await new Promise((r) => setTimeout(r, 100));
    }
    return Math.round(dbfsToSpl(leqDbfs(frames)) * 10) / 10;
  } finally {
    stream.getTracks().forEach((t) => t.stop());
    await ctx.close();
  }
}

/** A random id kept in this browser so readings can be normalized per device. */
export function deviceId(): string {
  const key = "bloom.deviceId";
  try {
    const existing = localStorage.getItem(key);
    if (existing) return existing;
    const id = crypto.randomUUID();
    localStorage.setItem(key, id);
    return id;
  } catch {
    return crypto.randomUUID();
  }
}

export function getPosition(): Promise<[number, number]> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error("This browser can't share its location."));
    navigator.geolocation.getCurrentPosition(
      (p) => resolve([p.coords.latitude, p.coords.longitude]),
      () => reject(new Error("Location permission was denied.")),
      { enableHighAccuracy: true, timeout: 15000 },
    );
  });
}

/**
 * Shrink a photo in the browser before upload: faster on cafe Wi-Fi, and
 * drawing it onto a canvas drops all metadata (including GPS). The server
 * cleans it again anyway.
 */
export async function shrinkPhoto(file: File, maxSide = 1600): Promise<Blob> {
  // imageOrientation "from-image" applies the camera's rotation before we lose the metadata.
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  try {
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Couldn't read that photo."))), "image/jpeg", 0.85));
  } finally {
    bitmap.close();
  }
}
