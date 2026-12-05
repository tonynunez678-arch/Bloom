"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { getPosition } from "@/lib/measure";

export default function AddCafePage() {
  const router = useRouter();
  const [position, setPosition] = useState<[number, number] | null>(null);
  const [locating, setLocating] = useState(false);
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [existing, setExisting] = useState<{ id: number; message: string } | null>(null);
  const [saving, setSaving] = useState(false);

  const locate = async () => {
    setLocating(true);
    setError(null);
    try { setPosition(await getPosition()); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setLocating(false); }
  };

  const save = async () => {
    if (!position) return;
    setSaving(true);
    setError(null);
    setExisting(null);
    try {
      const res = await fetch("/api/cafes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, address: address.trim() || null, lat: position[0], lng: position[1] }),
      });
      const body = await res.json().catch(() => null);
      if (res.status === 409 && body?.detail?.cafe_id) {
        setExisting({ id: body.detail.cafe_id, message: body.detail.message });
        return;
      }
      if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : `Couldn't add the cafe (${res.status})`);
      // Straight to planting the first bloom there.
      router.push(`/checkin/${body.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="checkin">
      <nav className="checkin-nav"><Link href="/" className="logo">Bloom</Link></nav>
      <header className="checkin-head">
        <p className="eyebrow">Add a missing cafe</p>
        <h1>Where are you?</h1>
        <p className="muted">Add a cafe while you&apos;re inside it. Bloom pins it at your current location.</p>
      </header>

      <section className="panel">
        <h2>1. Your location</h2>
        {position
          ? <p className="ok">Got it ({position[0].toFixed(5)}, {position[1].toFixed(5)}).</p>
          : <button className="secondary" onClick={locate} disabled={locating}>
              {locating ? "Finding you…" : "Share my location"}
            </button>}
      </section>

      <section className="panel">
        <h2>2. About the cafe</h2>
        <label className="field">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="e.g. Petal & Pour" />
        </label>
        <label className="field">
          Address <span className="optional">optional</span>
          <input value={address} onChange={(e) => setAddress(e.target.value)} maxLength={200} placeholder="e.g. 123 Main St" />
        </label>
      </section>

      {error && <p className="error">{error}</p>}
      {existing && (
        <p className="error">
          {existing.message} <Link href={`/checkin/${existing.id}`}>Check in there instead</Link>
        </p>
      )}
      <button className="primary" onClick={save} disabled={!position || name.trim().length < 2 || saving}>
        {saving ? "Adding…" : "Add cafe and check in"}
      </button>
    </div>
  );
}
