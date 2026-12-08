import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AsrSection, ModulesSection } from "../pages/Modules";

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

describe("Модули: занятые файлы и перезапуск", () => {
  const restartMsg = "Модуль скачан. Перезапустите Clip Factory, чтобы закончить установку.";

  afterEach(() => {
    delete (window as unknown as { __TAURI__?: unknown }).__TAURI__;
  });

  it("состояние «нужен перезапуск» с кнопкой «Перезапустить» в приложении", async () => {
    const invoke = vi.fn(async () => ({}));
    (window as unknown as { __TAURI__: unknown }).__TAURI__ = { core: { invoke } };
    let pending = false;
    let state = { ...idle, status: "running", module: "torch", steps: 1, step: 1, message: "Скачиваю: torch", log: [] as string[] };
    mockFetch({
      "GET /api/modules": () => ({
        modules_dir: "",
        frozen: true,
        python_version: "3.12",
        modules: [{ ...torch(true), pending_restart: pending }],
        missing: ["torch"],
        install: idle,
        pending_restart: pending ? ["torch"] : [],
      }),
      "POST /api/modules/torch/install": () => state,
      "GET /api/modules/install": () => state,
    });
    render(<ModulesSection />);
    fireEvent.click(await screen.findByText("Установить (≈1 ГБ)"));
    await screen.findByText(/Скачиваю: torch/);
    state = { ...state, status: "restart", message: restartMsg, needs_restart: true };
    pending = true;
    await screen.findByText(restartMsg, undefined, { timeout: 3000 });
    expect(screen.getByText("Нужен перезапуск")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Установить (≈1 ГБ)")).toBeNull());
    fireEvent.click(screen.getByText("Перезапустить"));
    await waitFor(() => expect(invoke).toHaveBeenCalledWith("restart_core", undefined));
  });

  it("модуль, ждущий перезапуска, виден после открытия экрана; в браузере — без кнопки", async () => {
    mockFetch({
      "GET /api/modules": {
        modules_dir: "",
        frozen: true,
        python_version: "3.12",
        modules: [{ ...torch(true), pending_restart: true }],
        missing: ["torch"],
        install: idle,
        pending_restart: ["torch"],
      },
    });
    render(<ModulesSection />);
    await screen.findByText(restartMsg);
    expect(screen.getByText("Нужен перезапуск")).toBeTruthy();
    expect(screen.queryByText("Перезапустить")).toBeNull();
    expect(screen.queryByText(/^Установить/)).toBeNull();
  });
});

describe("Субтитры по словам", () => {
  const asr = (local: boolean, installed = true) => ({
    installed,
    local,
    model: "small",
    models: [
      { id: "base", size: "≈145 МБ", downloaded: false },
      { id: "small", size: "≈465 МБ", downloaded: true },
    ],
  });

  it("без модуля галочка недоступна и есть подсказка", async () => {
    mockFetch({ "GET /api/asr": asr(false, false) });
    render(<AsrSection />);
    const box = (await screen.findByLabelText(/Распознавать речь/)) as HTMLInputElement;
    expect(box.disabled).toBe(true);
    expect(screen.getByText(/Сначала установите модуль/)).toBeTruthy();
  });

  it("включение сохраняет настройку asr", async () => {
    let cur = asr(false);
    const f = mockFetch({
      "GET /api/asr": () => cur,
      "PUT /api/settings": () => {
        cur = asr(true);
        return {};
      },
    });
    render(<AsrSection />);
    fireEvent.click(await screen.findByLabelText(/Распознавать речь/));
    await waitFor(() => expect((screen.getByLabelText(/Распознавать речь/) as HTMLInputElement).checked).toBe(true));
    const put = f.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(JSON.parse(String(put![1]!.body))).toEqual({ asr: { local: true, model: "small" } });
    expect(screen.getByText(/small · ≈465 МБ · скачана/)).toBeTruthy();
  });
});
