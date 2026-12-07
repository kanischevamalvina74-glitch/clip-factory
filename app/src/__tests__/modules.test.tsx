import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ModulesSection } from "../pages/Modules";

vi.mock("../live", () => ({ LiveModulesSection: () => null }));

const torch = (auto: boolean) => ({
  id: "torch",
  name: "PyTorch (CPU)",
  purpose: "Голоса Silero",
  installed: false,
  missing: ["torch"],
  size_hint: "≈1 ГБ",
  used_by: [],
  docs_url: "",
  install: {
    command: "py -3.12 -m pip install torch",
    commands: ["py -3.12 -m pip install torch"],
    steps: ["Установите Python 3.12"],
    target_dir: "D:\\data\\modules\\python",
    python_version: "3.12",
    auto_install: auto,
  },
});

const idle = { status: "idle", module: null, step: 0, steps: 0, message: "", error: null, needs_restart: false, log: [] };

function mockFetch(routes: Record<string, unknown | (() => unknown)>) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    const key = `${init?.method ?? "GET"} ${path}`;
    const r = routes[key];
    if (r === undefined) return new Response(JSON.stringify({ detail: `нет ${key}` }), { status: 404 });
    const body = typeof r === "function" ? (r as () => unknown)() : r;
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => vi.useRealTimers());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Модули: установка из приложения", () => {
  it("без подходящего Python показывает команду, без кнопки", async () => {
    mockFetch({ "GET /api/modules": { modules_dir: "", frozen: true, python_version: "3.12", modules: [torch(false)], missing: ["torch"], install: idle } });
    render(<ModulesSection />);
    await screen.findByText("py -3.12 -m pip install torch");
    expect(screen.queryByText(/^Установить/)).toBeNull();
  });

  it("кнопка «Установить» запускает установку и показывает ход", async () => {
    let state = { ...idle, status: "running", module: "torch", steps: 1, step: 1, message: "Скачиваю: torch", log: ["Collecting torch"] };
    const f = mockFetch({
      "GET /api/modules": () => ({ modules_dir: "", frozen: true, python_version: "3.12", modules: [torch(true)], missing: ["torch"], install: idle }),
      "POST /api/modules/torch/install": () => state,
      "GET /api/modules/install": () => state,
    });
    render(<ModulesSection />);
    fireEvent.click(await screen.findByText("Установить (≈1 ГБ)"));
    await screen.findByText(/Скачиваю: torch/);
    expect(screen.getByText("Отменить")).toBeTruthy();
    expect(f).toHaveBeenCalledWith(expect.stringContaining("/api/modules/torch/install"), { method: "POST" });
    state = { ...state, status: "done", message: "Модуль установлен", needs_restart: true };
    await screen.findByText(/Перезапустите ядро/, undefined, { timeout: 3000 });
  });

  it("ошибка запуска (409) видна пользователю", async () => {
    mockFetch({
      "GET /api/modules": { modules_dir: "", frozen: true, python_version: "3.12", modules: [torch(true)], missing: ["torch"], install: idle },
    });
    render(<ModulesSection />);
    fireEvent.click(await screen.findByText("Установить (≈1 ГБ)"));
    await waitFor(() => expect(screen.getByText(/нет POST \/api\/modules\/torch\/install/)).toBeTruthy());
  });
});
