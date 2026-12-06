import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UpdatesSection } from "../pages/Modules";

type W = { __TAURI__?: unknown };

function mockTauri(handlers: Record<string, (args?: unknown) => unknown>) {
  const invoke = vi.fn(async (cmd: string, args?: unknown) => {
    const h = handlers[cmd];
    if (!h) throw new Error(`нет обработчика ${cmd}`);
    return h(args);
  });
  (window as unknown as W).__TAURI__ = { core: { invoke } };
  return invoke;
}

const info = (configured: boolean) => ({
  version: "0.1.0",
  data_dir: "D:\\cf",
  default_data_dir: "D:\\cf",
  custom_data_dir: false,
  logs_dir: "",
  core_log: "",
  port: 8790,
  updates_configured: configured,
});

afterEach(() => {
  cleanup();
  delete (window as unknown as W).__TAURI__;
});

describe("Обновления", () => {
  it("в браузере раздела нет", () => {
    const { container } = render(<UpdatesSection />);
    expect(container.innerHTML).toBe("");
  });

  it("сборка без ключа: не проверяет и говорит об этом", async () => {
    const invoke = mockTauri({ desktop_info: () => info(false) });
    render(<UpdatesSection />);
    await screen.findByText(/не настроены/);
    expect(invoke).not.toHaveBeenCalledWith("check_update", undefined);
    expect(screen.queryByText("Проверить обновления")).toBeNull();
  });

  it("есть новая версия: показывает её и ставит по кнопке", async () => {
    const invoke = mockTauri({
      desktop_info: () => info(true),
      check_update: () => ({ available: true, current: "0.1.0", version: "0.2.0", notes: "быстрее рендер" }),
      install_update: () => new Promise(() => {}),
    });
    render(<UpdatesSection />);
    await screen.findByText(/Доступна версия 0\.2\.0: быстрее рендер/);
    fireEvent.click(screen.getByText("Обновить и перезапустить"));
    await waitFor(() => expect(invoke).toHaveBeenCalledWith("install_update", undefined));
    expect(screen.getByText("Скачиваю и ставлю…")).toBeTruthy();
  });

  it("новой версии нет; ошибка проверки видна", async () => {
    let fail = false;
    mockTauri({
      desktop_info: () => info(true),
      check_update: () => {
        if (fail) throw "сеть недоступна";
        return { available: false, current: "0.1.0" };
      },
    });
    render(<UpdatesSection />);
    await screen.findByText("Установлена последняя версия.");
    fail = true;
    fireEvent.click(screen.getByText("Проверить обновления"));
    await screen.findByText("сеть недоступна");
  });
});
