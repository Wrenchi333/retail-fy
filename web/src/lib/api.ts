export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public fields: Record<string, string> = {},
    /** Structured error body, e.g. { code: "duplicate_invoice", duplicate_of: "…" } */
    public data: Record<string, unknown> | null = null,
  ) {
    super(message);
  }
}

type FastApiDetail = string | { loc?: (string | number)[]; msg: string }[];

function parseError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: FastApiDetail } | null)?.detail;
  if (Array.isArray(detail)) {
    const fields: Record<string, string> = {};
    for (const d of detail) {
      // ["body", "lines", 0, "qty"] → "lines.0.qty"; model-level errors → "form"
      const path = (d.loc ?? []).filter((p) => p !== "body" && p !== "query").join(".");
      fields[path || "form"] ??= d.msg.replace(/^Value error, /, "");
    }
    return new ApiError(status, Object.values(fields)[0] ?? "Please check the form", fields);
  }
  if (typeof detail === "string") return new ApiError(status, detail);
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") {
    return new ApiError(status, (detail as { message: string }).message, {}, detail as Record<string, unknown>);
  }
  return new ApiError(status, status >= 500 ? "Server error — please try again" : "Request failed");
}

/** fetch wrapper for our own API: same-origin cookies, JSON in/out, FastAPI errors → ApiError. */
export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init;
  let res: Response;
  try {
    res = await fetch(path, {
      credentials: "same-origin",
      ...rest,
      headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection.");
  }
  const body = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw parseError(res.status, body);
  return body as T;
}

export type Shop = {
  id: string;
  name: string;
  legal_name: string | null;
  gstin: string | null;
  state_code: string;
  state_name: string;
  address: string | null;
  phone: string | null;
};
export type User = { id: string; email: string; full_name: string; role: "owner" | "staff"; totp_enabled: boolean; email_verified_at: string | null };
export type Me = { user: User; shop: Shop };
export type State = { code: string; name: string };
