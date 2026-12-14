"use client";

import { useEffect, useState } from "react";

/** Flips data-theme on <html>; dark mode is a selected set of steps, not a flip. */
export function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark" | null>(null);

  useEffect(() => {
    const stored = window.localStorage.getItem("theme");
    if (stored === "light" || stored === "dark") {
      setTheme(stored);
      document.documentElement.dataset.theme = stored;
    }
  }, []);

  function toggle() {
    const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const current = theme ?? (prefersDark ? "dark" : "light");
    const next = current === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    window.localStorage.setItem("theme", next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label="Toggle colour theme"
      style={{
        background: "var(--surface-1)",
        color: "var(--text-secondary)",
        border: "1px solid var(--border)",
        borderRadius: 6,
        padding: "5px 10px",
        cursor: "pointer",
        font: "inherit",
        fontSize: 13,
      }}
    >
      {theme === "dark" ? "Light" : "Dark"} mode
    </button>
  );
}
