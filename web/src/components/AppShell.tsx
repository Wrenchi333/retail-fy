"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { api, ApiError, type Me } from "@/lib/api";
import { APP_NAME } from "@/lib/brand";

import { isActive, SIDEBAR, TABS } from "./nav";
import { clearCachedPages } from "./pwa";
import { ThemeToggleButton } from "./ThemeControls";

type Session = { me: Me; setMe: (me: Me) => void; signOut: () => Promise<void> };

// Remembered on this device so a cached page (e.g. the calculator) still opens offline.
// Only names and ids — no money data.
const ME_KEY = "rfy-me";
function rememberMe(me: Me | null) {
  try {
    if (me) localStorage.setItem(ME_KEY, JSON.stringify(me));
    else localStorage.removeItem(ME_KEY);
  } catch {
    /* storage unavailable */
  }
}
function rememberedMe(): Me | null {
  try {
    const raw = localStorage.getItem(ME_KEY);
    return raw ? (JSON.parse(raw) as Me) : null;
  } catch {
    return null;
  }
}
const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside AppShell");
  return ctx;
}

function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <Link href="/dashboard" className="flex min-h-11 items-center gap-2" aria-label={`${APP_NAME} home`}>
      <span className="grid size-8 shrink-0 place-items-center rounded-md bg-accent font-display text-sm text-accent-fg">
        ₹
      </span>
      {!compact && <span className="font-display text-lg leading-none">{APP_NAME}</span>}
    </Link>
  );
}

/** Shown until the owner clicks the link in the welcome email. */
function VerifyEmailBanner({ email }: { email: string }) {
  const [note, setNote] = useState<string | null>(null);
  async function resend() {
    try {
      setNote((await api<{ detail: string }>("/api/auth/email/resend", { method: "POST" })).detail);
    } catch (err) {
      setNote(err instanceof ApiError ? err.message : "Could not send the email");
    }
  }
  return (
    <p role="status" className="mx-auto mb-4 max-w-6xl rounded-lg border border-border bg-surface px-3 py-2 text-sm">
      Please confirm your email: open the link we sent to <b className="break-all">{email}</b>.{" "}
      {note ?? (
        <button type="button" onClick={resend} className="font-semibold text-accent underline underline-offset-4">
          Send it again
        </button>
      )}
    </p>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);

  const signOut = useCallback(async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    rememberMe(null);
    clearCachedPages();
    router.replace("/login");
  }, [router]);

  useEffect(() => {
    api<Me>("/api/auth/me")
      .then((m) => {
        setMe(m);
        rememberMe(m);
      })
      .catch(async (e) => {
        if (e instanceof ApiError && e.status === 401) {
          // Stale cookie: clear it so middleware stops sending us back here.
          rememberMe(null);
          await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
          router.replace(`/login?next=${encodeURIComponent(pathname)}`);
        } else if (e instanceof ApiError && e.status === 0 && rememberedMe()) {
          // No connection: open with the remembered shop; pages that need data show their own errors.
          setMe(rememberedMe());
          setOffline(true);
        } else {
          setError(e instanceof Error ? e.message : "Something went wrong");
        }
      });
    // Only on first load; pages refresh `me` through setMe when they change it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (error) {
    return (
      <div className="grid min-h-dvh place-items-center p-6 text-center">
        <div>
          <p className="font-display text-xl">Can&apos;t load {APP_NAME}</p>
          <p className="mt-2 text-muted">{error}</p>
          <button className="mt-4 min-h-11 font-semibold text-accent underline" onClick={() => location.reload()}>
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (!me) {
    return (
      <div className="grid min-h-dvh place-items-center" role="status" aria-label="Loading">
        <span className="size-6 animate-spin rounded-full border-2 border-accent border-t-transparent" />
      </div>
    );
  }

  return (
    <SessionContext.Provider value={{ me, setMe, signOut }}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-bg focus:p-2">
        Skip to content
      </a>

      {/* Sidebar: icon rail on tablets, full on desktop */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-20 flex-col border-r border-border bg-bg px-3 py-4 md:flex lg:w-60 lg:px-4">
        <div className="mb-6 px-2">
          <span className="lg:hidden">
            <Logo compact />
          </span>
          <span className="hidden lg:block">
            <Logo />
          </span>
        </div>
        <nav aria-label="Main" className="flex flex-1 flex-col gap-1">
          {SIDEBAR.map(({ href, label, icon: Icon }) => {
            const active = isActive(pathname, href);
            return (
              <Link
                key={href}
                href={href}
                title={label}
                aria-current={active ? "page" : undefined}
                className={clsx(
                  "flex min-h-11 items-center gap-3 rounded-lg px-3 text-[15px] font-medium transition-colors",
                  "justify-center lg:justify-start",
                  active ? "bg-fg text-bg" : "text-muted hover:bg-surface hover:text-fg",
                )}
              >
                <Icon className="size-5 shrink-0" aria-hidden />
                <span className="sr-only lg:not-sr-only">{label}</span>
              </Link>
            );
          })}
        </nav>
        <ThemeToggleButton withLabel />
        <div className="mt-4 hidden border-t border-border pt-4 lg:block">
          <p className="truncate text-sm font-semibold">{me.shop.name}</p>
          <p className="truncate text-xs text-muted">{me.user.full_name}</p>
        </div>
      </aside>

      {/* Phone header */}
      <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-border bg-bg/95 px-4 backdrop-blur md:hidden">
        <Logo />
        <span className="max-w-[50%] truncate text-sm text-muted">{me.shop.name}</span>
      </header>

      <main id="main" className="min-w-0 px-4 pb-28 pt-5 sm:px-6 md:ml-20 md:pb-10 md:pt-8 lg:ml-60 lg:px-10">
        {offline && (
          <p role="status" className="mx-auto mb-4 max-w-6xl rounded-lg border border-border bg-surface px-3 py-2 text-sm">
            You&apos;re offline. The GST calculator works; sales, invoices and scans need a connection.
          </p>
        )}
        {!me.user.email_verified_at && <VerifyEmailBanner email={me.user.email} />}
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>

      {/* Phone bottom tab bar */}
      <nav
        aria-label="Main"
        className="pb-safe fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-border bg-bg/95 backdrop-blur md:hidden"
      >
        {TABS.map(({ href, label, icon: Icon }) => {
          const active = isActive(pathname, href);
          const scan = href === "/scan";
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={clsx(
                "flex min-h-14 flex-col items-center justify-center gap-0.5 text-[11px] font-medium",
                active ? "text-accent" : "text-muted",
              )}
            >
              <span className={clsx(scan && "grid size-9 place-items-center rounded-full bg-accent text-accent-fg")}>
                <Icon className="size-5" aria-hidden />
              </span>
              {label}
            </Link>
          );
        })}
      </nav>
    </SessionContext.Provider>
  );
}
