import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { HookPanel } from "../pages/studio/HookPanel";

const weak = {
  score: 30,
  verdict: "слабый",
  speech_s: 4.2,
  phrase: "Привет",
  tips: ["Начало «Привет…» не цепляет"],
  good: [],
};
const variant = {
  score: 90,
  verdict: "сильный",
  speech_s: 2.9,
  phrase: "Почему ты не высыпаешься?",
  tips: [],
  good: ["Есть: вопрос."],
  kind: "question",
  kind_label: "Вопрос, на который хочется узнать ответ",
  text: "Почему ты не высыпаешься?",
  voiceover: "Почему ты спишь 8 часов и не высыпаешься?",
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stub() {
  const fn = vi.fn(async (url: string) => {
    const body = url.endsWith("/api/hook/check") ? weak : { hooks: [variant] };
    return new Response(JSON.stringify(body), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("Хук первых 3 секунд", () => {
  it("показывает оценку и советы, варианты берутся в первую сцену", async () => {
    const f = stub();
    const onApply = vi.fn();
    const before = vi.fn(async () => undefined);
    render(
      <HookPanel
        id="p1"
        text="Сон"
        voiceover="Привет, сегодня про сон"
        punch={false}
        onPunch={() => undefined}
        beforeSuggest={before}
        onApply={onApply}
      />,
    );
    await screen.findByText("30/100 · слабый", undefined, { timeout: 2000 });
    expect(screen.getByText(/не цепляет/)).toBeTruthy();
    fireEvent.click(screen.getByText("Варианты хука от ИИ"));
    await screen.findByText("Почему ты не высыпаешься?");
    expect(before).toHaveBeenCalled();
    expect(f).toHaveBeenCalledWith(
      expect.stringContaining("/api/projects/p1/hook/suggest"),
      expect.anything(),
    );
    fireEvent.click(screen.getByText("Взять"));
    expect(onApply).toHaveBeenCalledWith(variant.text, variant.voiceover);
  });

  it("ошибка модели видна", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.endsWith("/suggest")
          ? new Response(
              JSON.stringify({ detail: "Модель не прислала варианты хука" }),
              { status: 502 },
            )
          : new Response(JSON.stringify(weak), { status: 200 }),
      ),
    );
    render(
      <HookPanel
        id="p1"
        text="Сон"
        voiceover=""
        punch
        onPunch={() => undefined}
        beforeSuggest={async () => undefined}
        onApply={() => undefined}
      />,
    );
    fireEvent.click(screen.getByText("Варианты хука от ИИ"));
    await waitFor(() =>
      expect(screen.getByText(/не прислала варианты/)).toBeTruthy(),
    );
  });
  it("проверяет хук по правилам языка ролика", async () => {
    const f = stub();
    render(
      <HookPanel
        id="p1"
        text="Sleep"
        voiceover="Hi everyone, today we talk about sleep"
        lang="en"
        punch={false}
        onPunch={() => undefined}
        beforeSuggest={async () => undefined}
        onApply={() => undefined}
      />,
    );
    await waitFor(() => expect(f).toHaveBeenCalled());
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toMatch(/\/api\/hook\/check$/);
    expect(JSON.parse(String(init.body))).toMatchObject({
      lang: "en",
      text: "Sleep",
    });
  });
});
