"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { emptyDraft } from "@/components/invoice/draft";
import { InvoiceForm } from "@/components/invoice/InvoiceForm";
import { PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import type { Invoice, Kind } from "@/lib/types";

function NewInvoice() {
  const router = useRouter();
  const params = useSearchParams();
  const k = params.get("kind");
  const kind: Kind = k === "purchase" || k === "expense" ? k : "sale";
  return (
    <InvoiceForm
      initial={emptyDraft(kind)}
      submitLabel="Save invoice"
      onCancel={() => router.back()}
      onSubmit={async (payload) => {
        const inv = await api<Invoice>("/api/invoices", { method: "POST", json: payload });
        router.replace(`/invoices/${inv.id}?saved=1`);
      }}
    />
  );
}

export default function NewInvoicePage() {
  return (
    <>
      <PageHeader title="New invoice" subtitle="Enter a sale, purchase or expense by hand." />
      <Suspense>
        <NewInvoice />
      </Suspense>
    </>
  );
}
