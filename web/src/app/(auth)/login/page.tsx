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

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setFormError(null);
    const parsed = loginSchema.safeParse(Object.fromEntries(new FormData(e.currentTarget)));
    if (!parsed.success) return setErrors(fieldErrors(parsed.error));
    setErrors({});
    setBusy(true);
    try {
      await api("/api/auth/login", { method: "POST", json: parsed.data });
      router.replace(safeNext(params.get("next")));
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not sign in");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={onSubmit} noValidate className="space-y-4">
      {formError && <Alert>{formError}</Alert>}
      <TextField label="Email" name="email" type="email" autoComplete="email" inputMode="email" error={errors.email} />
      <TextField label="Password" name="password" type="password" autoComplete="current-password" error={errors.password} />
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
