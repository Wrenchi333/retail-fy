import { api } from "./api";

export type GstRate = {
  id: string;
  item: string;
  category: string;
  hsn: string;
  rate: number;
  previous_rate: number | null;
  note: string | null;
  keywords: string | null;
};

export type GstRateTable = {
  as_of: string | null;
  categories: string[];
  slabs: number[];
  items: GstRate[];
};

type RawTable = Omit<GstRateTable, "items" | "slabs"> & {
  slabs: string[];
  items: (Omit<GstRate, "rate" | "previous_rate"> & { rate: string; previous_rate: string | null })[];
};

let cache: Promise<GstRateTable> | null = null;

/** The whole table (~100 rows) is fetched once per page load and filtered in the browser. */
export function loadGstRates(): Promise<GstRateTable> {
  cache ??= api<RawTable>("/api/gst-rates")
    .then((t) => ({
      ...t,
      slabs: t.slabs.map(Number),
      items: t.items.map((i) => ({
        ...i,
        rate: Number(i.rate),
        previous_rate: i.previous_rate == null ? null : Number(i.previous_rate),
      })),
    }))
    .catch((e) => {
      cache = null;
      throw e;
    });
  return cache;
}

/** Every word must appear in item, category, HSN or keywords; item-name matches rank first. */
export function searchRates(items: GstRate[], query: string): GstRate[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return items;
  const scored: { r: GstRate; score: number }[] = [];
  for (const r of items) {
    const name = r.item.toLowerCase();
    const hay = `${name} ${r.category} ${r.hsn} ${r.keywords ?? ""}`.toLowerCase();
    if (!words.every((w) => hay.includes(w))) continue;
    const first = words[0];
    const score = name.startsWith(first) ? 0 : name.includes(first) ? 1 : (r.keywords ?? "").toLowerCase().includes(first) ? 2 : 3;
    scored.push({ r, score });
  }
  return scored.sort((a, b) => a.score - b.score).map((s) => s.r);
}

/** "18%" · "0.25%" · "Nil" */
export function rateLabel(rate: number): string {
  return rate === 0 ? "Nil" : `${rate}%`;
}

export function formatAsOf(iso: string | null): string {
  if (!iso) return "";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export const CBIC_RATES_URL = "https://cbic-gst.gov.in/gst-goods-services-rates.html";
