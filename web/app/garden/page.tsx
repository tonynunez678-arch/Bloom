"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { fetchMe, listGarden, setSaved, signOut, trustLabel, type GardenCafe, type Me } from "@/lib/auth";

export default function GardenPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [cafes, setCafes] = useState<GardenCafe[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchMe().then((m) => {
      setMe(m);
      if (!m) { router.replace("/signin?next=/garden"); return; }
      listGarden().then(setCafes).catch((e) => setError(e.message));
    });
  }, [router]);

  const remove = async (id: number) => {
    try {
      await setSaved(id, false);
      setCafes((cs) => cs?.filter((c) => c.id !== id) ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  if (!me) return <div className="checkin"><p className="status">Loading…</p></div>;

  return (
    <div className="checkin">
      <nav className="checkin-nav garden-nav">
        <Link href="/" className="logo">Bloom</Link>
        <button className="link" onClick={async () => { await signOut(); router.push("/"); router.refresh(); }}>Sign out</button>
      </nav>
      <header className="checkin-head">
        <p className="eyebrow">Your garden</p>
        <h1>{me.username}</h1>
      </header>
      <section className="panel stats">
        <div><strong>{me.blooms_planted}</strong><span>blooms planted</span></div>
        <div><strong>{me.garden_size}</strong><span>saved cafes</span></div>
        <div><strong>{me.reputation.toFixed(1)}×</strong><span>{trustLabel(me.reputation)}</span></div>
      </section>
      <p className="muted">
        Your reports count {me.reputation.toFixed(1)}× as much as a new account&apos;s. Trust grows when your reports match what
        others see at the same cafe, and drops when they&apos;re far off.
      </p>
      {error && <p className="error">{error}</p>}
      <h2 className="garden-title">Saved cafes</h2>
      {cafes?.length === 0 && (
        <p className="muted">Nothing saved yet. Tap <strong>Save</strong> on any cafe to keep it here.</p>
      )}
      {cafes?.map((c) => (
        <article key={c.id} className="panel garden-item">
          <div>
            <strong>{c.name}</strong>
            {c.address && <p className="muted">{c.address}</p>}
          </div>
          <div className="garden-actions">
            <Link className="plant-link" href={`/checkin/${c.id}`}>Plant a bloom</Link>
            <button className="link" onClick={() => remove(c.id)}>Remove</button>
          </div>
        </article>
      ))}
    </div>
  );
}
