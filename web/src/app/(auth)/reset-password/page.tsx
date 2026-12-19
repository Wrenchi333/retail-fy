"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Alert, Button, TextField } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const [done, setDone] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const password = String(form.get("password") ?? "");
    if (password.length < 8) return setErrors({ password: "Use at least 8 characters" });
    if (password !== form.get("confirm")) return setErrors({ confirm: "The two passwords don't match" });
    setErrors({});
    setError(null);
    setBusy(true);
    try {
      setDone((await api<{ detail: string }>("/api/auth/password/reset", { method: "POST", json: { token, password } })).detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not change the password");
    } finally {
      setBusy(false);
    }
  }

  if (done)
    return (
      <>
        <Alert tone="success">{done}</Alert>
        <Link href="/login" className="mt-6 block text-center font-semibold text-accent underline-offset-4 hover:underline">
          Sign in
        </Link>
      </>
    );
  if (!token) return <Alert>This link is incomplete. Open the link from the email again.</Alert>;
  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      {error && (
        <Alert>
          {error}{" "}
          <Link href="/forgot-password" className="font-semibold underline">
            Get a new link
          </Link>
        </Alert>
      )}
      <TextField label="New password" name="password" type="password" autoComplete="new-password" hint="At least 8 characters." error={errors.password} />
      <TextField label="New password again" name="confirm" type="password" autoComplete="new-password" error={errors.confirm} />
      <Button type="submit" loading={busy} className="w-full">
        Set new password
      </Button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <>
      <h1 className="font-display text-3xl">Set a new password</h1>
      <p className="mb-8 mt-2 text-muted">This signs you out on every device.</p>
      <Suspense>
        <ResetForm />
      </Suspense>
    </>
  );
}
