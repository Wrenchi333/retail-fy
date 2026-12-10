export type ChatSession = { id: string; title: string; created_at: string; updated_at: string };
export type StoredMessage = { id: string; role: "user" | "assistant" | "tool"; content: string; tool_name: string | null; created_at: string };

export type ToolActivity = { name: string; label: string; status: "running" | "done" | "error" };

export type UiMessage = {
  key: string;
  role: "user" | "assistant";
  text: string;
  tools: ToolActivity[];
  streaming?: boolean;
  error?: string;
};

export const TOOL_LABELS: Record<string, string> = {
  get_pl: "Profit & loss",
  top_products: "Top products",
  product_margins: "Product margins",
  find_invoices: "Invoices",
  gst_rate_lookup: "GST rate table",
  gst_due_summary: "GST summary",
  search_gst_documents: "GST documents",
};

export type StreamEvent =
  | { event: "session"; data: { id: string; title: string } }
  | { event: "tool"; data: ToolActivity }
  | { event: "delta"; data: { text: string } }
  | { event: "done"; data: { message_id: string; model: string | null } }
  | { event: "error"; data: { message: string } };

/** Parse a text/event-stream body into events (handles chunks split mid-event). */
export function createSseParser(onEvent: (e: StreamEvent) => void) {
  let buffer = "";
  return (chunk: string) => {
    buffer += chunk.replace(/\r\n/g, "\n");
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (!data.length) continue;
      try {
        onEvent({ event, data: JSON.parse(data.join("\n")) } as StreamEvent);
      } catch {
        /* ignore malformed events */
      }
    }
  };
}

/** Rebuild the conversation from saved rows: tool rows attach to the answer that follows them. */
export function toUiMessages(rows: StoredMessage[]): UiMessage[] {
  const out: UiMessage[] = [];
  let pendingTools: ToolActivity[] = [];
  for (const r of rows) {
    if (r.role === "tool") {
      if (r.tool_name) pendingTools.push({ name: r.tool_name, label: TOOL_LABELS[r.tool_name] ?? r.tool_name, status: "done" });
    } else if (r.role === "user") {
      out.push({ key: r.id, role: "user", text: r.content, tools: [] });
      pendingTools = [];
    } else {
      out.push({ key: r.id, role: "assistant", text: r.content, tools: pendingTools });
      pendingTools = [];
    }
  }
  return out;
}

export const TOPICS: { title: string; blurb: string; questions: string[] }[] = [
  {
    title: "GST & taxation",
    blurb: "Rates, returns, input credit",
    questions: ["What's the GST on ghee and biscuits now?", "How much GST do I owe this month?", "When are GSTR-1 and GSTR-3B due?", "Should I choose the composition scheme?"],
  },
  {
    title: "Profit & pricing",
    blurb: "Margins, costs, cash flow",
    questions: ["How has my profit changed over the last few months?", "Which products earn me the most?", "Which items have the lowest margin?", "Mera is mahine ka profit kitna hai?"],
  },
  {
    title: "Stock & accounts",
    blurb: "Inventory, bills, bookkeeping",
    questions: ["What sold the most this month?", "Show my unpaid supplier bills", "How should I plan stock for the festive season?", "How do I record cash sales properly?"],
  },
  {
    title: "Banking, loans & UPI",
    blurb: "Payments, credit, schemes",
    questions: ["What loans can a kirana store apply for?", "How can I build a good credit history for my shop?", "UPI vs card payments — what should I accept?", "Current account ya savings account — kaunsa lein?"],
  },
];
