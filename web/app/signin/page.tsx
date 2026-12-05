"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { authenticate } from "@/lib/auth";

function SignInForm() {
  const router = useRouter();
  const params = useSearchParams();
  // Only allow going back to a page on this site.
  const next = params.get("next")?.startsWith("/") && !params.get("next")?.startsWith("//") ? params.get("next")! : "/";
  const [kind, setKind] = useState<"signin" | "signup">(params.get("new") ? "signup" : "signin");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await authenticate(kind, username.trim(), password);
      router.push(next);
      router.refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="checkin">
      <nav className="checkin-nav"><Link href="/" className="logo">Bloom</Link></nav>
      <header className="checkin-head">
        <p className="eyebrow">{kind === "signin" ? "Welcome back" : "Start your garden"}</p>
        <h1>{kind === "signin" ? "Sign in" : "Create an account"}</h1>
        <p className="muted">
          {kind === "signin"
            ? "Save cafes to your garden, and let your reports count fully."
            : "Signed-in reports count more than anonymous ones, and grow your trust as they match what others see."}
        </p>
      </header>
      <form className="panel" onSubmit={submit}>
        <label className="field">
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username"
            maxLength={30} autoFocus required />
        </label>
        <label className="field">
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} maxLength={200}
            autoComplete={kind === "signin" ? "current-password" : "new-password"} required />
        </label>
        {kind === "signup" && <p className="muted">3–30 letters, numbers or underscores; password at least 8 characters.</p>}
        {error && <p className="error">{error}</p>}
        <button className="primary" type="submit" disabled={busy || !username.trim() || !password}>
          {busy ? "One moment…" : kind === "signin" ? "Sign in" : "Create account"}
        </button>
      </form>
      <p className="muted center">
        {kind === "signin" ? "New to Bloom? " : "Already have an account? "}
        <button className="link" onClick={() => { setKind(kind === "signin" ? "signup" : "signin"); setError(null); }}>
          {kind === "signin" ? "Create an account" : "Sign in"}
        </button>
      </p>
    </div>
  );
}

export default function SignInPage() {
  return <Suspense><SignInForm /></Suspense>;
}
