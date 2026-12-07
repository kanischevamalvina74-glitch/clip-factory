/**
 * Экран «Персонаж» целиком на ответах настоящего ядра (fixtures/core.json): персонаж c1 «Аня»,
 * режимы «Собрать вручную» / «Сгенерировать», категории справа, отмена и повтор, «Случайно»,
 * «Сохранить» и «Использовать в ролике».
 */
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CharacterPage from "../pages/Character";
import type { CharacterV2 } from "../charTypes";
import { FakeCore, fix } from "./fakeCore";

let core: FakeCore;
const anya = () => fix<CharacterV2>("GET /api/characters/c1");
const VIEW = {
  svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 1024" width="512" height="1024"><rect/></svg>',
  boxes: {},
  part_boxes: { hair: [180, 60, 150, 120], top: [160, 420, 190, 220] },
  order: [],
  canvas: { w: 512, h: 1024 },
  view: [0, 0, 512, 1024],
};

beforeEach(() => {
  core = new FakeCore()
    .on("GET /api/characters", [anya()])
    .on("POST /api/character/view", VIEW)
    .on("POST /api/character/presets", (c) => ({
      part: (c.body as { part: string }).part,
      thumbs: {},
    }))
    .on("GET /api/character/species-thumb/person", { svg: "<svg></svg>" })
    .on("PUT /api/characters/c1", (c) => ({
      ...(c.body as object),
      updated: 1765000001,
    }))
    .on("PUT /api/projects/p1", fix("GET /api/projects/p1"))
    .install();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** Плитка формы причёски (такие же названия бывают у других частей: «Волосы сзади»). */
const hair = (name: string) =>
  within(screen.getByRole("radiogroup", { name: "Причёска: форма" })).getByRole(
    "radio",
    { name },
  );

async function openEditor() {
  render(<CharacterPage />);
  await screen.findByDisplayValue("Аня");
  await screen.findByRole("img", { name: /Персонаж «Аня»/ });
}

describe("Редактор персонажа", () => {
  it("открывает первого персонажа: сцена, категории, «Сохранено»", async () => {
    await openEditor();
    const rail = screen.getByRole("tablist", { name: "Категории" });
    expect(
      within(rail)
        .getAllByRole("tab")
        .map((t) => t.textContent),
    ).toEqual([
      "Лицо",
      "Глаза",
      "Причёска",
      "Одежда",
      "Аксессуары",
      "Цвета",
      "Поза",
    ]);
    expect(
      within(rail)
        .getByRole("tab", { name: "Причёска" })
        .getAttribute("aria-selected"),
    ).toBe("true");
    expect(
      screen.getByRole("radiogroup", { name: "Причёска: форма" }),
    ).toBeTruthy();
    expect(screen.getByText("Сохранено")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Сохранить/ })).toHaveProperty(
      "disabled",
      true,
    );
    expect(screen.getByRole("button", { name: "Отменить" })).toHaveProperty(
      "disabled",
      true,
    );
    expect(core.sent("GET /api/characters/c1/portraits")).toHaveLength(1);
    expect(core.missing).toEqual([]);
  });

  it("правка, отмена и повтор", async () => {
    await openEditor();
    fireEvent.click(hair("Косички"));
    expect(hair("Косички").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("Есть несохранённые изменения")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Отменить" }));
    expect(hair("Каре").getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText("Сохранено")).toBeTruthy();
    fireEvent.keyDown(window, { key: "z", ctrlKey: true, shiftKey: true });
    expect(hair("Косички").getAttribute("aria-checked")).toBe("true");
  });

  it("«Сохранить» отправляет части без слоёв v1", async () => {
    await openEditor();
    fireEvent.click(hair("Косички"));
    fireEvent.click(screen.getByRole("button", { name: /Сохранить/ }));
    await screen.findByText("Сохранено");
    const [put] = core.sent("PUT /api/characters/c1");
    const body = put.body as Record<string, unknown>;
    expect((body.parts as Record<string, { shape: string }>).hair.shape).toBe(
      "braids",
    );
    expect(body).not.toHaveProperty("clothes");
    expect(body).not.toHaveProperty("accessories");
  });

  it("категории «Цвета» и «Поза»", async () => {
    await openEditor();
    fireEvent.click(screen.getByRole("tab", { name: "Цвета" }));
    const panel = screen.getByRole("tabpanel", { name: "Цвета" });
    expect(
      within(panel).getByRole("group", { name: "Палитра: Причёска · Цвет" }),
    ).toBeTruthy();
    const skin = fix<{ palettes: Record<string, string[]> }>(
      "GET /api/character/v2",
    ).palettes.skin;
    fireEvent.click(
      within(panel).getAllByRole("button", {
        name: `Кожа ${skin[0].toUpperCase()}`,
      })[0],
    );
    expect(screen.getByText("Есть несохранённые изменения")).toBeTruthy();

    fireEvent.click(screen.getByRole("tab", { name: "Поза" }));
    fireEvent.click(screen.getByRole("radio", { name: "Машет" }));
    expect(
      screen.getByRole("radio", { name: "Машет" }).getAttribute("aria-checked"),
    ).toBe("true");
    expect(
      screen
        .getByRole("switch", { name: "Моргание" })
        .getAttribute("aria-checked"),
    ).toBe("true");
  });

  it("«Случайно» берёт новый вид у ядра и попадает в историю", async () => {
    core.on("POST /api/character/random", () => {
      const r = anya();
      r.parts.hair.shape = "afro";
      return r;
    });
    await openEditor();
    fireEvent.click(screen.getByRole("button", { name: /Случайно/ }));
    await waitFor(() =>
      expect(hair("Афро").getAttribute("aria-checked")).toBe("true"),
    );
    expect(core.sent("POST /api/character/random")[0].body).toMatchObject({
      kind: "human",
      species: "person",
    });
    expect(screen.getByRole("button", { name: "Отменить" })).toHaveProperty(
      "disabled",
      false,
    );
  });

  it("режим «Сгенерировать» открывает панель генерации", async () => {
    await openEditor();
    fireEvent.click(screen.getByRole("tab", { name: /Сгенерировать/ }));
    expect(
      screen
        .getByRole("tab", { name: /Сгенерировать/ })
        .getAttribute("aria-selected"),
    ).toBe("true");
    await waitFor(() =>
      expect(core.sent("GET /api/character/gen/options")).toHaveLength(1),
    );
    // категория справа возвращает к ручной сборке
    fireEvent.click(screen.getByRole("tab", { name: "Глаза" }));
    expect(
      screen
        .getByRole("tab", { name: /Собрать вручную/ })
        .getAttribute("aria-selected"),
    ).toBe("true");
  });

  it("«Использовать в ролике»: выбранный ролик получает персонажа", async () => {
    await openEditor();
    fireEvent.click(
      screen.getByRole("button", { name: /Использовать в ролике/ }),
    );
    const menu = await screen.findByRole("menu", { name: "Ролики" });
    fireEvent.click(
      await within(menu).findByRole("menuitem", { name: /Три факта о сне/ }),
    );
    await screen.findByText("Персонаж добавлен в ролик «Три факта о сне»");
    const [put] = core.sent("PUT /api/projects/p1");
    expect(put.body).toEqual({ character: { character_id: "c1" } });
    // персонаж не менялся — лишнего сохранения нет
    expect(core.sent("PUT /api/characters/c1")).toHaveLength(0);
  });

  it("несохранённые правки сохраняются перед добавлением в ролик", async () => {
    await openEditor();
    fireEvent.click(hair("Косички"));
    fireEvent.click(
      screen.getByRole("button", { name: /Использовать в ролике/ }),
    );
    const menu = await screen.findByRole("menu", { name: "Ролики" });
    fireEvent.click(
      await within(menu).findByRole("menuitem", { name: /Три факта о сне/ }),
    );
    await screen.findByText(/Персонаж добавлен в ролик/);
    expect(core.sent("PUT /api/characters/c1")).toHaveLength(1);
  });
});
