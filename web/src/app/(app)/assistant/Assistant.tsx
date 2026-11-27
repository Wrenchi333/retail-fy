"use client";

// The AI assistant page: chat history (sidebar on desktop, dialog on phones), the conversation, and the input box.
// The open chat's id lives in the URL (?c=<id>), so a chat can be bookmarked and the Back button works.
import clsx from "clsx";
import { ArrowUp, Bot, Check, History, Loader2, MessageSquarePlus, Square, Trash2, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui";
import { api } from "@/lib/api";
import {
  createSseParser,
  TOPICS,
  toUiMessages,
  type ChatSession,
  type StoredMessage,
  type ToolActivity,
  type UiMessage,
} from "@/lib/chat";

import { Markdown } from "./Markdown";

const DISCLAIMER = "Not a CA — general guidance from your saved data. Confirm filings with your CA or on gst.gov.in.";

export function Assistant() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const activeId = params.get("c");

  const [enabled, setEnabled] = useState<boolean | null>(null); // null while checking whether the server has an AI key
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [loadError, setLoadError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null); // cancels the answer in progress (Stop button)
  const sessionRef = useRef<string | null>(activeId); // current chat id, readable inside the streaming callback
  const skipLoadRef = useRef(false); // set when the server creates a new chat mid-answer, so we don't reload it
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);

  const refreshSessions = useCallback(() => {
    api<ChatSession[]>("/api/chat/sessions").then(setSessions).catch(() => undefined);
  }, []);

  useEffect(() => {
    api<{ ai_enabled: boolean }>("/api/chat/status")
      .then((s) => setEnabled(s.ai_enabled))
      .catch(() => setEnabled(false));
    refreshSessions();
  }, [refreshSessions]);

  // Load a saved chat when the URL changes (but not right after we created it while streaming).
  useEffect(() => {
    sessionRef.current = activeId;
    if (skipLoadRef.current) {
      skipLoadRef.current = false;
      return;
    }
    abortRef.current?.abort();
    setLoadError(null);
    if (!activeId) {
      setMessages([]);
      return;
    }
    api<{ messages: StoredMessage[] }>(`/api/chat/sessions/${activeId}`)
      .then((d) => setMessages(toUiMessages(d.messages)))
      .catch(() => setLoadError("This chat couldn't be opened."));
  }, [activeId]);

  // Keep the newest message in view while answering, unless the reader scrolled up.
  useEffect(() => {
    const nearBottom = window.innerHeight + window.scrollY >= document.body.scrollHeight - 240;
    if (nearBottom || busy) endRef.current?.scrollIntoView({ block: "end" });
  }, [messages, busy]);

  const go = (id: string | null) => router.replace(id ? `${pathname}?c=${id}` : pathname, { scroll: false });

  function updateLast(fn: (m: UiMessage) => UiMessage) {
    setMessages((ms) => (ms.length ? [...ms.slice(0, -1), fn(ms[ms.length - 1])] : ms));
  }

  /**
   * Sends a question and streams the answer. The API replies with server-sent events:
   *   session → id of the chat (new chats get one on their first message)
   *   delta   → the next piece of answer text
   *   tool    → the assistant is looking something up (e.g. profit for a month): status running, then done/error
   *   error   → the answer failed part-way
   *   done    → the answer is saved (not needed here; the stream simply ends)
   * Sent by api/app/chat/service.py.
   */
  async function send(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setBusy(true);
    setStatus("Assistant is answering…");
    // Show the question at once, plus an empty answer bubble that fills in as text arrives.
    setMessages((ms) => [
      ...ms,
      { key: crypto.randomUUID(), role: "user", text: message, tools: [] },
      { key: crypto.randomUUID(), role: "assistant", text: "", tools: [], streaming: true },
    ]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ message, session_id: sessionRef.current ?? undefined }),
        signal: controller.signal,
      });
      if (!res.ok || !res.body) {
        const body = await res.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : "The assistant couldn't answer right now.");
      }
      const parse = createSseParser((e) => {
        if (e.event === "session") {
          if (sessionRef.current !== e.data.id) {
            sessionRef.current = e.data.id;
            skipLoadRef.current = true;
            go(e.data.id);
          }
        } else if (e.event === "delta") {
          updateLast((m) => ({ ...m, text: m.text + e.data.text }));
        } else if (e.event === "tool") {
          const t: ToolActivity = e.data;
          // the done/error update replaces that tool's "running" chip; a new lookup adds a chip
          updateLast((m) => {
            const i = m.tools.findIndex((x) => x.name === t.name && x.status === "running");
            const tools = i >= 0 ? m.tools.map((x, j) => (j === i ? t : x)) : [...m.tools, t];
            return { ...m, tools };
          });
        } else if (e.event === "error") {
          updateLast((m) => ({ ...m, error: e.data.message }));
        }
      });
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        parse(decoder.decode(value, { stream: true }));
      }
      setStatus("Answer ready.");
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        updateLast((m) => ({ ...m, text: m.text ? `${m.text} …` : m.text, error: m.text ? undefined : "Stopped." }));
        setStatus("Stopped.");
      } else {
        updateLast((m) => ({ ...m, error: (err as Error).message || "Something went wrong." }));
        setStatus("");
      }
    } finally {
      updateLast((m) => ({ ...m, streaming: false }));
      setBusy(false);
      abortRef.current = null;
      refreshSessions();
      textareaRef.current?.focus();
    }
  }

  async function removeSession(id: string) {
    await api(`/api/chat/sessions/${id}`, { method: "DELETE" }).catch(() => undefined);
    setSessions((s) => s.filter((x) => x.id !== id));
    if (id === activeId) go(null);
  }

  const historyList = (
    <ChatHistory
      sessions={sessions}
      activeId={activeId}
      onOpen={(id) => {
        dialogRef.current?.close();
        go(id);
      }}
      onNew={() => {
        dialogRef.current?.close();
        go(null);
      }}
      onDelete={removeSession}
    />
  );

  const empty = messages.length === 0;

  return (
    <div className="lg:grid lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-6">
      <aside className="hidden lg:block" aria-label="Chat history">
        <div className="sticky top-8">{historyList}</div>
      </aside>

      <div className="min-w-0">
        <header className="mb-4 flex items-center justify-between gap-3">
          <h1 className="font-display text-2xl sm:text-3xl">Assistant</h1>
          <div className="flex gap-2 lg:hidden">
            <button
              type="button"
              onClick={() => dialogRef.current?.showModal()}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-semibold"
            >
              <History className="size-4" aria-hidden /> Chats
            </button>
            {!empty && (
              <button type="button" onClick={() => go(null)} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-border px-3 text-sm font-semibold">
                <MessageSquarePlus className="size-4" aria-hidden /> New
              </button>
            )}
          </div>
        </header>

        {enabled === false && (
          <div className="mb-4">
            <Alert tone="info">The assistant isn&apos;t set up on this server (no AI key). Everything else in the app still works.</Alert>
          </div>
        )}
        {loadError && (
          <div className="mb-4">
            <Alert>{loadError}</Alert>
          </div>
        )}

        {empty ? (
          <Welcome onAsk={send} disabled={!enabled || busy} />
        ) : (
          <div role="log" aria-label="Conversation" className="space-y-5 pb-44 md:pb-36">
            {messages.map((m) => (
              <Message key={m.key} m={m} />
            ))}
            <div ref={endRef} />
          </div>
        )}

        <p className="sr-only" role="status" aria-live="polite">
          {status}
        </p>

        <Composer
          value={input}
          onChange={setInput}
          onSend={() => send(input)}
          onStop={() => abortRef.current?.abort()}
          busy={busy}
          disabled={!enabled}
          textareaRef={textareaRef}
        />
      </div>

      <dialog
        ref={dialogRef}
        aria-label="Chat history"
        className="m-0 ml-auto h-dvh max-h-dvh w-[85vw] max-w-sm bg-bg p-4 text-fg backdrop:bg-black/50 lg:hidden"
        onClick={(e) => e.target === dialogRef.current && dialogRef.current?.close()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="font-display text-lg">Chats</h2>
          <button type="button" onClick={() => dialogRef.current?.close()} className="grid size-11 place-items-center rounded-lg hover:bg-surface" aria-label="Close">
            <X className="size-5" aria-hidden />
          </button>
        </div>
        {historyList}
      </dialog>
    </div>
  );
}

function ChatHistory({
  sessions,
  activeId,
  onOpen,
  onNew,
  onDelete,
}: {
  sessions: ChatSession[];
  activeId: string | null;
  onOpen: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
}) {
  return (
    <div>
      <button type="button" onClick={onNew} className="mb-3 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg bg-fg px-3 font-semibold text-bg">
        <MessageSquarePlus className="size-4" aria-hidden /> New chat
      </button>
      {sessions.length === 0 ? (
        <p className="text-sm text-muted">Your chats will appear here.</p>
      ) : (
        <ul className="space-y-1">
          {sessions.map((s) => (
            <li key={s.id} className={clsx("group flex items-center rounded-lg", s.id === activeId ? "bg-surface" : "hover:bg-surface/60")}>
              <button
                type="button"
                onClick={() => onOpen(s.id)}
                aria-current={s.id === activeId ? "true" : undefined}
                className="min-h-11 min-w-0 flex-1 truncate px-3 text-left text-sm"
                title={s.title}
              >
                {s.title}
              </button>
              <button
                type="button"
                onClick={() => onDelete(s.id)}
                className="grid size-11 shrink-0 place-items-center rounded-lg text-muted opacity-70 hover:text-negative group-hover:opacity-100"
                aria-label={`Delete chat: ${s.title}`}
              >
                <Trash2 className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Welcome({ onAsk, disabled }: { onAsk: (q: string) => void; disabled: boolean }) {
  return (
    <div className="pb-44 md:pb-36">
      <div className="mb-5 flex items-start gap-3 rounded-xl border border-border p-4">
        <Bot className="mt-0.5 size-6 shrink-0 text-accent" aria-hidden />
        <div>
          <p className="font-semibold">Ask about GST, your profit, stock, loans or payments.</p>
          <p className="mt-1 text-sm text-muted">
            It can look at your own sales, purchases and GST. Ask in English, Hindi or Hinglish. {DISCLAIMER}
          </p>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {TOPICS.map((t) => (
          <section key={t.title} aria-labelledby={`topic-${t.title}`} className="rounded-xl border border-border p-4">
            <h2 id={`topic-${t.title}`} className="font-display">
              {t.title}
            </h2>
            <p className="text-sm text-muted">{t.blurb}</p>
            <ul className="mt-3 flex flex-wrap gap-2">
              {t.questions.map((q) => (
                <li key={q}>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => onAsk(q)}
                    className="min-h-11 rounded-full border border-border px-3 py-2 text-left text-sm hover:border-fg disabled:opacity-50"
                  >
                    {q}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </div>
  );
}

function Message({ m }: { m: UiMessage }) {
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-fg px-4 py-2.5 text-[15px] text-bg">
          <span className="sr-only">You: </span>
          {m.text}
        </p>
      </div>
    );
  }
  return (
    <div className="flex gap-3">
      <span className="mt-1 grid size-8 shrink-0 place-items-center rounded-full bg-accent text-accent-fg" aria-hidden>
        <Bot className="size-4" />
      </span>
      <div className="min-w-0 flex-1">
        <span className="sr-only">Assistant: </span>
        {m.tools.length > 0 && (
          <ul className="mb-2 flex flex-wrap gap-1.5" aria-label="Looked up">
            {m.tools.map((t, i) => (
              <li key={`${t.name}-${i}`} className="inline-flex items-center gap-1 rounded-full bg-surface px-2.5 py-1 text-xs text-muted">
                {t.status === "running" ? <Loader2 className="size-3 animate-spin" aria-hidden /> : <Check className="size-3" aria-hidden />}
                {t.label}
              </li>
            ))}
          </ul>
        )}
        {m.text ? <Markdown text={m.text} /> : m.streaming && !m.tools.length ? <TypingDots /> : null}
        {m.error && (
          <p className="mt-2 rounded-lg border border-negative/40 bg-accent-soft px-3 py-2 text-sm text-negative" role="alert">
            {m.error}
          </p>
        )}
      </div>
    </div>
  );
}

function TypingDots() {
  return (
    <span className="inline-flex gap-1 py-2" aria-hidden>
      {[0, 150, 300].map((d) => (
        <span key={d} className="size-2 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />
      ))}
    </span>
  );
}

function Composer({
  value,
  onChange,
  onSend,
  onStop,
  busy,
  disabled,
  textareaRef,
}: {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  onStop: () => void;
  busy: boolean;
  disabled: boolean;
  textareaRef: React.RefObject<HTMLTextAreaElement | null>;
}) {
  // Grow with the text up to ~6 lines.
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
    el.style.overflowY = el.scrollHeight > 160 ? "auto" : "hidden";
  }, [value, textareaRef]);

  return (
    <div className="pb-safe fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 border-t border-border bg-bg/95 px-3 pb-2 pt-2 backdrop-blur md:sticky md:bottom-0 md:mx-0 md:border-0 md:bg-bg md:px-0 md:pb-4 md:pt-3 md:backdrop-blur-none">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSend();
        }}
        className="mx-auto flex max-w-6xl items-end gap-2 rounded-2xl border border-border bg-bg p-2 shadow-sm focus-within:border-fg"
      >
        <label htmlFor="chat-input" className="sr-only">
          Message the assistant
        </label>
        <textarea
          id="chat-input"
          ref={textareaRef}
          rows={1}
          value={value}
          maxLength={2000}
          disabled={disabled}
          placeholder={disabled ? "Assistant unavailable" : "Ask about GST, profit, stock…"}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              onSend();
            }
          }}
          className="max-h-40 min-h-11 flex-1 resize-none bg-transparent px-2 py-2.5 text-base outline-none placeholder:text-muted"
        />
        {busy ? (
          <button type="button" onClick={onStop} className="grid size-11 shrink-0 place-items-center rounded-xl bg-fg text-bg" aria-label="Stop answering">
            <Square className="size-4 fill-current" aria-hidden />
          </button>
        ) : (
          <button
            type="submit"
            disabled={disabled || !value.trim()}
            className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent text-accent-fg disabled:opacity-40"
            aria-label="Send"
          >
            <ArrowUp className="size-5" aria-hidden />
          </button>
        )}
      </form>
      <p className="mx-auto mt-1.5 max-w-6xl px-1 text-center text-[11px] text-muted">{DISCLAIMER}</p>
    </div>
  );
}
