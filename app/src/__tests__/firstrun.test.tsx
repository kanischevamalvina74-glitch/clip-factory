import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { SetupStatus } from "../types";

const api = vi.hoisted(() => ({
  setupStatus: vi.fn(),
  setupDone: vi.fn(async () => ({ ok: true })),
  ollamaPull: vi.fn(),
  ollamaPullState: vi.fn(),
  downloadVoice: vi.fn(async () => ({ status: "downloading", progress: 0 })),
  saveSettings: vi.fn(async () => ({})),
  createSeries: vi.fn(async () => ({ id: "s1" })),
}));
vi.mock("../api", () => ({ api }));

import FirstRun from "../pages/FirstRun";

const rec = (over: Partial<NonNullable<SetupStatus["voice"]["recommended"]>> = {}) => ({
  id: "ru_RU-denis-medium",
  name: "Денис",
  size_bytes: 63_000_000,
  installed: false,
  download: { status: "idle" as const, progress: 0 },
  ...over,
});

function status(over: Partial<SetupStatus> = {}): SetupStatus {
  return {
    done: false,
    llm: { provider: "ollama", model: "qwen2.5:7b", ok: true, message: "Ollama работает, модель qwen2.5:7b найдена" },
    voice: { default_voice: "", installed: [], recommended: rec() },
    ffmpeg: true,
    ...over,
  };
}

const props = () => ({ onClose: vi.fn(), onSettings: vi.fn(), onCreated: vi.fn() });

beforeEach(() => Object.values(api).forEach((f) => f.mockClear()));
afterEach(cleanup);

describe("Мастер первого запуска", () => {
  it("Ollama не запущена: ссылка на установку и проверка снова", async () => {
    api.setupStatus.mockResolvedValue(
      status({ llm: { provider: "ollama", model: "qwen2.5:7b", ok: false, message: "Ollama недоступна" } }),
    );
    const p = props();
    render(<FirstRun {...p} />);
    await screen.findByText(/Ollama не запущена/);
    expect(screen.getByText("ollama.com").getAttribute("href")).toBe("https://ollama.com/download");
    expect(screen.getByText("Создать тестовый ролик").hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByText("Проверить снова"));
    await waitFor(() => expect(api.setupStatus).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByText("Облачная модель"));
    expect(p.onSettings).toHaveBeenCalled();
  });

  it("Ollama есть, модели нет: скачивает модель с прогрессом", async () => {
    api.setupStatus.mockResolvedValue(
      status({ llm: { provider: "ollama", model: "qwen2.5:7b", ok: false, models: ["llama3:8b"], message: "" } }),
    );
    api.ollamaPull.mockResolvedValue({ status: "downloading", model: "qwen2.5:7b", progress: 0.4, message: "pulling", error: null });
    render(<FirstRun {...props()} />);
    fireEvent.click(await screen.findByText("Скачать модель"));
    await screen.findByText(/pulling 40%/);
    expect(api.ollamaPull).toHaveBeenCalled();
  });

  it("скачанный голос становится голосом по умолчанию", async () => {
    api.setupStatus.mockResolvedValue(
      status({ voice: { default_voice: "", installed: ["ru_RU-denis-medium"], recommended: rec({ installed: true }) } }),
    );
    render(<FirstRun {...props()} />);
    await screen.findByText("Голос скачан, можно озвучивать.");
    await waitFor(() =>
      expect(api.saveSettings).toHaveBeenCalledWith({ tts: { engine: "piper", default_voice: "ru_RU-denis-medium" } }),
    );
  });

  it("кнопка «Скачать голос» запускает загрузку", async () => {
    api.setupStatus.mockResolvedValue(status());
    render(<FirstRun {...props()} />);
    fireEvent.click(await screen.findByText("Скачать голос"));
    await waitFor(() => expect(api.downloadVoice).toHaveBeenCalledWith("ru_RU-denis-medium"));
  });

  it("тестовый ролик: серия из одного ролика и отметка «пройден»", async () => {
    api.setupStatus.mockResolvedValue(
      status({ voice: { default_voice: "ru_RU-denis-medium", installed: ["ru_RU-denis-medium"], recommended: rec({ installed: true }) } }),
    );
    const p = props();
    render(<FirstRun {...p} />);
    fireEvent.click(await screen.findByText("Создать тестовый ролик"));
    await waitFor(() => expect(p.onCreated).toHaveBeenCalled());
    expect(api.createSeries).toHaveBeenCalledWith(
      expect.objectContaining({ count: 1, length_s: 20, voice: "ru_RU-denis-medium" }),
    );
    expect(api.setupDone).toHaveBeenCalled();
  });

  it("«Пропустить» отмечает мастер пройденным", async () => {
    api.setupStatus.mockResolvedValue(
      status({ llm: { provider: "groq", model: null, ok: false, message: "Groq: введите ключ" } }),
    );
    const p = props();
    render(<FirstRun {...p} />);
    await screen.findByText("Groq: введите ключ");
    fireEvent.click(screen.getByText("Пропустить"));
    await waitFor(() => expect(p.onClose).toHaveBeenCalled());
    expect(api.setupDone).toHaveBeenCalled();
  });
});
