"use client";

import { ShieldCheck } from "lucide-react";
import { useState } from "react";

import { useSession } from "@/components/AppShell";
import { Alert, Button, TextField } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

type Setup = { secret: string; otpauth_url: string; qr_svg: string };

/** Settings section: turn two-step login (authenticator app codes) on or off. */
export function TwoStep() {
  const { me, setMe } = useSession();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [backupCodes, setBackupCodes] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const on = me.user.totp_enabled;

  async function run(fn: () => Promise<void>) {
    setError(null);
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  const code = (e: React.FormEvent<HTMLFormElement>) => String(new FormData(e.currentTarget).get("code") ?? "").trim();

  const start = () => run(async () => setSetup(await api<Setup>("/api/auth/two-step/setup", { method: "POST" })));

  const enable = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const c = code(e);
    return run(async () => {
      const res = await api<{ backup_codes: string[] }>("/api/auth/two-step/enable", { method: "POST", json: { code: c } });
      setSetup(null);
      setBackupCodes(res.backup_codes);
      setMe({ ...me, user: { ...me.user, totp_enabled: true } });
    });
  };

  const disable = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const c = code(e);
    return run(async () => {
      await api("/api/auth/two-step/disable", { method: "POST", json: { code: c } });
      setBackupCodes(null);
      setMe({ ...me, user: { ...me.user, totp_enabled: false } });
    });
  };

  return (
    <section aria-labelledby="two-step-heading" className="mt-6 max-w-2xl rounded-xl border border-border p-5 sm:p-6">
      <h2 id="two-step-heading" className="flex items-center gap-2 font-display text-lg">
        <ShieldCheck className="size-5" aria-hidden /> Two-step login
      </h2>
      <p className="mt-2 text-sm text-muted">
        {on
          ? "On. Signing in needs your password and a code from your authenticator app."
          : "Off. Turn it on so a stolen password alone can't open your shop: signing in will also need a code from an app like Google Authenticator on your phone."}
      </p>
      <div className="mt-4 space-y-4">
        {error && <Alert>{error}</Alert>}

        {backupCodes && (
          <div className="rounded-lg border border-border bg-surface p-4">
            <p className="font-semibold">Save these backup codes now</p>
            <p className="mt-1 text-sm text-muted">
              Each one signs you in once if you lose your phone. They won&apos;t be shown again: write them down or
              keep a screenshot somewhere safe.
            </p>
            <ul className="mt-3 grid grid-cols-2 gap-2 font-mono text-sm sm:grid-cols-4" aria-label="Backup codes">
              {backupCodes.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
            <Button variant="secondary" className="mt-4" onClick={() => setBackupCodes(null)}>
              I&apos;ve saved them
            </Button>
          </div>
        )}

        {!on && !setup && (
          <Button onClick={start} loading={busy}>
            Turn on two-step login
          </Button>
        )}

        {!on && setup && (
          <form onSubmit={enable} noValidate className="space-y-4">
            <ol className="list-decimal space-y-1 pl-5 text-sm">
              <li>Install Google Authenticator (or any authenticator app) on your phone.</li>
              <li>In the app, tap + and scan this QR code.</li>
              <li>Type the 6-digit code the app shows.</li>
            </ol>
            {/* eslint-disable-next-line @next/next/no-img-element -- a data: URI made by the API */}
            <img src={setup.qr_svg} alt="QR code to add Retail-FY to your authenticator app" className="size-48 rounded-lg" />
            <p className="text-sm text-muted">
              Can&apos;t scan? Enter this key in the app instead:{" "}
              <code className="break-all font-mono text-fg">{setup.secret}</code>
            </p>
            <TextField label="6-digit code" name="code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} />
            <div className="flex gap-3">
              <Button type="submit" loading={busy}>
                Turn on
              </Button>
              <Button type="button" variant="ghost" onClick={() => setSetup(null)}>
                Cancel
              </Button>
            </div>
          </form>
        )}

        {on && !backupCodes && (
          <form onSubmit={disable} noValidate className="space-y-4">
            <TextField
              label="Code to turn it off"
              name="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={20}
              hint="A code from your authenticator app, or one of your backup codes."
            />
            <Button type="submit" variant="secondary" loading={busy}>
              Turn off two-step login
            </Button>
          </form>
        )}
      </div>
    </section>
  );
}
