import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import type { AuthMe, Settings } from "./types";
import { LoginPage } from "./pages/Login";
import SeriesPage from "./pages/Series";
import EditorPage from "./pages/Editor";
import SettingsPage from "./pages/Settings";
import TemplatesPage from "./pages/Templates";
import VoicesPage from "./pages/Voices";
import BrandPage from "./pages/Brand";
import CharacterPage from "./pages/Character";
import { Icon } from "./icons";
import MyVoicePage from "./myvoice";
import StudioPage from "./pages/Studio";
import FirstRun from "./pages/FirstRun";
import SkillsPage from "./pages/Skills";

export type Route =
  | { page: "series" }
  | { page: "templates" }
  | { page: "skills" }
  | { page: "voices" }
  | { page: "character" }
  | { page: "myvoice" }
  | { page: "brand" }
  | { page: "settings" }
  | { page: "editor"; id: string }
  | { page: "script"; id: string };

const NAV: ({ page: Route["page"]; label: string; icon: string } | "sep")[] = [
  { page: "series", label: "Серии", icon: "series" },
  { page: "character", label: "Персонаж", icon: "character" },
  { page: "voices", label: "Голоса", icon: "voice" },
  { page: "myvoice", label: "Мой голос", icon: "myvoice" },
  "sep",
  { page: "skills", label: "Скилы", icon: "skills" },
  { page: "templates", label: "Шаблоны", icon: "templates" },
  { page: "brand", label: "Бренд", icon: "brand" },
  { page: "settings", label: "Настройки", icon: "settings" },
];

function initialRoute(): Route {
  const h = window.location.hash.replace(/^#\/?/, "");
  if (h.startsWith("editor/")) return { page: "editor", id: h.slice(7) };
  if (h.startsWith("script/")) return { page: "script", id: h.slice(7) };
  if (
    [
      "templates",
      "skills",
      "voices",
      "brand",
      "settings",
      "character",
      "myvoice",
    ].includes(h)
  )
    return { page: h as Route["page"] } as Route;
  return { page: "series" };
}

export default function App() {
  const [route, setRoute] = useState<Route>(initialRoute);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [coreError, setCoreError] = useState<string | null>(null);
  const [setup, setSetup] = useState<"unknown" | "show" | "hidden">("unknown");
  // веб-версия: вход в аккаунт; null — ещё спрашиваем ядро
  const [auth, setAuth] = useState<AuthMe | null>(null);

  useEffect(() => {
    api
      .authMe()
      .then(setAuth)
      .catch(() => setAuth({ enabled: false, user: null, signup: false })); // ядро не отвечает — покажет баннер
  }, []);

  const go = useCallback((r: Route) => {
    setRoute(r);
    window.location.hash =
      r.page === "editor" || r.page === "script" ? `${r.page}/${r.id}` : r.page;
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

  // мастер первого запуска: спрашиваем ядро один раз, когда оно ответило
  useEffect(() => {
    if (!settings || setup !== "unknown") return;
    api
      .setupStatus(false)
      .then((st) => setSetup(st.done ? "hidden" : "show"))
      .catch(() => setSetup("hidden"));
  }, [settings, setup]);

  if (!auth) return null;
  if (auth.enabled && !auth.user) {
    return (
      <LoginPage
        signup={auth.signup}
        onDone={(user) => {
          setAuth({ ...auth, user });
          reloadSettings();
        }}
      />
    );
  }

  const firstRun =
    setup === "show" ? (
      <FirstRun
        onClose={() => setSetup("hidden")}
        onSettings={() => {
          setSetup("hidden");
          go({ page: "settings" });
        }}
        onCreated={() => {
          setSetup("hidden");
          go({ page: "series" });
        }}
      />
    ) : null;

  const active =
    route.page === "editor" || route.page === "script" ? "series" : route.page;

  if (route.page === "editor") {
    // монтаж (E2) — на весь экран, как в макете
    return (
      <StudioPage
        id={route.id}
        settings={settings}
        coreError={coreError}
        onBack={() => go({ page: "series" })}
        onScript={() => go({ page: "script", id: route.id })}
        onCharacter={() => go({ page: "character" })}
      />
    );
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="logo">
          <span className="logo-mark">
            <Icon name="play" size={12} />
          </span>
          <span>Clip Factory</span>
        </div>
        <nav>
          {NAV.map((n, i) =>
            n === "sep" ? (
              <div key={i} className="nav-sep" />
            ) : (
              <button
                key={n.page}
                title={n.label}
                className={"nav-item" + (active === n.page ? " active" : "")}
                onClick={() => go({ page: n.page } as Route)}
              >
                <Icon name={n.icon} />
                <span className="nav-label">{n.label}</span>
              </button>
            ),
          )}
        </nav>
        <div
          className="sidebar-foot"
          title={coreError ? "Ядро не отвечает" : "Ядро работает локально"}
        >
          <span className={"status-dot" + (coreError ? " off" : "")} />
          <span>
            {coreError
              ? "Ядро не отвечает"
              : auth.user
                ? auth.user.email
                : "Локально · бесплатно"}
          </span>
          {auth.user && (
            <button
              className="btn ghost small"
              onClick={() =>
                void api
                  .logout()
                  .catch(() => undefined)
                  .then(() => setAuth({ ...auth, user: null }))
              }
            >
              Выйти
            </button>
          )}
        </div>
      </aside>
      <main className="main">
        {coreError && <div className="banner error">{coreError}</div>}
        {route.page === "series" && (
          <SeriesPage
            settings={settings}
            onOpen={(id) => go({ page: "editor", id })}
          />
        )}
        {route.page === "script" && (
          <EditorPage
            id={route.id}
            settings={settings}
            onBack={() => go({ page: "series" })}
            onSettings={setSettings}
            onMontage={() => go({ page: "editor", id: route.id })}
          />
        )}
        {route.page === "settings" && (
          <SettingsPage settings={settings} onSaved={setSettings} />
        )}
        {route.page === "templates" && (
          <TemplatesPage onCreated={() => go({ page: "series" })} />
        )}
        {route.page === "skills" && (
          <SkillsPage onOpen={(id) => go({ page: "editor", id })} />
        )}
        {route.page === "voices" && (
          <VoicesPage settings={settings} onSaved={setSettings} />
        )}
        {route.page === "myvoice" && <MyVoicePage />}
        {route.page === "brand" && (
          <BrandPage settings={settings} onSaved={setSettings} />
        )}
        {route.page === "character" && <CharacterPage />}
      </main>
      {firstRun}
    </div>
  );
}

// Вынесено в lib/modelLabel.ts: страницы импортировали эти функции из App,
// а App импортирует страницы — получался цикл (App → pages → App). Реэкспорт
// сохраняет старый путь импорта для прочего кода.
export { modelBadge, modelName } from "./lib/modelLabel";
