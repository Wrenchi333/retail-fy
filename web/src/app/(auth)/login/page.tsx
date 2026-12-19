"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Alert, Button, TextField } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { APP_NAME } from "@/lib/brand";
import { fieldErrors, loginSchema } from "@/lib/validation";

function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [needCode, setNeedCode] = useState(false); // right password, two-step login is on: ask for the phone's code

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setFormError(null);
    const parsed = loginSchema.safeParse(Object.fromEntries(new FormData(e.currentTarget)));
    if (!parsed.success) return setErrors(fieldErrors(parsed.error));
    setErrors({});
    setBusy(true);
    try {
      const res = await api<{ two_step_required?: boolean }>("/api/auth/login", { method: "POST", json: parsed.data });
      if (res.two_step_required) {
        setNeedCode(true);
        setBusy(false);
        return;
      }
      router.replace(safeNext(params.get("next")));
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not sign in");
      setBusy(false);
    }
  }

  async function onCode(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setFormError(null);
    const code = String(new FormData(e.currentTarget).get("code") ?? "").trim();
    if (code.length < 6) return setErrors({ code: "Enter the 6-digit code" });
    setErrors({});
    setBusy(true);
    try {
      await api("/api/auth/login/code", { method: "POST", json: { code } });
      router.replace(safeNext(params.get("next")));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setNeedCode(false); // took over 5 minutes: password again
      setFormError(err instanceof ApiError ? err.message : "Could not sign in");
      setBusy(false);
    }
  }

  if (needCode)
    return (
      <form key="code" onSubmit={onCode} noValidate className="space-y-4"> {/* key: a fresh box, not the email one */}
        {formError && <Alert>{formError}</Alert>}
        <TextField
          label="Code from your authenticator app"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          autoFocus
          maxLength={20}
          hint="Lost your phone? Enter one of your backup codes instead."
          error={errors.code}
        />
        <Button type="submit" loading={busy} className="w-full">
          Verify
        </Button>
      </form>
    );

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      {formError && <Alert>{formError}</Alert>}
      <TextField label="Email" name="email" type="email" autoComplete="email" inputMode="email" error={errors.email} />
      <TextField label="Password" name="password" type="password" autoComplete="current-password" error={errors.password} />
      <p className="-mt-2 text-right text-sm">
        <Link href="/forgot-password" className="text-muted underline underline-offset-4 hover:text-fg">
          Forgot password?
        </Link>
      </p>
      <Button type="submit" loading={busy} className="w-full">
        Sign in
      </Button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <>
      <h1 className="font-display text-3xl">Sign in</h1>
      <p className="mb-8 mt-2 text-muted">Welcome back to {APP_NAME}.</p>
      <Suspense>
        <LoginForm />
      </Suspense>
      <p className="mt-6 text-center text-sm text-muted">
        New here?{" "}
        <Link href="/signup" className="font-semibold text-accent underline-offset-4 hover:underline">
          Create your shop
        </Link>
      </p>
      <p className="mt-3 text-center text-xs text-muted">
        <Link href="/privacy" className="underline underline-offset-4 hover:text-fg">
          Privacy and security
        </Link>
      </p>
    </>
  );
}
