"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { fetchMe, type Me } from "@/lib/auth";
import {
  MAX_CHECKIN_DISTANCE_M, deviceId, distanceM, getPosition, measureDownload,
  measureNoise, measureUpload, noiseBand, shrinkPhoto,
} from "@/lib/measure";

type Cafe = { id: number; name: string; address: string | null; lat: number; lng: number };
type Availability = "none" | "few" | "plenty";
type Step<T> = { state: "idle" | "running" | "done" | "error"; value?: T; error?: string };

const LEVELS: Availability[] = ["none", "few", "plenty"];

function errorText(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}

export default function CheckinPage() {
  const { id } = useParams<{ id: string }>();
  const [cafe, setCafe] = useState<Cafe | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [position, setPosition] = useState<Step<[number, number]>>({ state: "idle" });
  const [wifi, setWifi] = useState<Step<{ down: number; up: number }>>({ state: "idle" });
  const [noise, setNoise] = useState<Step<number>>({ state: "idle" });
  const [liveDb, setLiveDb] = useState<number | null>(null);
  const [outlets, setOutlets] = useState<Availability | null>(null);
  const [seats, setSeats] = useState<Availability | null>(null);

  const [photo, setPhoto] = useState<{ blob: Blob; preview: string } | null>(null);
  const [photoError, setPhotoError] = useState<string | null>(null);

  const [submit, setSubmit] = useState<Step<{ photoFailed: string | null }>>({ state: "idle" });
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  useEffect(() => { fetchMe().then(setMe); }, []);

  useEffect(() => {
    fetch(`/api/cafes/${id}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status === 404 ? "Cafe not found." : `Error ${r.status}`))))
      .then(setCafe)
      .catch((e) => setLoadError(errorText(e)));
  }, [id]);

  const distance = cafe && position.value ? distanceM(position.value, [cafe.lat, cafe.lng]) : null;
  const closeEnough = distance !== null && distance <= MAX_CHECKIN_DISTANCE_M;
  const hasReport = wifi.state === "done" || noise.state === "done" || outlets !== null || seats !== null || photo !== null;
  const busy = wifi.state === "running" || noise.state === "running" || submit.state === "running";

  const locate = async () => {
    setPosition({ state: "running" });
    try { setPosition({ state: "done", value: await getPosition() }); }
    catch (e) { setPosition({ state: "error", error: errorText(e) }); }
  };

  const runSpeedTest = async () => {
    setWifi({ state: "running" });
    try {
      const down = await measureDownload();
      const up = await measureUpload();
      setWifi({ state: "done", value: { down, up } });
    } catch (e) {
      setWifi({ state: "error", error: errorText(e) });
    }
  };

  const runNoise = async () => {
    setNoise({ state: "running" });
    setLiveDb(null);
    try { setNoise({ state: "done", value: await measureNoise(5, setLiveDb) }); }
    catch (e) {
      const msg = e instanceof DOMException && e.name === "NotAllowedError"
        ? "Microphone permission was denied." : errorText(e);
      setNoise({ state: "error", error: msg });
    }
  };

  const pickPhoto = async (file: File | undefined) => {
    setPhotoError(null);
    if (!file) return;
    try {
      const blob = await shrinkPhoto(file);
      if (photo) URL.revokeObjectURL(photo.preview);
      setPhoto({ blob, preview: URL.createObjectURL(blob) });
    } catch {
      setPhotoError("Couldn't read that photo. Try a JPEG or PNG.");
    }
  };

  const uploadPhoto = async (checkinId: number): Promise<string | null> => {
    if (!photo) return null;
    const form = new FormData();
    form.append("checkin_id", String(checkinId));
    form.append("file", photo.blob, "photo.jpg");
    try {
      const res = await fetch(`/api/cafes/${id}/photos`, { method: "POST", body: form });
      if (res.ok) return null;
      const body = await res.json().catch(() => null);
      return typeof body?.detail === "string" ? body.detail : `Upload failed (${res.status})`;
    } catch (e) {
      return errorText(e);
    }
  };

  const plant = async () => {
    if (!position.value) return;
    setSubmit({ state: "running" });
    try {
      const res = await fetch(`/api/cafes/${id}/checkins`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lat: position.value[0],
          lng: position.value[1],
          wifi_down_mbps: wifi.value?.down ?? null,
          wifi_up_mbps: wifi.value?.up ?? null,
          noise_db: noise.value ?? null,
          device_id: deviceId(),
          outlets,
          seats,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : `Check-in failed (${res.status})`);
      }
      const { id: checkinId } = await res.json();
      // The check-in counts even if the photo doesn't make it.
      setSubmit({ state: "done", value: { photoFailed: await uploadPhoto(checkinId) } });
    } catch (e) {
      setSubmit({ state: "error", error: errorText(e) });
    }
  };

  if (loadError) return <Shell><p className="status error">{loadError}</p></Shell>;
  if (!cafe) return <Shell><p className="status">Loading…</p></Shell>;

  if (submit.state === "done") {
    return (
      <Shell>
        <section className="panel done">
          <h1>Bloom planted</h1>
          <p>Thanks! Your report for <strong>{cafe.name}</strong> is live, and helps the next person find their spot.</p>
          {photo && !submit.value?.photoFailed && <p className="muted">Your photo is being tagged for lighting and style.</p>}
          {submit.value?.photoFailed && <p className="error">Your photo didn&apos;t upload: {submit.value.photoFailed}</p>}
          {me === null && (
            <p className="muted">
              Anonymous blooms count half as much. <Link href={`/signin?new=1&next=/checkin/${id}`}>Create an account</Link> so your next ones count fully.
            </p>
          )}
          <Link className="primary" href="/">Back to cafes</Link>
        </section>
      </Shell>
    );
  }

  return (
    <Shell>
      <header className="checkin-head">
        <p className="eyebrow">Plant a bloom</p>
        <h1>{cafe.name}</h1>
        <p className="muted">{cafe.address}</p>
      </header>

      <section className="panel">
        <h2>1. Are you here?</h2>
        <p className="muted">Check-ins only count from within {MAX_CHECKIN_DISTANCE_M} m of the cafe.</p>
        {position.state !== "done" && (
          <button className="secondary" onClick={locate} disabled={position.state === "running"}>
            {position.state === "running" ? "Finding you…" : "Share my location"}
          </button>
        )}
        {position.error && <p className="error">{position.error}</p>}
        {distance !== null && (closeEnough
          ? <p className="ok">You&apos;re here ({Math.round(distance)} m away).</p>
          : <p className="error">You&apos;re {Math.round(distance)} m away. Get within {MAX_CHECKIN_DISTANCE_M} m to check in.
              {" "}<button className="link" onClick={locate}>Try again</button></p>)}
      </section>

      <section className="panel">
        <h2>2. Wi-Fi speed</h2>
        <p className="muted">Connect to the cafe&apos;s Wi-Fi first. Takes about 10 seconds.</p>
        {wifi.state === "done" && wifi.value
          ? <p className="reading">{wifi.value.down.toFixed(1)} <small>Mbps down</small> · {wifi.value.up.toFixed(1)} <small>Mbps up</small></p>
          : <button className="secondary" onClick={runSpeedTest} disabled={busy}>
              {wifi.state === "running" ? "Testing…" : "Run speed test"}
            </button>}
        {wifi.error && <p className="error">{wifi.error}</p>}
      </section>

      <section className="panel">
        <h2>3. Noise level</h2>
        <p className="muted">Listens for 5 seconds. Only the decibel number is saved; nothing is recorded.</p>
        {noise.state === "running" && (
          <div className="meter" aria-label="Live sound level">
            <span style={{ width: `${Math.min(100, ((liveDb ?? 0) / 90) * 100)}%` }} />
          </div>
        )}
        {noise.state === "done" && noise.value !== undefined
          ? <p className="reading">{Math.round(noise.value)} <small>dB · {noiseBand(noise.value)}</small></p>
          : <button className="secondary" onClick={runNoise} disabled={busy}>
              {noise.state === "running" ? "Listening…" : "Measure noise"}
            </button>}
        {noise.error && <p className="error">{noise.error}</p>}
      </section>

      <section className="panel">
        <h2>4. Outlets and seats</h2>
        <Choice label="Free outlets" value={outlets} onChange={setOutlets} />
        <Choice label="Open seats" value={seats} onChange={setSeats} />
      </section>

      <section className="panel">
        <h2>5. Photo <span className="optional">optional</span></h2>
        <p className="muted">One photo of the space helps others judge the lighting and vibe. Location data is removed.</p>
        {photo && <img className="photo-preview" src={photo.preview} alt="Your photo" />}
        <label className="secondary file-button">
          {photo ? "Choose a different photo" : "Add a photo"}
          <input type="file" accept="image/jpeg,image/png,image/webp" capture="environment"
            onChange={(e) => pickPhoto(e.target.files?.[0])} />
        </label>
        {photo && <button className="link remove" onClick={() => { URL.revokeObjectURL(photo.preview); setPhoto(null); }}>Remove</button>}
        {photoError && <p className="error">{photoError}</p>}
      </section>

      {submit.error && <p className="error">{submit.error}</p>}
      <button className="primary" onClick={plant} disabled={!closeEnough || !hasReport || busy}>
        {submit.state === "running" ? "Planting…" : "Plant a bloom"}
      </button>
      {distance === null && <p className="muted center">Share your location from the cafe to submit.</p>}
      {distance !== null && !closeEnough && <p className="muted center">Get within {MAX_CHECKIN_DISTANCE_M} m of the cafe to submit.</p>}
      {closeEnough && !hasReport && <p className="muted center">Add at least one reading to submit.</p>}
    </Shell>
  );
}

function Choice({ label, value, onChange }: {
  label: string; value: Availability | null; onChange: (v: Availability | null) => void;
}) {
  return (
    <div className="choice" role="group" aria-label={label}>
      <span>{label}</span>
      <div className="segmented">
        {LEVELS.map((l) => (
          <button key={l} aria-pressed={value === l} onClick={() => onChange(value === l ? null : l)}>{l}</button>
        ))}
      </div>
    </div>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="checkin">
      <nav className="checkin-nav"><Link href="/" className="logo">Bloom</Link></nav>
      {children}
    </div>
  );
}
