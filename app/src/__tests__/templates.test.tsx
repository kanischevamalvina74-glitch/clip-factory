/**
 * Страница «Шаблоны»: шаблоны роликов с настоящими превью, фильтр по категориям,
 * «Создать ролик по шаблону» и макеты сцен — на ответах настоящего ядра (fixtures/core.json).
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { defaultLength } from "../pages/Templates";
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

function open() {
  window.location.hash = "templates";
  return render(<App />);
}

type Meta = { templates: { id: string; name: string; category: string; new: boolean }[]; categories: Record<string, string> };
type Layout = { id: string; name: string };

describe("Шаблоны", () => {
  it("показывает 16 шаблонов роликов с превью ядра и 17 макетов сцен", async () => {
    const meta = fix<Meta>("GET /api/editor/meta");
    const layouts = fix<Layout[]>("GET /api/templates");
    expect(meta.templates).toHaveLength(16);
    expect(layouts).toHaveLength(17);
    open();
    expect(await screen.findByRole("heading", { name: "Шаблоны" })).toBeTruthy();
    const videos = await screen.findByRole("region", { name: "Шаблоны роликов" });
    await waitFor(() => expect(within(videos).getAllByRole("article")).toHaveLength(16));
    const kinetic = within(videos).getByRole("article", { name: "Кинетические титры" });
    const img = within(kinetic).getByRole("img") as HTMLImageElement;
    expect(img.src).toContain("/api/edit-templates/kinetic/preview.png");
    // NEW — только у новых шаблонов
    const fresh = meta.templates.filter((g) => g.new).length;
    expect(within(videos).getAllByText("NEW")).toHaveLength(fresh);

    const scenes = screen.getByRole("region", { name: "Макеты сцен" });
    await waitFor(() => expect(within(scenes).getAllByRole("article")).toHaveLength(17));
    const stat = within(scenes).getByRole("article", { name: "Статистика" });
    expect((within(stat).getByRole("img") as HTMLImageElement).src).toContain("/api/templates/stat/preview.png");
    // новые макеты: ИИ выбирает их сам — без пометки «из шаблона»
    for (const [name, id] of [["Карта шагов", "step_map"], ["Сетка карточек", "card_grid"]]) {
      const card = within(scenes).getByRole("article", { name });
      expect((within(card).getByRole("img") as HTMLImageElement).src).toContain(`/api/templates/${id}/preview.png`);
      expect(within(card).queryByText("из шаблона")).toBeNull();
    }
    expect(within(scenes).getByText(/ИИ выбирает макет сам, в монтаже его можно сменить/)).toBeTruthy();
    expect(errors).toEqual([]);
    expect(core.missing).toEqual([]);
  });

  it("фильтрует шаблоны по категории", async () => {
    const meta = fix<Meta>("GET /api/editor/meta");
    open();
    const videos = await screen.findByRole("region", { name: "Шаблоны роликов" });
    await waitFor(() => expect(within(videos).getAllByRole("article")).toHaveLength(16));
    const chips = within(videos).getByRole("group", { name: "Категории" });
    fireEvent.click(within(chips).getByRole("button", { name: meta.categories.compare }));
    const want = meta.templates.filter((g) => g.category === "compare").map((g) => g.name);
    expect(within(videos).getAllByRole("article").map((a) => a.getAttribute("aria-label"))).toEqual(want);
    fireEvent.click(within(chips).getByRole("button", { name: "Все" }));
    expect(within(videos).getAllByRole("article")).toHaveLength(16);
  });

  it("создаёт ролик по шаблону и уводит в «Ролики»", async () => {
    core.on("POST /api/series", (c) => ({ ...fix<object[]>("GET /api/series")[0], body: c.body }));
    open();
    const videos = await screen.findByRole("region", { name: "Шаблоны роликов" });
    const card = await within(videos).findByRole("article", { name: "Сравнение" });
    fireEvent.click(within(card).getByRole("button", { name: "Создать ролик по шаблону" }));
    const dlg = await screen.findByRole("dialog", { name: "Ролик по шаблону «Сравнение»" });
    const go = within(dlg).getByRole("button", { name: "Создать ролик" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(within(dlg).getByLabelText("Тема ролика"), { target: { value: "Python или Java" } });
    fireEvent.click(within(dlg).getByRole("button", { name: "15 сек" }));
    fireEvent.click(go);
    await waitFor(() =>
      expect(core.sent("POST /api/series").map((c) => c.body)).toEqual([
        { theme: "Python или Java", count: 1, length_s: 15, template_id: "compare" },
      ]),
    );
    expect(await screen.findByRole("heading", { name: "Ролики" })).toBeTruthy();
  });

  it("показывает ошибку ядра и не закрывает окно", async () => {
    core.on("POST /api/series", () => new Response(JSON.stringify({ detail: "Нет такого шаблона" }), { status: 404 }));
    open();
    const videos = await screen.findByRole("region", { name: "Шаблоны роликов" });
    const card = await within(videos).findByRole("article", { name: "Мем" });
    fireEvent.click(within(card).getByRole("button", { name: "Создать ролик по шаблону" }));
    const dlg = await screen.findByRole("dialog");
    fireEvent.change(within(dlg).getByLabelText("Тема ролика"), { target: { value: "Код с первого раза" } });
    fireEvent.click(within(dlg).getByRole("button", { name: "Создать ролик" }));
    expect(await within(dlg).findByText("Нет такого шаблона")).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("длина по умолчанию берётся из описания шаблона", () => {
    expect(defaultLength("По слову · 10–30 с")).toBe(30);
    expect(defaultLength("Подпись сверху/снизу · 5–12 с")).toBe(15);
    expect(defaultLength("Губы под голос · 15–60 с")).toBe(60);
    expect(defaultLength("Пункты по одному · 20–45 с")).toBe(45);
    expect(defaultLength("без чисел")).toBe(30);
  });
});
