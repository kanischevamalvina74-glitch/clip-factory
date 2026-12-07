/**
 * Панель «Генерация» редактора персонажа на ответах настоящего ядра (fixtures/core.json):
 * стили из каталога, недоступность с причинами, запуск, прогресс, выбор и удаление «портрета».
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
import {
  GenPanel,
  PortraitPane,
  StageViewSwitch,
} from "../pages/character/GenPanel";
import type { CharacterV2, GenJob, GenOptions, Portraits } from "../charTypes";
import { FakeCore, fail, fix } from "./fakeCore";

let core: FakeCore;
beforeEach(() => {
  core = new FakeCore().install();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const ch = { id: "c1", name: "Аня" } as unknown as CharacterV2;
const portraits = () => fix<Portraits>("GET /api/characters/c1/portraits");
const available = () => {
  const o = fix<GenOptions>("GET /api/character/gen/options");
  o.availability = {
    ...o.availability,
    available: true,
    cloud_images: true,
    reasons: [],
  };
  return o;
};

function job(over: Partial<GenJob> = {}): GenJob {
  return {
    id: "j1",
    character_id: "c1",
    status: "running",
    progress: 0,
    stage: "Рисую варианты в облаке NVIDIA",
    eta_s: 18,
    variants: [],
    notices: [],
    error: null,
    backend: "nvidia",
    engine: "",
    model: "black-forest-labs/flux.1-schnell",
    count: 2,
    seed: 7,
    started: 0,
    ...over,
  };
}

describe("Генерация персонажа", () => {
  it("несохранённый персонаж: просит сохранить", async () => {
    const onSave = vi.fn();
    render(
      <GenPanel
        ch={{ ...ch, id: null } as unknown as CharacterV2}
        dirty
        portraits={null}
        onPortraits={vi.fn()}
        onSave={onSave}
      />,
    );
    fireEvent.click(await screen.findByText("Сохранить"));
    expect(onSave).toHaveBeenCalled();
  });

  it("каталог стилей по группам, фотореализм по умолчанию; без ключа и видеокарты — причины", async () => {
    render(
      <GenPanel
        ch={ch}
        dirty={false}
        portraits={portraits()}
        onPortraits={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    const group = await screen.findByRole("radiogroup", {
      name: "Стиль генерации",
    });
    await waitFor(() =>
      expect(within(group).getAllByRole("radio").length).toBe(25),
    );
    expect(
      within(group)
        .getByRole("radio", { name: "Фотореализм" })
        .getAttribute("aria-checked"),
    ).toBe("true");
    for (const g of [
      "Аватар из фото",
      "Реализм",
      "3D",
      "Рисунок",
      "Стилизация",
    ])
      expect(within(group).getByText(g)).toBeTruthy();
    // у каждой карточки — своя миниатюра, нарисованная на месте (без картинок из сети)
    expect(
      within(group).getAllByRole("img", { name: /Пример стиля/ }),
    ).toHaveLength(25);
    expect(
      within(group).getByRole("img", { name: "Пример стиля «Поп-арт»" }),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("radio", { name: "В полный рост" })
        .getAttribute("aria-checked"),
    ).toBe("true");
    expect(screen.getByText("Рисовать сейчас нечем")).toBeTruthy();
    expect(screen.getByText(/Ключ NVIDIA не введён/)).toBeTruthy();
    expect(
      (screen.getByText("Сгенерировать").closest("button") as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(screen.getByAltText(/3D мультфильм, seed 7/)).toBeTruthy();
    expect(core.missing).toEqual([]);
  });

  it("запуск: описание, стиль, свой стиль, прогресс и готовые варианты", async () => {
    const p = portraits();
    const v = p.variants[0];
    core.on("GET /api/character/gen/options", available());
    core.on("POST /api/characters/c1/generate", job());
    core.on(
      "GET /api/character/gen/jobs/j1",
      job({
        status: "done",
        progress: 1,
        stage: null,
        variants: [v, { ...v, id: "v2" }],
      }),
    );
    core.on("GET /api/characters/c1/portraits", {
      ...p,
      variants: [v, { ...v, id: "v2" }],
    });
    const onPortraits = vi.fn();
    render(
      <GenPanel
        ch={ch}
        dirty={false}
        portraits={{ ...p, variants: [] }}
        onPortraits={onPortraits}
        onSave={vi.fn()}
      />,
    );
    fireEvent.change(await screen.findByLabelText("Описание персонажа"), {
      target: { value: "Храбрый рыцарь" },
    });
    fireEvent.click(
      await screen.findByRole("radio", { name: "Кинематографичный" }),
    );
    fireEvent.change(screen.getByLabelText("Свой стиль"), {
      target: { value: "туманное утро" },
    });
    fireEvent.change(screen.getByLabelText("Число вариантов"), {
      target: { value: "2" },
    });
    fireEvent.change(screen.getByLabelText("Seed"), {
      target: { value: "7a" },
    });
    fireEvent.click(screen.getByText("Сгенерировать"));
    expect(await screen.findByRole("progressbar")).toBeTruthy();
    expect(screen.getByText(/0 из 2 · осталось ≈18 с/)).toBeTruthy();
    const fd = core.sent("POST /api/characters/c1/generate")[0]
      .body as FormData;
    expect(fd.get("description")).toBe("Храбрый рыцарь");
    expect(fd.get("style")).toBe("cinematic");
    expect(fd.get("custom_style")).toBe("туманное утро");
    expect(fd.get("count")).toBe("2");
    expect(fd.get("seed")).toBe("7");
    expect(fd.get("reference")).toBe("character");
    expect(fd.get("mode")).toBe("description");
    expect(fd.get("framing")).toBe("full");
    await waitFor(() => expect(onPortraits).toHaveBeenCalled(), {
      timeout: 3000,
    });
    const last = onPortraits.mock.calls[onPortraits.mock.calls.length - 1];
    expect(last[0].variants).toHaveLength(2);
    await waitFor(() => expect(screen.queryByRole("progressbar")).toBeNull(), {
      timeout: 3000,
    });
  });

  it("«Из фото»: селфи обязательно, кадр «Голова», сходство в облаке приблизительное; ошибка по-русски", async () => {
    core.on("GET /api/character/gen/options", available());
    core.on(
      "POST /api/characters/c1/generate",
      fail(409, "Уже идёт генерация — дождитесь её или остановите"),
    );
    render(
      <GenPanel
        ch={ch}
        dirty
        portraits={portraits()}
        onPortraits={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    fireEvent.click(await screen.findByRole("tab", { name: "Из фото" }));
    expect(screen.getByText("Загрузите селфи")).toBeTruthy();
    expect(screen.getByText(/сходство приблизительное/)).toBeTruthy();
    expect(screen.queryByRole("radiogroup", { name: "Опора" })).toBeNull();
    expect(
      screen
        .getByRole("radio", { name: "Голова" })
        .getAttribute("aria-checked"),
    ).toBe("true");
    fireEvent.click(
      screen.getByRole("radio", { name: "Мультяшный 3D-портрет" }),
    );
    expect(
      (screen.getByText("Сгенерировать").closest("button") as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    const f = new File([new Uint8Array([1, 2, 3])], "me.png", {
      type: "image/png",
    });
    fireEvent.change(screen.getByLabelText("Фото для опоры"), {
      target: { files: [f] },
    });
    fireEvent.click(screen.getByText("Сгенерировать"));
    expect(
      await screen.findByText(
        "Уже идёт генерация — дождитесь её или остановите",
      ),
    ).toBeTruthy();
    const fd = core.sent("POST /api/characters/c1/generate")[0]
      .body as FormData;
    expect(fd.get("reference")).toBe("photo");
    expect(fd.get("mode")).toBe("photo");
    expect(fd.get("framing")).toBe("head");
    expect(fd.get("style")).toBe("toonportrait");
    expect((fd.get("photo") as File).name).toBe("me.png");
  });

  it("«Из фото» со своей видеокартой: без оговорки о приблизительном сходстве", async () => {
    const o = available();
    o.availability.local_images = true;
    core.on("GET /api/character/gen/options", o);
    render(
      <GenPanel
        ch={ch}
        dirty={false}
        portraits={portraits()}
        onPortraits={vi.fn()}
        onSave={vi.fn()}
      />,
    );
    fireEvent.click(await screen.findByRole("tab", { name: "Из фото" }));
    expect(screen.getByText(/фото задаёт лицо персонажа/)).toBeTruthy();
    expect(screen.queryByText(/сходство приблизительное/)).toBeNull();
  });

  it("«Сделать портретом», «Снять» и удаление варианта", async () => {
    const p = portraits();
    core.on("PUT /api/characters/c1/portrait", (c) => ({
      ...p,
      selected: (c.body as { variant_id: string | null }).variant_id,
    }));
    core.on("DELETE /api/characters/c1/portraits/v1", { ...p, variants: [] });
    const onPortraits = vi.fn();
    const { rerender } = render(
      <GenPanel
        ch={ch}
        dirty={false}
        portraits={p}
        onPortraits={onPortraits}
        onSave={vi.fn()}
      />,
    );
    fireEvent.click(await screen.findByText("Сделать портретом"));
    await waitFor(() =>
      expect(onPortraits).toHaveBeenCalledWith(
        expect.objectContaining({ selected: "v1" }),
      ),
    );
    expect(core.sent("PUT /api/characters/c1/portrait")[0].body).toEqual({
      variant_id: "v1",
    });
    rerender(
      <GenPanel
        ch={ch}
        dirty={false}
        portraits={{ ...p, selected: "v1" }}
        onPortraits={onPortraits}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("Портрет")).toBeTruthy();
    fireEvent.click(screen.getByText("Снять"));
    await waitFor(() =>
      expect(core.sent("PUT /api/characters/c1/portrait")[1].body).toEqual({
        variant_id: null,
      }),
    );
    fireEvent.click(screen.getByLabelText("Удалить вариант"));
    await waitFor(() =>
      expect(core.sent("DELETE /api/characters/c1/portraits/v1")).toHaveLength(
        1,
      ),
    );
  });

  it("портрет на сцене и переключатель вида", () => {
    const v = portraits().variants[0];
    const onView = vi.fn();
    render(
      <>
        <StageViewSwitch view="both" onView={onView} />
        <PortraitPane v={v} />
      </>,
    );
    expect(
      screen.getByRole("tab", { name: "Рядом" }).getAttribute("aria-selected"),
    ).toBe("true");
    fireEvent.click(screen.getByRole("tab", { name: "Портрет" }));
    expect(onView).toHaveBeenCalledWith("portrait");
    expect(
      (screen.getByAltText("Портрет персонажа") as HTMLImageElement).src,
    ).toContain("/api/characters/c1/portraits/v1.png");
  });
});
