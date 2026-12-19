"use client";

import Link from "next/link";
import { useState } from "react";

import { Alert, Button, TextField } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const email = String(new FormData(e.currentTarget).get("email") ?? "").trim();
    if (email.length < 3) return setError("Enter your email");
    setError(null);
    setBusy(true);
    try {
      setSent((await api<{ detail: string }>("/api/auth/password/forgot", { method: "POST", json: { email } })).detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send the email");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="font-display text-3xl">Forgot password</h1>
      <p className="mb-8 mt-2 text-muted">We&apos;ll email you a link to set a new one.</p>
      {sent ? (
        <Alert tone="success">{sent} Check your inbox and spam folder; the link works for 30 minutes.</Alert>
      ) : (
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          {error && <Alert>{error}</Alert>}
          <TextField label="Email" name="email" type="email" autoComplete="email" inputMode="email" />
          <Button type="submit" loading={busy} className="w-full">
            Send link
          </Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm text-muted">
        <Link href="/login" className="font-semibold text-accent underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      </p>
    </>
  );
}
