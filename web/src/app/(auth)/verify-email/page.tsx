"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

function Verify() {
  const token = useSearchParams().get("token") ?? "";
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const sent = useRef(false); // dev mode runs effects twice; send once

  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    if (!token) return setResult({ ok: false, text: "This link is incomplete. Open the link from the email again." });
    api("/api/auth/email/verify", { method: "POST", json: { token } })
      .then(() => setResult({ ok: true, text: "Your email is confirmed. Thank you!" }))
      .catch((err) => setResult({ ok: false, text: err instanceof ApiError ? err.message : "Could not confirm your email" }));
  }, [token]);

  if (!result) return <p className="text-muted">Confirming…</p>;
  return (
    <>
      <Alert tone={result.ok ? "success" : "error"}>{result.text}</Alert>
      <Link href="/dashboard" className="mt-6 block text-center font-semibold text-accent underline-offset-4 hover:underline">
        Go to Retail-FY
      </Link>
    </>
  );
}

export default function VerifyEmailPage() {
  return (
    <>
      <h1 className="mb-8 font-display text-3xl">Confirm your email</h1>
      <Suspense>
        <Verify />
      </Suspense>
    </>
  );
}
