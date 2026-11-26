"use client";

import { Bot, ScanLine } from "lucide-react";
import Link from "next/link";

import { useSession } from "@/components/AppShell";
import { PageHeader } from "@/components/ui";

export default function DashboardPage() {
  const { me } = useSession();
  const firstName = me.user.full_name.split(" ")[0];
  return (
    <>
      <PageHeader title={`Namaste, ${firstName}`} subtitle={me.shop.name} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Link
          href="/scan"
          className="flex min-h-20 items-center gap-4 rounded-xl bg-accent p-5 text-accent-fg transition hover:brightness-110"
        >
          <ScanLine className="size-7" aria-hidden />
          <span>
            <span className="block font-display text-lg">Scan invoice</span>
            <span className="text-sm opacity-80">Photo, PDF or Excel</span>
          </span>
        </Link>
        <Link
          href="/assistant"
          className="flex min-h-20 items-center gap-4 rounded-xl border border-border p-5 transition hover:bg-surface"
        >
          <Bot className="size-7" aria-hidden />
          <span>
            <span className="block font-display text-lg">Ask assistant</span>
            <span className="text-sm text-muted">GST, profit, loans and payments</span>
          </span>
        </Link>
      </div>
      <div className="mt-6 rounded-xl border border-dashed border-border p-8 text-center text-muted">
        <p className="text-xs font-semibold uppercase tracking-wider text-accent">Phase 3</p>
        <p className="mt-2">This month&apos;s result, KPIs, 6-month chart, top products and GST box arrive here.</p>
      </div>
    </>
  );
}
