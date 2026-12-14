/**
 * Макеты «Карта шагов» и «Сетка карточек» в редакторе сценария: выбор макета в списке, поля шагов и карточек,
 * пределы 3–6 / 2–6, картинка карточки — на ответах настоящего ядра (fixtures/core.json).
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { withTemplate } from "../pages/sceneLayouts";
import { speechOf } from "../pages/studio/shared";
import type { Scene, Script } from "../types";
import { FakeCore, fix } from "./fakeCore";

let core: FakeCore;
let errors: unknown[][];

beforeEach(() => {
  core = new FakeCore().install();
  errors = [];
  vi.spyOn(console, "error").mockImplementation((...a: unknown[]) => void errors.push(a));
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

const base: Scene = { template: "bullets", duration_s: 4, text: "План", items: ["Открой — терминал", "Установи: pip"] };

describe("withTemplate", () => {
  it("заполняет шаги из пунктов и добивает до трёх", () => {
    const s = withTemplate(base, "step_map");
    expect(s.template).toBe("step_map");
    expect(s.steps).toEqual([
      { title: "Открой", subtitle: "терминал" },
      { title: "Установи", subtitle: "pip" },
      { title: "Шаг 3", subtitle: null },
    ]);
  });

  it("заполняет карточки и не трогает уже заданные", () => {
    const s = withTemplate({ ...base, items: ["Одна"] }, "card_grid");
    expect(s.cards?.map((c) => c.title)).toEqual(["Одна", "Карточка 2"]);
    const again = withTemplate({ ...s, template: "title" }, "card_grid");
    expect(again.cards).toBe(s.cards);
    expect(withTemplate(base, "quote")).toEqual({ ...base, template: "quote" });
  });

  it("голос без voiceover читает шаги и карточки, как ядро", () => {
    const s = withTemplate(base, "step_map");
    expect(speechOf(s)).toBe("План Открой Установи Шаг 3");
    expect(speechOf({ ...base, voiceover: "Своё" })).toBe("Своё");
  });
});

function lastScript(): Script {
  const put = core.sent("PUT /api/projects/p1");
  return (put[put.length - 1].body as { script: Script }).script;
}

async function openScenes() {
  const p1 = fix<Record<string, unknown>>("GET /api/projects/p1");
  core.on("PUT /api/projects/p1", (c) => ({ ...p1, ...(c.body as object) }));
  window.location.hash = "script/p1";
  render(<App />);
  await screen.findByDisplayValue("Три факта о сне");
  fireEvent.click(screen.getByRole("button", { name: /Сцены/ }));
  return (await screen.findAllByLabelText("Шаблон")) as HTMLSelectElement[];
}

describe("Редактор: новые макеты", () => {
  it("в списке макетов есть «Карта шагов» и «Сетка карточек» в группе «ИИ выбирает сам»", async () => {
    const [sel] = await openScenes();
    const group = within(sel).getByRole("group", { name: "ИИ выбирает сам" });
    const names = within(group).getAllByRole("option").map((o) => o.textContent);
    expect(names).toContain("Карта шагов");
    expect(names).toContain("Сетка карточек");
    expect(within(sel).getByRole("group", { name: "Из шаблонов роликов" })).toBeTruthy();
    expect(errors).toEqual([]);
  });

  it("«Карта шагов»: шаги правятся, добавляются и не убираются меньше трёх", async () => {
    const [sel] = await openScenes();
    fireEvent.change(sel, { target: { value: "step_map" } });
    await waitFor(() => expect(core.sent("PUT /api/projects/p1").length).toBeGreaterThan(0), { timeout: 2000 });
    expect(lastScript().scenes[0].template).toBe("step_map");
    expect(lastScript().scenes[0].steps?.length).toBeGreaterThanOrEqual(3);

    fireEvent.click(screen.getByRole("button", { name: /Сценарий/ }));
    const group = await screen.findByRole("group", { name: "Шаги" });
    const n = within(group).getAllByLabelText(/: название$/).length;
    expect(n).toBe(3);
    // на минимуме убрать нельзя
    expect((within(group).getByRole("button", { name: "Убрать шаг 1" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(within(group).getByLabelText("Шаг 1: название"), { target: { value: "Выбери тему" } });
    fireEvent.change(within(group).getByLabelText("Шаг 1: подпись"), { target: { value: "Одна мысль" } });
    fireEvent.click(within(group).getByRole("button", { name: /Шаг$/ }));
    expect(within(group).getAllByLabelText(/: название$/)).toHaveLength(4);
    await waitFor(
      () => {
        const st = lastScript().scenes[0].steps ?? [];
        expect(st).toHaveLength(4);
        expect(st[0]).toEqual({ title: "Выбери тему", subtitle: "Одна мысль" });
      },
      { timeout: 2000 },
    );
    expect(errors).toEqual([]);
  });

  it("«Сетка карточек»: эмодзи, текст и картинка вместо эмодзи", async () => {
    core.on("POST /api/projects/p1/card-image", { path: "/data/uploads/cards/p1_abc.png" });
    const [sel] = await openScenes();
    fireEvent.change(sel, { target: { value: "card_grid" } });
    fireEvent.click(screen.getByRole("button", { name: /Сценарий/ }));
    const group = await screen.findByRole("group", { name: "Карточки" });
    expect(within(group).getAllByLabelText(/: заголовок$/).length).toBeGreaterThanOrEqual(2);
    fireEvent.change(within(group).getByLabelText("Карточка 1: эмодзи"), { target: { value: "🚀" } });
    fireEvent.change(within(group).getByLabelText("Карточка 1: текст"), { target: { value: "За минуту" } });
    fireEvent.click(within(group).getAllByRole("button", { name: "Картинка вместо эмодзи" })[1]);
    const file = new File([new Uint8Array([137, 80, 78, 71])], "a.png", { type: "image/png" });
    fireEvent.change(screen.getByTestId("card-image-file"), { target: { files: [file] } });
    expect(await within(group).findByText("Картинка выбрана")).toBeTruthy();
    expect(core.sent("POST /api/projects/p1/card-image")).toHaveLength(1);
    await waitFor(
      () => {
        const cards = lastScript().scenes[0].cards ?? [];
        expect(cards[0].icon).toBe("🚀");
        expect(cards[0].text).toBe("За минуту");
        expect(cards[1].image).toBe("/data/uploads/cards/p1_abc.png");
      },
      { timeout: 2000 },
    );
    // для карточки с картинкой эмодзи не вводится
    expect((within(group).getByLabelText("Карточка 2: эмодзи") as HTMLInputElement).disabled).toBe(true);
    expect(errors).toEqual([]);
  });
});
