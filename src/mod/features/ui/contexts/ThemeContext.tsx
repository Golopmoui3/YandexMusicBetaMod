import { createContext, ReactNode, use, useEffect, useState } from "react";

type ThemeMode = "light" | "dark" | "system";

type ThemeType = {
  theme: ThemeMode;
  resolvedTheme: "light" | "dark";
  setTheme: (theme: string) => void;
};

const VALID_THEMES = new Set<ThemeMode>(["light", "dark", "system"]);

function normalizeTheme(value: unknown, fallback: ThemeMode = "system"): ThemeMode {
  return typeof value === "string" && VALID_THEMES.has(value as ThemeMode) ? (value as ThemeMode) : fallback;
}

export const ThemeContext = createContext<ThemeType | null>(null);

export function ThemeProvider({
  children,
  defaultTheme = "system",
  storageKey = "shadcn-ui-theme",
}: {
  children: ReactNode;
  defaultTheme?: string;
  storageKey?: string;
}) {
  const safeDefault = normalizeTheme(defaultTheme, "system");
  const [theme, setThemeState] = useState<ThemeMode>(() => {
    try {
      return normalizeTheme(localStorage.getItem(storageKey), safeDefault);
    } catch {
      return safeDefault;
    }
  });
  const [systemTheme, setSystemTheme] = useState<"light" | "dark">(() =>
    window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light",
  );

  useEffect(() => {
    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    const handleChange = (event: MediaQueryListEvent) => {
      setSystemTheme(event.matches ? "dark" : "light");
    };
    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, []);

  const resolvedTheme: "light" | "dark" = theme === "system" ? systemTheme : theme;

  useEffect(() => {
    const root = window.document.documentElement;
    root.classList.remove("light", "dark");
    root.classList.add(resolvedTheme);
  }, [resolvedTheme]);

  return (
    <ThemeContext
      value={{
        theme,
        resolvedTheme,
        setTheme: (nextTheme: string) => {
          const normalized = normalizeTheme(nextTheme, safeDefault);
          try {
            localStorage.setItem(storageKey, normalized);
          } catch {}
          setThemeState(normalized);
        },
      }}
    >
      {children}
    </ThemeContext>
  );
}

export function useTheme(): ThemeType {
  const context = use(ThemeContext);

  if (context === null) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }

  return context;
}
