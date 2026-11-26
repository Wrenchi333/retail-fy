import type { InvoiceDraft } from "@/components/invoice/InvoiceForm";

import { newLine } from "./invoice";
import type { Kind, PaymentStatus, SupplyType } from "./types";

export type JobStatus = "queued" | "running" | "done" | "failed";

export type DraftJson = {
  kind: Kind;
  invoice_number: string | null;
  date: string;
  party_name: string | null;
  party_gstin: string | null;
  party_state_code: string | null;
  supply_type: SupplyType;
  expense_category: string | null;
  payment_status: PaymentStatus;
  due_date: string | null;
  notes: string | null;
  printed_total: string | null;
  round_off: string;
  lines: { name: string; hsn: string | null; qty: string; unit: string; rate_before_gst: string; gst_percent: string }[];
};

export type JobResult = {
  mode: "ai" | "manual";
  draft: DraftJson;
  warnings: string[];
  computed_total: string;
  printed_total: string | null;
  mismatch: boolean;
  source_text: string | null;
  file_notes: string[];
};

export type Job = {
  id: string;
  status: JobStatus;
  error: string | null;
  attempts: number;
  created_at: string;
  upload: { id: string; original_filename: string; content_type: string; size_bytes: number; created_at: string };
  invoice_id: string | null;
  result: JobResult | null;
};

export type UploadResult = {
  filename: string;
  accepted: boolean;
  error: string | null;
  job: Job | null;
  duplicate_of_invoice_id: string | null;
};

export type ScanConfig = { ai_enabled: boolean; max_upload_mb: number; max_files: number; accept: string };

export function draftFromScan(d: DraftJson): InvoiceDraft {
  return {
    kind: d.kind,
    invoice_number: d.invoice_number ?? "",
    date: d.date,
    party_name: d.party_name ?? "",
    party_gstin: d.party_gstin ?? "",
    party_state_code: d.party_state_code ?? "",
    supply_type: d.party_state_code ? "" : d.supply_type,
    expense_category: d.expense_category ?? (d.kind === "expense" ? "Other" : ""),
    payment_status: d.payment_status,
    due_date: d.due_date ?? "",
    notes: d.notes ?? "",
    printed_total: d.printed_total ?? "",
    round_off: d.round_off || "0",
    lines: d.lines.length
      ? d.lines.map((l) =>
          newLine({ name: l.name, hsn: l.hsn ?? "", qty: l.qty, unit: l.unit, rate_before_gst: l.rate_before_gst, gst_percent: l.gst_percent }),
        )
      : [newLine()],
  };
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** Upload with progress (fetch can't report upload progress). Resolves with the parsed JSON body. */
export function uploadFiles(files: File[], onProgress: (fraction: number) => void): Promise<{ ai_enabled: boolean; results: UploadResult[] }> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const f of files) form.append("files", f, f.name);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/uploads");
    xhr.withCredentials = true;
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as { ai_enabled: boolean; results: UploadResult[] });
      else {
        const detail = (body as { detail?: unknown } | null)?.detail;
        reject(new Error(typeof detail === "string" ? detail : xhr.status === 413 ? "Files are too large" : "Upload failed"));
      }
    };
    xhr.onerror = () => reject(new Error("Upload failed — check your connection"));
    xhr.send(form);
  });
}
