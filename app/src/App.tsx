import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { Settings } from "./types";
import SeriesPage from "./pages/Series";
import EditorPage from "./pages/Editor";
import SettingsPage from "./pages/Settings";
import TemplatesPage from "./pages/Templates";
import VoicesPage from "./pages/Voices";
import BrandPage from "./pages/Brand";
import MyVoicePage from "./myvoice";

export type Route =
  | { page: "series" }
  | { page: "templates" }
  | { page: "voices" }
  | { page: "myvoice" }
  | { page: "brand" }
  | { page: "settings" }
  | { page: "editor"; id: string };

const NAV: { page: Route["page"]; label: string; icon: string }[] = [
  { page: "series", label: "Серии", icon: "▦" },
  { page: "templates", label: "Шаблоны", icon: "◧" },
  { page: "voices", label: "Голоса", icon: "◉" },
  { page: "myvoice", label: "Мой голос", icon: "◎" },
  { page: "brand", label: "Бренд", icon: "◆" },
  { page: "settings", label: "Настройки", icon: "⚙" },
];

function initialRoute(): Route {
  const h = window.location.hash.replace(/^#\/?/, "");
  if (h.startsWith("editor/")) return { page: "editor", id: h.slice(7) };
  if (["templates", "voices", "myvoice", "brand", "settings"].includes(h)) return { page: h as Route["page"] } as Route;
  return { page: "series" };
}

export default function App() {
  const [route, setRoute] = useState<Route>(initialRoute);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [coreError, setCoreError] = useState<string | null>(null);

  const go = useCallback((r: Route) => {
    setRoute(r);
    window.location.hash = r.page === "editor" ? `editor/${r.id}` : r.page;
  }, []);

  const reloadSettings = useCallback(() => {
    api
      .settings()
      .then((s) => {
        setSettings(s);
        setCoreError(null);
      })
      .catch((e: Error) => setCoreError(e.message));
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(initialRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    reloadSettings();
    const t = window.setInterval(() => {
      if (coreError) reloadSettings();
    }, 4000);
    return () => window.clearInterval(t);
  }, [reloadSettings, coreError]);

  const active = route.page === "editor" ? "series" : route.page;

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo">
          <span className="logo-mark">▶</span>
          <span>Clip Factory</span>
        </div>
        <nav>
          {NAV.map((n) => (
            <button
              key={n.page}
              className={"nav-item" + (active === n.page ? " active" : "")}
              onClick={() => go({ page: n.page } as Route)}
            >
              <span className="nav-icon">{n.icon}</span>
              {n.label}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">Локально · бесплатно</div>
      </aside>
      <main className="main">
        {coreError && <div className="banner error">{coreError}</div>}
        {route.page === "series" && <SeriesPage settings={settings} onOpen={(id) => go({ page: "editor", id })} />}
        {route.page === "editor" && (
          <EditorPage id={route.id} settings={settings} onBack={() => go({ page: "series" })} onSettings={setSettings} />
        )}
        {route.page === "settings" && <SettingsPage settings={settings} onSaved={setSettings} />}
        {route.page === "templates" && <TemplatesPage />}
        {route.page === "voices" && <VoicesPage settings={settings} onSaved={setSettings} />}
        {route.page === "myvoice" && <MyVoicePage />}
        {route.page === "brand" && <BrandPage settings={settings} onSaved={setSettings} />}
      </main>
    </div>
  );
}

export function modelBadge(s: Settings | null): string {
  if (!s) return "—";
  return s.llm.provider === "ollama" ? "Ollama · локально" : "API";
}

export function modelName(s: Settings | null): string {
  if (!s) return "";
  return s.llm.provider === "ollama" ? s.llm.ollama_model : s.llm.api_model;
}
