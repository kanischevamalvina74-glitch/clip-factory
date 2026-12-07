/**
 * Части редактора персонажа на каталоге настоящего ядра (fixtures/core.json, урезан до «Человек» и «Лиса»):
 * раскладка частей по категориям, миниатюры форм, быстрые цвета из палитр, «Тонкая настройка».
 */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  CATS,
  PartSection,
  catOfPart,
  partsByCat,
} from "../pages/character/Categories";
import type { CatalogV2, CharacterV2 } from "../charTypes";
import { FakeCore, fix } from "./fakeCore";

let core: FakeCore;
beforeEach(() => {
  core = new FakeCore()
    .on("POST /api/character/presets", (c) => ({
      part: (c.body as { part: string }).part,
      thumbs: {
        bob: '<svg data-t="bob"></svg>',
        braids: '<svg data-t="braids"></svg>',
      },
    }))
    .install();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const cat = () => fix<CatalogV2>("GET /api/character/v2");
const anya = () => fix<CharacterV2>("GET /api/characters/c1");

describe("Категории", () => {
  it("человек: части по смыслу, «Тело» пустое", () => {
    const c = cat();
    const ch = anya();
    const m = partsByCat(c, ch, c.species.person.parts);
    expect(m.hair).toEqual(["hair", "hair_fringe", "hair_back", "ponytail"]);
    expect(m.eyes).toEqual(["eyes", "brows"]);
    expect(m.clothes).toContain("top");
    expect(m.acc).toContain("glasses");
    expect(m.body).toEqual([]);
    expect(catOfPart(m, "glasses")).toBe("acc");
    expect(catOfPart(m, "nope")).toBeNull();
  });

  it("лиса: по группам каталога, шарф и рюкзак — аксессуары", () => {
    const c = cat();
    const fox = { ...anya(), kind: "animal", species: "fox" } as CharacterV2;
    const m = partsByCat(c, fox, c.species.fox.parts);
    expect(m.face).toContain("muzzle");
    expect(m.eyes).toEqual(["eyes", "brows"]);
    expect(m.body).toEqual(expect.arrayContaining(["fur", "tail", "paws"]));
    expect(m.acc).toEqual(expect.arrayContaining(["scarf", "backpack", "hat"]));
    expect(m.clothes).toEqual([]);
  });

  it("в списке категорий есть «Цвета» и «Поза»", () => {
    expect(CATS.map((c) => c.name)).toEqual([
      "Лицо",
      "Глаза",
      "Причёска",
      "Тело",
      "Одежда",
      "Аксессуары",
      "Цвета",
      "Поза",
    ]);
  });
});

describe("Секция части", () => {
  function renderHair(onChange = vi.fn()) {
    const c = cat();
    const ch = anya();
    render(
      <PartSection
        cat={c}
        def={c.parts.hair}
        part={ch.parts.hair}
        ch={ch}
        selected={false}
        onChange={onChange}
        onReset={() => undefined}
      />,
    );
    return onChange;
  }

  it("формы — плитки с миниатюрами, выбор меняет форму", async () => {
    const onChange = renderHair();
    const grid = screen.getByRole("radiogroup", { name: "Причёска: форма" });
    expect(within(grid).getAllByRole("radio")).toHaveLength(18);
    expect(
      screen.getByRole("radio", { name: "Каре" }).getAttribute("aria-checked"),
    ).toBe("true");
    // миниатюры приходят от ядра одним запросом на часть
    await vi.waitFor(() =>
      expect(
        screen
          .getByRole("radio", { name: "Каре" })
          .querySelector("[data-t=bob]"),
      ).toBeTruthy(),
    );
    expect(core.sent("POST /api/character/presets")[0].body).toMatchObject({
      part: "hair",
    });
    fireEvent.click(screen.getByRole("radio", { name: "Косички" }));
    expect(onChange).toHaveBeenCalledWith({ shape: "braids" });
  });

  it("быстрые цвета из палитры каталога и свой цвет", () => {
    const onChange = renderHair();
    const pal = cat().palettes?.hair ?? [];
    expect(pal.length).toBeGreaterThan(1);
    const group = screen.getByRole("group", {
      name: "Палитра: Причёска · Цвет",
    });
    expect(within(group).getAllByRole("button")).toHaveLength(pal.length);
    expect(
      screen.getByRole("group", { name: "Палитра: Причёска · Кончики" }),
    ).toBeTruthy();
    const other = pal.find((c) => c.toLowerCase() !== "#2b2224")!;
    fireEvent.click(
      screen.getByLabelText(`Причёска · Цвет ${other.toUpperCase()}`),
    );
    expect(onChange).toHaveBeenCalledWith({ color: other });
    fireEvent.change(screen.getByLabelText("Причёска · Цвет: свой цвет"), {
      target: { value: "#123456" },
    });
    expect(onChange).toHaveBeenCalledWith({ color: "#123456" });
  });

  it("«Тонкая настройка»: ползунки части", () => {
    renderHair();
    const fine = screen.getByText("Тонкая настройка").closest("details")!;
    expect(within(fine).getByText("Объём")).toBeTruthy();
    expect(within(fine).getByText("Положение X")).toBeTruthy();
  });

  it("необязательная часть: переключатель «Показать»", () => {
    const c = cat();
    const ch = anya();
    const onChange = vi.fn();
    render(
      <PartSection
        cat={c}
        def={c.parts.glasses}
        part={{ ...ch.parts.glasses, on: false }}
        ch={ch}
        selected={false}
        onChange={onChange}
        onReset={() => undefined}
      />,
    );
    fireEvent.click(screen.getByRole("switch", { name: "Показать" }));
    expect(onChange).toHaveBeenCalledWith({ on: true });
  });
});
