/**
 * «Голоса» и «Мой голос»: установка недостающего модуля (PyTorch CPU) кнопкой прямо на экране,
 * на записанных ответах ядра (fixtures/core.json).
 */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import VoicesPage from "../pages/Voices";
import MyVoicePage from "../myvoice";
import type { ModuleInfo, ModuleInstallState, ModulesStatus } from "../desktop";
import type { Settings, VoicesInfo } from "../types";
import { FakeCore, fix } from "./fakeCore";

const BUTTON = "Установить PyTorch (CPU) (≈1 ГБ)";
const RESTART_MSG =
  "Модуль скачан. Перезапустите Clip Factory, чтобы закончить установку.";

let core: FakeCore;

const idle: ModuleInstallState = {
  status: "idle",
  module: null,
  step: 0,
  steps: 0,
  message: "",
  error: null,
  needs_restart: false,
  log: [],
};

function modules(
  patch: Partial<ModuleInfo> = {},
  install: ModuleInstallState = idle,
): ModulesStatus {
  const st = fix<ModulesStatus>("GET /api/modules");
  st.modules = st.modules.map((m) =>
    m.id === "torch" ? { ...m, ...patch } : m,
  );
  st.install = install;
  return st;
}

/** Ответ /api/voices: с torch или без. */
function voices(torch: boolean, stress = torch): VoicesInfo {
  const v = fix<VoicesInfo>("GET /api/voices");
  v.engines = v.engines.map((e) =>
    e.id === "silero"
      ? {
          ...e,
          available: torch,
          torch,
          stress,
          hint:
            torch && stress
              ? null
              : torch
                ? "нужно установить: pip install silero-stress"
                : e.hint,
        }
      : e,
  );
  if (torch)
    v.catalog = v.catalog.map((c) => ({
      ...c,
      needs: c.engine === "silero" && !stress ? c.needs : null,
    }));
  return v;
}

function renderVoices() {
  const settings = fix<Settings>("GET /api/settings");
  return render(<VoicesPage settings={settings} onSaved={() => undefined} />);
}

beforeEach(() => {
  core = new FakeCore().install();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete (window as unknown as { __TAURI__?: unknown }).__TAURI__;
});

describe("Голоса: недостающий модуль", () => {
  it("кнопка ставит PyTorch, показывает ход, а после установки список голосов обновляется сам", async () => {
    let torch = false;
    let state: ModuleInstallState = {
      ...idle,
      status: "running",
      module: "torch",
      steps: 1,
      step: 1,
      message: "Скачиваю: torch",
      log: ["Collecting torch"],
    };
    core.on("GET /api/voices", () => voices(torch));
    core.on("GET /api/modules", () =>
      modules({
        installed: torch,
        install: torch ? undefined : modules().modules[0].install,
      }),
    );
    core.on("POST /api/modules/torch/install", () => state);
    core.on("GET /api/modules/install", () => state);
    renderVoices();

    // плашка вверху и карточка рядом с голосами Silero
    expect(
      await screen.findByText(
        "Для голосов Silero и «Мой голос» нужен модуль «PyTorch (CPU)».",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Голоса Silero")).toBeTruthy();
    expect(screen.queryByText(/pip install torch/)).toBeNull(); // команда руками больше не нужна
    const buttons = screen.getAllByRole("button", { name: BUTTON });
    expect(buttons).toHaveLength(2);

    fireEvent.click(buttons[1]);
    await waitFor(() =>
      expect(core.sent("POST /api/modules/torch/install")).toHaveLength(1),
    );
    expect(
      (await screen.findAllByText(/Скачиваю: torch/)).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByRole("button", { name: "Отменить" }).length,
    ).toBeGreaterThan(0);
    for (const b of screen.getAllByRole("button", { name: BUTTON }))
      expect((b as HTMLButtonElement).disabled).toBe(true);

    const voicesBefore = core.sent("GET /api/voices").length;
    torch = true;
    state = {
      ...state,
      status: "done",
      message: "Модуль установлен",
      needs_restart: false,
    };
    await waitFor(
      () =>
        expect(core.sent("GET /api/voices").length).toBeGreaterThan(
          voicesBefore,
        ),
      { timeout: 3000 },
    );
    // голоса Silero больше не просят модуль: карточки и плашка ушли
    await waitFor(() => expect(screen.queryByText("Голоса Silero")).toBeNull());
    expect(screen.queryByText(/нужен модуль/)).toBeNull();
    expect(screen.queryAllByRole("button", { name: BUTTON })).toHaveLength(0);
  });

  it("отмена отправляет запрос в ядро", async () => {
    let state: ModuleInstallState = {
      ...idle,
      status: "running",
      module: "torch",
      steps: 1,
      step: 1,
      message: "Скачиваю: torch",
    };
    core.on("POST /api/modules/torch/install", () => state);
    core.on("GET /api/modules/install", () => state);
    core.on("POST /api/modules/install/cancel", () => {
      state = { ...state, status: "cancelled", message: "Отменено" };
      return state;
    });
    renderVoices();
    fireEvent.click(
      (await screen.findAllByRole("button", { name: BUTTON }))[0],
    );
    fireEvent.click(
      (await screen.findAllByRole("button", { name: "Отменить" }))[0],
    );
    await waitFor(() =>
      expect(core.sent("POST /api/modules/install/cancel")).toHaveLength(1),
    );
    expect(
      (await screen.findAllByText("Установка отменена.")).length,
    ).toBeGreaterThan(0);
  });

  it("файлы заняты: «Нужен перезапуск» и «Перезапустить» перезапускает ядро и обновляет голоса", async () => {
    const invoke = vi.fn(async () => ({}));
    (window as unknown as { __TAURI__: unknown }).__TAURI__ = {
      core: { invoke },
    };
    let pending = false;
    let state: ModuleInstallState = {
      ...idle,
      status: "running",
      module: "torch",
      steps: 1,
      step: 1,
      message: "Скачиваю: torch",
    };
    core.on("GET /api/modules", () => modules({ pending_restart: pending }));
    core.on("POST /api/modules/torch/install", () => state);
    core.on("GET /api/modules/install", () => state);
    renderVoices();
    fireEvent.click(
      (await screen.findAllByRole("button", { name: BUTTON }))[0],
    );
    await screen.findAllByText(/Скачиваю: torch/);
    state = {
      ...state,
      status: "restart",
      message: RESTART_MSG,
      needs_restart: true,
      staged: true,
    };
    pending = true;
    expect(
      (await screen.findAllByText(RESTART_MSG, undefined, { timeout: 3000 }))
        .length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("Нужен перезапуск").length).toBeGreaterThan(0);
    await waitFor(() =>
      expect(screen.queryAllByRole("button", { name: BUTTON })).toHaveLength(0),
    );

    const voicesBefore = core.sent("GET /api/voices").length;
    fireEvent.click(
      screen.getAllByRole("button", { name: "Перезапустить" })[0],
    );
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("restart_core", undefined),
    );
    await waitFor(() =>
      expect(core.sent("GET /api/voices").length).toBeGreaterThan(voicesBefore),
    );
  });

  it("модуль ждёт перезапуска с прошлого раза: в браузере без кнопки перезапуска", async () => {
    core.on("GET /api/modules", () => modules({ pending_restart: true }));
    renderVoices();
    expect((await screen.findAllByText(RESTART_MSG)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Перезапустить" })).toBeNull();
    expect(screen.queryAllByRole("button", { name: BUTTON })).toHaveLength(0);
  });

  it("Python не найден: команда для ручной установки и кнопка копирования", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const manual = modules().modules[0].install!;
    core.on("GET /api/modules", () =>
      modules({ install: { ...manual, auto_install: false } }),
    );
    renderVoices();
    const cmd =
      'python -m pip install "torch==2.6.0" --index-url https://download.pytorch.org/whl/cpu';
    expect((await screen.findAllByText(cmd)).length).toBe(2);
    expect(screen.queryAllByRole("button", { name: BUTTON })).toHaveLength(0);
    fireEvent.click(
      screen.getAllByRole("button", { name: "Скопировать команду" })[0],
    );
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(cmd));
    expect(await screen.findByText("Скопировано")).toBeTruthy();
  });

  it("Python пропал при запуске установки: ошибка по-русски, команда появляется", async () => {
    const manual = modules().modules[0].install!;
    let auto = true;
    core.on("GET /api/modules", () =>
      modules({ install: { ...manual, auto_install: auto } }),
    );
    core.on("POST /api/modules/torch/install", () => {
      auto = false;
      return new Response(
        JSON.stringify({
          detail: "Не найден Python 3.12 с pip: установите его с python.org",
        }),
        {
          status: 409,
        },
      );
    });
    renderVoices();
    fireEvent.click(
      (await screen.findAllByRole("button", { name: BUTTON }))[0],
    );
    expect(
      (await screen.findAllByText(/Не найден Python 3\.12/)).length,
    ).toBeGreaterThan(0);
    expect(
      (await screen.findAllByRole("button", { name: "Скопировать команду" }))
        .length,
    ).toBeGreaterThan(0);
  });

  it("torch есть, но нет silero-stress: подсказка остаётся текстом, кнопок нет", async () => {
    core.on("GET /api/voices", () => voices(true, false));
    core.on("GET /api/modules", () =>
      modules({ installed: true, install: undefined }),
    );
    renderVoices();
    expect(
      await screen.findByText(
        "Голоса Silero: нужно установить: pip install silero-stress",
      ),
    ).toBeTruthy();
    expect(screen.queryAllByRole("button", { name: BUTTON })).toHaveLength(0);
    expect(screen.queryByText(/нужен модуль/)).toBeNull();
  });
});

describe("Мой голос: недостающий модуль", () => {
  it("вместо команды — карточка с кнопкой; после установки статус обновляется", async () => {
    let torch = false;
    let state: ModuleInstallState = {
      ...idle,
      status: "running",
      module: "torch",
      steps: 1,
      step: 1,
      message: "Скачиваю: torch",
    };
    const mv = fix<Record<string, unknown>>("GET /api/myvoice");
    core.on("GET /api/myvoice", () =>
      torch ? { ...mv, torch: true, needs: null } : mv,
    );
    core.on("GET /api/modules", () =>
      modules({
        installed: torch,
        install: torch ? undefined : modules().modules[0].install,
      }),
    );
    core.on("POST /api/modules/torch/install", () => state);
    core.on("GET /api/modules/install", () => state);
    render(<MyVoicePage />);
    expect(await screen.findByText("Перенос тембра")).toBeTruthy();
    expect(screen.queryByText(/pip install torch/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: BUTTON }));
    await screen.findByText(/Скачиваю: torch/);
    const before = core.sent("GET /api/myvoice").length;
    torch = true;
    state = {
      ...state,
      status: "done",
      message: "Модуль установлен",
      needs_restart: true,
    };
    await waitFor(
      () =>
        expect(core.sent("GET /api/myvoice").length).toBeGreaterThan(before),
      { timeout: 3000 },
    );
    expect(await screen.findByText(/Перезапустите ядро/)).toBeTruthy();
  });
});
