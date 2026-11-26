/** "26 Nov 2026" from an ISO date (no timezone shifts). */
export function formatDate(iso: string, opts: { year?: boolean } = {}): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return dt.toLocaleDateString("en-IN", { day: "numeric", month: "short", ...(opts.year === false ? {} : { year: "numeric" }) });
}

export function isoDate(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

/** Named date ranges for filters. */
export function dateRange(name: string, today = new Date()): { from?: string; to?: string } {
  const y = today.getFullYear();
  const m = today.getMonth();
  switch (name) {
    case "this-month":
      return { from: isoDate(new Date(y, m, 1)) };
    case "last-month":
      return { from: isoDate(new Date(y, m - 1, 1)), to: isoDate(new Date(y, m, 0)) };
    case "90d":
      return { from: isoDate(new Date(y, m, today.getDate() - 89)) };
    case "this-fy":
      return { from: isoDate(new Date(m >= 3 ? y : y - 1, 3, 1)) };
    default:
      return {};
  }
}

export const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
