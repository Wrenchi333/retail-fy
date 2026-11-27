"use client";

import { AlertTriangle, ArrowLeft, Download, Loader2, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { emptyDraft, type InvoiceDraft } from "@/components/invoice/draft";
import { InvoiceForm } from "@/components/invoice/InvoiceForm";
import { Alert, Button, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { draftFromScan, formatBytes, type Job } from "@/lib/scan";
import type { Invoice } from "@/lib/types";

function Preview({ job }: { job: Job }) {
  const src = `/api/uploads/${job.upload.id}/file`;
  const type = job.upload.content_type;
  if (type.startsWith("image/")) {
    return (
      <a href={src} target="_blank" rel="noreferrer" className="block" aria-label="Open the bill photo full size">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt={`Uploaded bill: ${job.upload.original_filename}`} className="w-full rounded-lg border border-border bg-white object-contain" />
      </a>
    );
  }
  if (type === "application/pdf") {
    return <iframe src={src} title={`Uploaded bill: ${job.upload.original_filename}`} className="h-[70vh] w-full rounded-lg border border-border bg-white" />;
  }
  return (
    <div className="rounded-lg border border-border p-4">
      <p className="font-semibold">{job.upload.original_filename}</p>
      <p className="text-sm text-muted">{formatBytes(job.upload.size_bytes)}</p>
      <a href={src} className="mt-3 inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface">
        <Download className="size-4" aria-hidden /> Open original
      </a>
      {job.result?.source_text && (
        <pre className="mt-4 max-h-[50vh] overflow-auto whitespace-pre-wrap rounded-md bg-surface p-3 text-xs">{job.result.source_text}</pre>
      )}
    </div>
  );
}

export default function ReviewPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const router = useRouter();
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [discarding, setDiscarding] = useState(false);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = () =>
      api<Job>(`/api/jobs/${jobId}`)
        .then((j) => {
          if (!live) return;
          setJob(j);
          if (j.status === "queued" || j.status === "running") timer = setTimeout(load, 1500);
        })
        .catch((e) => live && setError(e instanceof Error ? e.message : "Couldn't load this scan"));
    load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [jobId]);

  async function nextAfterSave(invoiceId: string) {
    const pending = await api<Job[]>("/api/jobs?pending=true").catch(() => [] as Job[]);
    const next = pending.find((j) => j.status === "done" && j.id !== jobId);
    router.replace(next ? `/scan/${next.id}?saved=${invoiceId}` : `/invoices/${invoiceId}?saved=1`);
  }

  async function discard() {
    if (!job) return;
    setDiscarding(true);
    await api(`/api/uploads/${job.upload.id}`, { method: "DELETE" }).catch(() => undefined);
    router.replace("/scan");
  }

  if (error) {
    return (
      <>
        <PageHeader title="Review scan" />
        <Alert>{error}</Alert>
        <Link href="/scan" className="mt-4 inline-flex min-h-11 items-center gap-2 font-semibold text-accent">
          <ArrowLeft className="size-4" aria-hidden /> Back to scans
        </Link>
      </>
    );
  }
  if (!job) return <p className="text-muted" role="status">Loading…</p>;

  const busy = job.status === "queued" || job.status === "running";
  const result = job.result;
  const initial: InvoiceDraft = result ? draftFromScan(result.draft) : emptyDraft("purchase");

  return (
    <>
      <Link href="/scan" className="mb-2 inline-flex min-h-11 items-center gap-2 text-sm font-semibold text-muted hover:text-fg">
        <ArrowLeft className="size-4" aria-hidden /> Scans
      </Link>
      <PageHeader
        title="Check and save"
        subtitle={job.upload.original_filename}
        actions={
          !job.invoice_id && (
            <Button variant="ghost" onClick={discard} loading={discarding}>
              <Trash2 className="size-4" aria-hidden /> Discard scan
            </Button>
          )
        }
      />

      {job.invoice_id ? (
        <Alert tone="success">
          Already saved.{" "}
          <Link href={`/invoices/${job.invoice_id}`} className="font-semibold underline">
            Open the invoice
          </Link>
        </Alert>
      ) : busy ? (
        <div className="flex items-center gap-3 rounded-xl border border-border p-6" role="status">
          <Loader2 className="size-5 animate-spin text-muted" aria-hidden /> Reading the bill… this usually takes a few seconds.
        </div>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] xl:items-start">
          {/* Original: collapsible on small screens, sticky beside the form on wide ones */}
          <section aria-labelledby="orig-h" className="xl:sticky xl:top-6">
            <details className="group rounded-xl border border-border p-3 xl:hidden">
              <summary className="flex min-h-11 cursor-pointer items-center font-semibold">
                <span id="orig-h">Original bill</span>
                <span className="ml-auto text-sm text-muted group-open:hidden">Show</span>
                <span className="ml-auto hidden text-sm text-muted group-open:inline">Hide</span>
              </summary>
              <div className="mt-3">
                <Preview job={job} />
              </div>
            </details>
            <div className="hidden xl:block">
              <h2 className="sr-only">Original bill</h2>
              <Preview job={job} />
            </div>
          </section>

          <div className="min-w-0">
            <InvoiceForm
              key={job.id}
              initial={initial}
              submitLabel="Save invoice"
              onCancel={() => router.push("/scan")}
              banner={<ReviewNotes job={job} />}
              onSubmit={async (payload) => {
                const inv = await api<Invoice>("/api/invoices", { method: "POST", json: { ...payload, upload_id: job.upload.id } });
                await nextAfterSave(inv.id);
              }}
            />
          </div>
        </div>
      )}
    </>
  );
}

function ReviewNotes({ job }: { job: Job }) {
  const r = job.result;
  if (job.status === "failed") {
    return <Alert>The file couldn&apos;t be read automatically ({job.error}). Enter the details from the bill below.</Alert>;
  }
  if (!r) return null;
  const notes = [...r.warnings, ...r.file_notes];
  if (!notes.length) {
    return <Alert tone="success">Read successfully and the totals match. Give it a quick look, then save.</Alert>;
  }
  return (
    <div className="rounded-xl border border-accent/50 bg-accent-soft p-4">
      <p className="flex items-center gap-2 font-semibold">
        <AlertTriangle className="size-5 text-accent" aria-hidden /> Check {notes.length === 1 ? "this" : `these ${notes.length} things`} before saving
      </p>
      <ul className="mt-2 list-disc space-y-1 pl-6 text-[15px]">
        {notes.map((w) => (
          <li key={w}>{w}</li>
        ))}
      </ul>
    </div>
  );
}
