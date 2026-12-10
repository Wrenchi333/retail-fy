"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert, Button, SelectField, TextField } from "@/components/ui";
import { api, ApiError, type State } from "@/lib/api";
import { fieldErrors, signupSchema } from "@/lib/validation";

export default function SignupPage() {
  const router = useRouter();
  const [states, setStates] = useState<State[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<State[]>("/api/meta/states").then(setStates).catch(() => setFormError("Can't reach the server right now"));
  }, []);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setFormError(null);
    const parsed = signupSchema.safeParse(Object.fromEntries(new FormData(e.currentTarget)));
    if (!parsed.success) return setErrors(fieldErrors(parsed.error));
    setErrors({});
    setBusy(true);
    try {
      await api("/api/auth/signup", { method: "POST", json: { ...parsed.data, gstin: parsed.data.gstin || null } });
      router.replace("/dashboard");
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors(err.fields);
        setFormError(err.message);
      } else setFormError("Could not create your account");
      setBusy(false);
    }
  }

  return (
    <>
      <h1 className="font-display text-3xl">Create your shop</h1>
      <p className="mb-8 mt-2 text-muted">Takes a minute. You can add more details later.</p>
      <form onSubmit={onSubmit} noValidate className="space-y-4">
        {formError && <Alert>{formError}</Alert>}
        <TextField label="Shop name" name="shop_name" autoComplete="organization" error={errors.shop_name} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="State" name="state_code" defaultValue="" error={errors.state_code}>
            <option value="" disabled>
              Choose…
            </option>
            {states.map((s) => (
              <option key={s.code} value={s.code}>
                {s.name}
              </option>
            ))}
          </SelectField>
          <TextField
            label="GSTIN (optional)"
            name="gstin"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={15}
            error={errors.gstin}
          />
        </div>
        <TextField label="Your name" name="full_name" autoComplete="name" error={errors.full_name} />
        <TextField label="Email" name="email" type="email" autoComplete="email" inputMode="email" error={errors.email} />
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          hint="At least 8 characters"
          error={errors.password}
        />
        <Button type="submit" loading={busy} className="w-full">
          Create shop
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        Already have an account?{" "}
        <Link href="/login" className="font-semibold text-accent underline-offset-4 hover:underline">
          Sign in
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
