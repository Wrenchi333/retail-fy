/** API shapes. Money and quantities arrive as decimal strings. */

export type Kind = "sale" | "purchase" | "expense";
export type PaymentStatus = "paid" | "unpaid";
export type SupplyType = "intra" | "inter";
export type Period = "daily" | "weekly" | "monthly" | "annual";

export type InvoiceSummary = {
  id: string;
  kind: Kind;
  invoice_number: string | null;
  date: string;
  party_name: string | null;
  party_gstin: string | null;
  expense_category: string | null;
  taxable_value: string;
  tax_total: string;
  grand_total: string;
  payment_status: PaymentStatus;
  due_date: string | null;
  source: string;
  overdue: boolean;
};

export type InvoiceLine = {
  id: string;
  product_id: string | null;
  line_no: number;
  name: string;
  hsn: string | null;
  qty: string;
  unit: string;
  rate_before_gst: string;
  gst_percent: string;
  taxable_value: string;
  cgst: string;
  sgst: string;
  igst: string;
  line_total: string;
};

export type Invoice = InvoiceSummary & {
  party_state_code: string | null;
  supply_type: SupplyType;
  cgst: string;
  sgst: string;
  igst: string;
  round_off: string;
  printed_total: string | null;
  notes: string | null;
  upload_id: string | null;
  total_mismatch: boolean;
  items: InvoiceLine[];
};

export type InvoicePage = {
  items: InvoiceSummary[];
  total: number;
  page: number;
  page_size: number;
  counts: Record<"all" | Kind, number>;
  total_amount: string;
};

export type Product = { id: string; name: string; hsn: string | null; default_gst_percent: string | null; unit: string };

export type Figures = {
  sales: string;
  purchases: string;
  expenses: string;
  gross_profit: string;
  net_profit: string;
  margin_pct: string | null;
  output_gst: string;
  itc: string;
  net_gst_payable: string;
  sale_count: number;
};

export type Bucket = Figures & { start: string; end: string; label: string };

export type PL = { period: Period; start: string; end: string; buckets: Bucket[]; totals: Figures };

export type ProductStat = {
  product_id: string;
  name: string;
  unit: string;
  units_sold: string;
  revenue: string;
  avg_sell: string | null;
  avg_buy: string | null;
  margin_pct: string | null;
  gross_profit: string | null;
};

export type Dashboard = {
  today: string;
  today_figures: Figures;
  month: Figures;
  previous_month: Figures;
  six_months: PL;
  top_products: ProductStat[];
  latest_invoices: InvoiceSummary[];
  unpaid_count: number;
  overdue_count: number;
};

/** GET /api/analytics/forecast — expected units per product for the next 7 days (api/app/services/forecast.py). */
export type Forecast = {
  today: string;
  days: string[];
  history_start: string | null;
  /** Error of 7-day totals on the last 28 days, in %: the model vs two simple baselines. */
  accuracy: { holdout_days: number; wape_model: number; wape_last_week: number; wape_average: number; average_days: number } | null;
  products: { product_id: string; name: string; unit: string; daily: number[]; next_7: number; last_7: number }[];
  message: string | null;
};

/** GET /api/inventory — stock in hand = bought − sold + adjustments (api/app/services/inventory.py). */
export type StockStatus = "out" | "low" | "ok";
export type StockLine = {
  product_id: string;
  name: string;
  unit: string;
  in_stock: string;
  avg_cost: string | null;
  stock_value: string | null;
  last_sold: string | null;
  expected_daily: number | null;
  days_left: number | null;
  status: StockStatus;
};
export type Inventory = {
  today: string;
  stock_value: string;
  low_count: number;
  out_count: number;
  forecast_message: string | null;
  items: StockLine[];
};
export type AdjustReason = "opening" | "damaged" | "lost" | "count" | "other";

export const KIND_LABEL: Record<Kind, string> = { sale: "Sale", purchase: "Purchase", expense: "Expense" };
export const PARTY_LABEL: Record<Kind, string> = { sale: "Customer", purchase: "Supplier", expense: "Paid to" };

/** decimal string → number (null-safe) */
export const n = (v: string | null | undefined): number => (v == null || v === "" ? 0 : Number(v));
