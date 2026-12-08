import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MotionSection } from "../motion";
import { MotionPanel } from "../pages/studio/MotionPanel";
import { DEFAULT_MOTION, type ProjectMotion } from "../editorApi";

const idle = { status: "idle", module: null, step: 0, steps: 0, message: "", error: null, needs_restart: false, log: [] };

const engine = (id: "hyperframes" | "remotion", ready: boolean, reason: string | null = null) => ({
  id,
  package: ready,
  browser: ready,
  browser_path: null,
  node: ready ? "22.20.0" : null,
  node_required: "22.19.0",
  ready,
  reason,
  version: "0.10.22",
  license: "",
});

const status = (eng: "hyperframes" | "remotion" | "off", ready: boolean, reason: string | null = null) => ({
  engine: eng,
  engines: [engine("hyperframes", ready, reason), engine("remotion", false, "нет")],
  ready,
  reason,
  node: ready ? "22.20.0" : null,
  licenses: {
    hyperframes: { name: "HyperFrames", license: "Apache-2.0", url: "", note: "HyperFrames — Apache-2.0" },
    remotion: { name: "Remotion", license: "Remotion License", url: "", note: "" },
  },
  templates: [],
  test: { status: "idle", progress: 0, error: null, engine: null, seconds: null },
});

const module = (auto: boolean, blocked: string | null) => ({
  id: "motion-hyperframes",
  name: "Моушн: HyperFrames",
  purpose: "Анимированные титры",
  installed: false,
  missing: [],
  size_hint: "≈ 250 МБ с браузером",
  used_by: ["Моушн"],
  docs_url: "https://github.com/heygen-com/hyperframes",
  install: { command: "npm install", commands: ["npm install"], steps: [], target_dir: "", python_version: "3.12", auto_install: auto, blocked },
});

function mockFetch(routes: Record<string, unknown | ((init?: RequestInit) => unknown)>) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    const key = `${init?.method ?? "GET"} ${path}`;
    const r = routes[key];
    if (r === undefined) return new Response(JSON.stringify({ detail: `нет ${key}` }), { status: 404 });
    const body = typeof r === "function" ? (r as (i?: RequestInit) => unknown)(init) : r;
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

const settings = (engine: string) => ({ llm: {}, brand: {}, tts: {}, motion: { engine, browser_path: "", quality: "standard" } });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Моушн: настройки", () => {
  it("без Node.js объясняет причину и не даёт кнопку установки", async () => {
    mockFetch({
      "GET /api/motion": status("hyperframes", false, "Нужен Node.js 22.19"),
      "GET /api/settings": settings("hyperframes"),
      "GET /api/modules/motion-hyperframes": module(false, "Нужен Node.js 22.19 или новее"),
      "GET /api/motion/presets": { notice: "", items: [] },
    });
    render(<MotionSection />);
    await screen.findByText("Нужен Node.js 22.19 или новее");
    expect(screen.queryByText(/^Установить/)).toBeNull();
    expect(screen.getByText(/Проверить на примере/).closest("button")!.disabled).toBe(true);
  });

  it("кнопка «Установить» запускает установку модуля движка", async () => {
    const running = { ...idle, status: "running", module: "motion-hyperframes", steps: 2, step: 1, message: "Запускаю npm…" };
    const f = mockFetch({
      "GET /api/motion": status("hyperframes", false, "Модуль не установлен"),
      "GET /api/settings": settings("hyperframes"),
      "GET /api/modules/motion-hyperframes": module(true, null),
      "POST /api/modules/motion-hyperframes/install": running,
      "GET /api/modules/install": running,
      "GET /api/motion/presets": { notice: "", items: [] },
    });
    render(<MotionSection />);
    fireEvent.click(await screen.findByText(/^Установить/));
    await screen.findByText(/Шаг 1 из 2/);
    expect(f.mock.calls.some(([u, i]) => String(u).endsWith("/api/modules/motion-hyperframes/install") && i?.method === "POST")).toBe(true);
  });

  it("выбор Remotion показывает условия лицензии и сохраняется", async () => {
    let saved: unknown = null;
    mockFetch({
      "GET /api/motion": status("hyperframes", true),
      "GET /api/settings": settings("hyperframes"),
      "PUT /api/settings": (init?: RequestInit) => {
        saved = JSON.parse(String(init?.body));
        return settings("remotion");
      },
      "GET /api/modules/motion-hyperframes": { ...module(true, null), installed: true },
      "GET /api/modules/motion-remotion": { ...module(true, null), id: "motion-remotion", installed: true },
      "GET /api/motion/presets": { notice: "", items: [] },
    });
    render(<MotionSection />);
    const sel = await screen.findByDisplayValue("HyperFrames (Apache-2.0, основной)");
    fireEvent.change(sel, { target: { value: "remotion" } });
    await screen.findByText(/компаний до 3 человек/);
    await waitFor(() => expect(saved).toMatchObject({ motion: { engine: "remotion" } }));
  });

  it("пресеты моушна скачиваются только с согласием", async () => {
    mockFetch({
      "GET /api/motion": status("off", false, "выключен"),
      "GET /api/settings": settings("off"),
      "GET /api/motion/presets": {
        notice: "У этого пресета нет лицензии",
        items: [{ id: "remotion-dev", name: "Пресеты Remotion", repo: "https://x", license: null, notice: "", downloaded: false, fetched_at: null, path: null }],
      },
      "POST /api/motion/presets/remotion-dev": { id: "remotion-dev", name: "Пресеты Remotion", repo: "https://x", license: null, notice: "", downloaded: true, fetched_at: 1, path: "/d" },
    });
    render(<MotionSection />);
    await screen.findByText("Пресеты моушна");
    const btn = screen.getByText("Скачать").closest("button")!;
    expect(btn.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/только для личного использования/));
    fireEvent.click(btn);
    await screen.findByText(/скачан/);
  });
});

describe("Моушн: панель студии", () => {
  it("включает моушн и меняет дисклеймер", async () => {
    mockFetch({ "GET /api/motion": status("hyperframes", true) });
    const onChange = vi.fn();
    render(<MotionPanel value={undefined} firstText="Хук" lastText="Подпишись" onChange={onChange} />);
    await screen.findByText(/движок: HyperFrames/);
    fireEvent.click(screen.getByRole("switch", { name: "Моушн" }));
    expect(onChange).toHaveBeenLastCalledWith({ ...DEFAULT_MOTION, enabled: true });
    const disc = screen.getByDisplayValue("Ася — цифровой персонаж");
    fireEvent.change(disc, { target: { value: "Персонаж нарисован" } });
    expect((onChange.mock.calls[onChange.mock.calls.length - 1][0] as ProjectMotion).disclaimer).toBe("Персонаж нарисован");
    fireEvent.click(screen.getByText("Вспышка"));
    expect((onChange.mock.calls[onChange.mock.calls.length - 1][0] as ProjectMotion).transitions).toBe("flash");
  });

  it("без готового движка показывает установку прямо в панели", async () => {
    mockFetch({
      "GET /api/motion": status("hyperframes", false, "Модуль не установлен"),
      "GET /api/modules/motion-hyperframes": module(true, null),
    });
    render(<MotionPanel value={{ ...DEFAULT_MOTION, enabled: true }} firstText="" lastText="" onChange={() => undefined} />);
    await screen.findByTestId("motion-install");
    expect(screen.getByText(/^Установить/)).toBeTruthy();
  });
});
