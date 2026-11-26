import { describe, expect, it } from "vitest";

import { createSseParser, toUiMessages, type StreamEvent } from "./chat";

describe("createSseParser", () => {
  it("parses events split across chunks", () => {
    const got: StreamEvent[] = [];
    const feed = createSseParser((e) => got.push(e));
    feed('event: session\ndata: {"id":"s1","title":"Hi"}\n\nevent: del');
    feed('ta\ndata: {"text":"Nama');
    feed('ste ₹1,000"}\n\nevent: done\r\ndata: {"message_id":"m1","model":null}\r\n\r\n');
    expect(got.map((e) => e.event)).toEqual(["session", "delta", "done"]);
    expect(got[1]).toEqual({ event: "delta", data: { text: "Namaste ₹1,000" } });
  });

  it("skips malformed data", () => {
    const got: StreamEvent[] = [];
    createSseParser((e) => got.push(e))("event: delta\ndata: {oops\n\n");
    expect(got).toEqual([]);
  });
});

describe("toUiMessages", () => {
  it("attaches tool rows to the following answer", () => {
    const at = "2026-11-27T10:00:00Z";
    const ui = toUiMessages([
      { id: "1", role: "user", content: "profit?", tool_name: null, created_at: at },
      { id: "2", role: "tool", content: "", tool_name: "get_pl", created_at: at },
      { id: "3", role: "assistant", content: "₹34k", tool_name: null, created_at: at },
    ]);
    expect(ui.map((m) => [m.role, m.text, m.tools.map((t) => t.label)])).toEqual([
      ["user", "profit?", []],
      ["assistant", "₹34k", ["Profit & loss"]],
    ]);
  });
});
