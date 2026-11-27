"use client";

// Scan page: upload bill files or take photos. Each file becomes a background "job" on the API
// (AI reading in api/app/extraction/pipeline.py); this page polls the jobs and links each finished
// one to its review screen (/scan/<jobId>). Nothing is saved as an invoice until the user reviews it.
import clsx from "clsx";
import { AlertTriangle, Camera, CheckCircle2, FileText, Loader2, RotateCcw, Trash2, Upload, XCircle } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { Alert, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { formatBytes, uploadFiles, type Job, type ScanConfig } from "@/lib/scan";

type Rejected = { key: string; filename: string; error: string };
type Dup = Record<string, string>; // job id → existing invoice id

const STATUS_TEXT: Record<Job["status"], string> = {
  queued: "Waiting…",
  running: "Reading the bill…",
  done: "Ready to review",
  failed: "Couldn't read",
};

export function Scanner() {
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);
  const [config, setConfig] = useState<ScanConfig | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [rejected, setRejected] = useState<Rejected[]>([]);
  const [dups, setDups] = useState<Dup>({});
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    api<ScanConfig>("/api/scan/config").then(setConfig).catch(() => undefined);
    api<Job[]>("/api/jobs?pending=true")
      .then((pending) => setJobs((cur) => mergeJobs(cur, pending)))
      .catch(() => undefined);
  }, []);

  // Poll unfinished jobs every 1.5 s; polling stops by itself once none are queued or running.
  const active = jobs.filter((j) => j.status === "queued" || j.status === "running").map((j) => j.id);
  const activeKey = active.join(",");
  useEffect(() => {
    if (!activeKey) return;
    const t = setInterval(() => {
      api<Job[]>(`/api/jobs?ids=${activeKey}`)
        .then((fresh) => setJobs((cur) => mergeJobs(cur, fresh)))
        .catch(() => undefined);
    }, 1500);
    return () => clearInterval(t);
  }, [activeKey]);

  const handleFiles = useCallback(
    async (list: FileList | File[]) => {
      const files = Array.from(list);
      if (!files.length) return;
      setError(null);
      // Quick checks in the browser so the user hears about a wrong file at once; the API checks again.
      const maxBytes = (config?.max_upload_mb ?? 20) * 1024 * 1024;
      const exts = (config?.accept ?? "").split(",");
      const ok: File[] = [];
      const bad: Rejected[] = [];
      for (const f of files) {
        const ext = `.${f.name.split(".").pop()?.toLowerCase()}`;
        if (f.size > maxBytes) bad.push({ key: crypto.randomUUID(), filename: f.name, error: `Larger than ${config?.max_upload_mb ?? 20} MB` });
        else if (exts.length > 1 && !exts.includes(ext) && !f.type.startsWith("image/")) bad.push({ key: crypto.randomUUID(), filename: f.name, error: "This file type isn't supported" });
        else ok.push(f);
      }
      setRejected((r) => [...bad, ...r]);
      const per = config?.max_files ?? 10;
      for (let i = 0; i < ok.length; i += per) {
        const batch = ok.slice(i, i + per);
        try {
          setProgress(0);
          const res = await uploadFiles(batch, setProgress);
          const accepted = res.results.filter((r) => r.accepted && r.job).map((r) => r.job!) as Job[];
          setJobs((cur) => mergeJobs(cur, accepted, true));
          setRejected((r) => [
            ...res.results.filter((x) => !x.accepted).map((x) => ({ key: crypto.randomUUID(), filename: x.filename, error: x.error ?? "Rejected" })),
            ...r,
          ]);
          setDups((d) => ({
            ...d,
            ...Object.fromEntries(res.results.filter((x) => x.job && x.duplicate_of_invoice_id).map((x) => [x.job!.id, x.duplicate_of_invoice_id!])),
          }));
        } catch (e) {
          setError(e instanceof Error ? e.message : "Upload failed");
        } finally {
          setProgress(null);
        }
      }
    },
    [config],
  );

  async function retry(job: Job) {
    const fresh = await api<Job>(`/api/jobs/${job.id}/retry`, { method: "POST" }).catch(() => null);
    if (fresh) setJobs((cur) => mergeJobs(cur, [fresh]));
  }

  async function discard(job: Job) {
    await api(`/api/uploads/${job.upload.id}`, { method: "DELETE" }).catch(() => undefined);
    setJobs((cur) => cur.filter((j) => j.id !== job.id));
  }

  const ready = jobs.filter((j) => j.status === "done" && !j.invoice_id);

  return (
    <>
      <PageHeader
        title="Scan invoices"
        subtitle="Photos, PDFs, Excel/CSV, Word or text — the details are read for you, and nothing is saved until you check it."
      />

      {config && !config.ai_enabled && (
        <div className="mb-4">
          <Alert tone="info">
            AI reading isn&apos;t set up on this server, so files are stored and you&apos;ll type the details yourself (any text found
            in the file is shown alongside to copy from).
          </Alert>
        </div>
      )}

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={clsx(
          "rounded-2xl border-2 border-dashed p-6 text-center transition-colors sm:p-10",
          dragging ? "border-accent bg-accent-soft" : "border-border",
        )}
      >
        <Upload className="mx-auto size-8 text-muted" aria-hidden />
        <p className="mt-3 font-display text-lg">
          <span className="md:hidden">Add bills</span>
          <span className="hidden md:inline">Drop bills here</span>
        </p>
        <p className="mt-1 text-sm text-muted">
          JPG, PNG, WEBP, HEIC, PDF, Excel, CSV, Word or TXT · up to {config?.max_upload_mb ?? 20} MB each
        </p>
        <div className="mt-5 flex flex-col justify-center gap-3 sm:flex-row">
          <button
            type="button"
            onClick={() => cameraInput.current?.click()}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg bg-accent px-5 font-semibold text-accent-fg hover:brightness-110 md:hidden"
          >
            <Camera className="size-5" aria-hidden /> Take photo
          </button>
          <button
            type="button"
            onClick={() => fileInput.current?.click()}
            className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg border border-border bg-bg px-5 font-semibold hover:bg-surface max-md:order-last md:bg-accent md:text-accent-fg md:hover:brightness-110"
          >
            <FileText className="size-5" aria-hidden /> Choose files
          </button>
        </div>
        <input
          ref={fileInput}
          type="file"
          multiple
          accept={config?.accept ?? undefined}
          className="sr-only"
          aria-label="Choose invoice files"
          tabIndex={-1}
          onChange={(e) => {
            if (e.target.files) handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <input
          ref={cameraInput}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          aria-label="Take a photo of a bill"
          tabIndex={-1}
          onChange={(e) => {
            if (e.target.files) handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
        {progress != null && (
          <div className="mx-auto mt-5 max-w-sm" role="status" aria-live="polite">
            <div className="h-2 overflow-hidden rounded-full bg-surface">
              <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${Math.round(progress * 100)}%` }} />
            </div>
            <p className="mt-1 text-sm text-muted">Uploading… {Math.round(progress * 100)}%</p>
          </div>
        )}
      </div>

      {error && (
        <div className="mt-4">
          <Alert>{error}</Alert>
        </div>
      )}

      {(jobs.length > 0 || rejected.length > 0) && (
        <section aria-labelledby="queue-h" className="mt-8">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <h2 id="queue-h" className="font-display text-xl">
              Your scans
            </h2>
            {ready.length > 0 && (
              <Link href={`/scan/${ready[0].id}`} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-fg px-4 font-semibold text-bg">
                Review {ready.length > 1 ? `all ${ready.length}` : "now"}
              </Link>
            )}
          </div>
          <ul className="space-y-2" aria-live="polite">
            {rejected.map((r) => (
              <li key={r.key} className="flex items-start gap-3 rounded-xl border border-negative/40 p-4">
                <XCircle className="mt-0.5 size-5 shrink-0 text-negative" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{r.filename}</p>
                  <p className="text-sm text-negative">Not uploaded: {r.error}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setRejected((x) => x.filter((y) => y.key !== r.key))}
                  className="grid size-11 shrink-0 place-items-center rounded-lg text-muted hover:bg-surface"
                  aria-label={`Dismiss ${r.filename}`}
                >
                  <XCircle className="size-4" aria-hidden />
                </button>
              </li>
            ))}
            {jobs.map((j) => (
              <JobCard key={j.id} job={j} duplicateOf={dups[j.id]} onRetry={() => retry(j)} onDiscard={() => discard(j)} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function JobCard({ job, duplicateOf, onRetry, onDiscard }: { job: Job; duplicateOf?: string; onRetry: () => void; onDiscard: () => void }) {
  const busy = job.status === "queued" || job.status === "running";
  const Icon = busy ? Loader2 : job.status === "done" ? CheckCircle2 : AlertTriangle;
  return (
    <li className="rounded-xl border border-border p-4">
      <div className="flex items-start gap-3">
        <Icon
          className={clsx("mt-0.5 size-5 shrink-0", busy && "animate-spin text-muted", job.status === "done" && "text-positive", job.status === "failed" && "text-negative")}
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{job.upload.original_filename}</p>
          <p className="text-sm text-muted">
            {formatBytes(job.upload.size_bytes)} · <span className={clsx(job.status === "failed" && "text-negative")}>{job.invoice_id ? "Saved" : STATUS_TEXT[job.status]}</span>
          </p>
          {job.error && <p className="mt-1 text-sm text-negative">{job.error}</p>}
          {duplicateOf && (
            <p className="mt-1 text-sm">
              Looks like a bill you already saved.{" "}
              <Link href={`/invoices/${duplicateOf}`} className="font-semibold underline">
                Open it
              </Link>
            </p>
          )}
        </div>
      </div>
      {!busy && !job.invoice_id && (
        <div className="mt-3 flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onDiscard} className="inline-flex min-h-11 items-center gap-1.5 rounded-lg px-3 text-sm font-semibold text-muted hover:bg-surface hover:text-fg">
            <Trash2 className="size-4" aria-hidden /> Discard
          </button>
          {job.status === "failed" && (
            <>
              <Link href={`/scan/${job.id}`} className="inline-flex min-h-11 items-center rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface">
                Enter by hand
              </Link>
              <button type="button" onClick={onRetry} className="inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface">
                <RotateCcw className="size-4" aria-hidden /> Retry
              </button>
            </>
          )}
          {job.status === "done" && (
            <Link href={`/scan/${job.id}`} className="inline-flex min-h-11 items-center rounded-lg bg-accent px-4 text-sm font-semibold text-accent-fg hover:brightness-110">
              Review
            </Link>
          )}
        </div>
      )}
      {job.invoice_id && (
        <div className="mt-3 flex justify-end">
          <Link href={`/invoices/${job.invoice_id}`} className="inline-flex min-h-11 items-center rounded-lg border border-border px-3 text-sm font-semibold hover:bg-surface">
            Open invoice
          </Link>
        </div>
      )}
    </li>
  );
}

/** Update existing jobs in place; optionally put new ones first. */
function mergeJobs(cur: Job[], incoming: Job[], prepend = false): Job[] {
  const byId = new Map(incoming.map((j) => [j.id, j]));
  const updated = cur.map((j) => byId.get(j.id) ?? j);
  const known = new Set(cur.map((j) => j.id));
  const fresh = incoming.filter((j) => !known.has(j.id));
  return prepend ? [...fresh, ...updated] : [...updated, ...fresh];
}
