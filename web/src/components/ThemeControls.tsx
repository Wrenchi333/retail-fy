"use client";

import { Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

import { Segmented } from "@/components/Segmented";
import { getTheme, resolvedTheme, setTheme, type ThemeChoice } from "@/lib/theme";

function useTheme() {
  const [choice, setChoice] = useState<ThemeChoice>("system");
  const [resolved, setResolved] = useState<"light" | "dark">("light");
  useEffect(() => {
    const sync = () => {
      setChoice(getTheme());
      setResolved(resolvedTheme());
    };
    sync();
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", sync);
    window.addEventListener("rfy-theme", sync);
    return () => {
      mq.removeEventListener("change", sync);
      window.removeEventListener("rfy-theme", sync);
    };
  }, []);
  return { choice, resolved };
}

/** System / Light / Dark — for Settings. */
export function ThemePicker() {
  const { choice } = useTheme();
  return (
    <Segmented
      legend="Appearance"
      value={choice}
      onChange={(v) => setTheme(v)}
      options={[
        { value: "system", label: "System" },
        { value: "light", label: "Light" },
        { value: "dark", label: "Dark" },
      ]}
      className="max-w-sm"
    />
  );
}

/** One-tap light/dark switch for the sidebar. */
export function ThemeToggleButton({ withLabel = false }: { withLabel?: boolean }) {
  const { resolved } = useTheme();
  const next = resolved === "dark" ? "light" : "dark";
  const Icon = resolved === "dark" ? Sun : Moon;
  return (
    <button
      type="button"
      onClick={() => setTheme(next)}
      className="flex min-h-11 w-full items-center justify-center gap-3 rounded-lg px-3 text-[15px] font-medium text-muted hover:bg-surface hover:text-fg lg:justify-start"
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
    >
      <Icon className="size-5 shrink-0" aria-hidden />
      {withLabel && <span className="hidden lg:inline">{next === "dark" ? "Dark mode" : "Light mode"}</span>}
    </button>
  );
}
