import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillsPage from "../pages/Skills";
import { StoryboardDialog } from "../pages/StoryboardImport";
import type { Skill, StoryboardReport } from "../storyboardApi";
import { FakeCore, fail } from "./fakeCore";
import data from "./fixtures/storyboard.json";

// Ответы настоящего ядра на пример пользователя (core: POST /api/storyboard/parse, GET /api/skills)
const PARSE = data.parse as unknown as StoryboardReport;
const SKILLS = data.skills as unknown as {
  skills: Skill[];
  templates: { id: string; name: string }[];
};
const CHARS = [
  { id: "c_asya", name: "Ася" },
  { id: "c_bob", name: "Боб" },
];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function core() {
  return new FakeCore()
    .on("GET /api/characters", CHARS)
    .on("POST /api/storyboard/parse", PARSE)
    .on("POST /api/storyboard/check", (c) => {
      const sb = (c.body as { storyboard: StoryboardReport["storyboard"] })
        .storyboard;
      const long = sb.rows[1].voiceover.length > 40;
      return {
        ...PARSE,
        storyboard: sb,
        method: "edit",
        warnings: long ? ["Строка 2: проверьте текст."] : [],
        timing: PARSE.timing.map((t, i) =>
          i === 1 && long
            ? {
                ...t,
                status: "too_long",
                message: "≈5,0 с речи не помещается даже на ×1,30",
              }
            : t,
        ),
      };
    })
    .on("POST /api/storyboard/create", (c) => ({
      id: "p_new",
      title: "x",
      body: c.body,
    }))
    .on("POST /api/skills/from-storyboard", (c) => ({
      ...SKILLS.skills[0],
      id: "u1",
      builtin: false,
      name: (c.body as { name: string }).name,
    }))
    .install();
}

describe("Вставить раскадровку", () => {
  it("разбор → предпросмотр таблицы → правка → ролик с персонажем и «Живыми сценами»", async () => {
    const fc = core();
    const onCreated = vi.fn();
    const onClose = vi.fn();
    render(<StoryboardDialog onClose={onClose} onCreated={onCreated} />);
    fireEvent.change(screen.getByLabelText("Текст раскадровки"), {
      target: { value: data.text },
    });
    fireEvent.click(screen.getByText("Разобрать"));
    // предпросмотр: строки, склеенное слово, ЗАГЛАВНЫЕ титры, немая сцена, камера по словам
    expect(await screen.findByLabelText("Действие, строка 4")).toHaveProperty(
      "value",
      "Показывает пальцем, закрывает лицо рукой",
    );
    expect(fc.sent("POST /api/storyboard/parse")[0].body).toEqual({
      text: data.text,
      llm: true,
    });
    expect(screen.getByLabelText("Титр, строка 1")).toHaveProperty(
      "value",
      "Я СЛОМАЛА ПРОД В 2 ЧАСА НОЧИ",
    );
    expect(screen.getByLabelText("Озвучка, строка 6")).toHaveProperty(
      "value",
      "",
    );
    expect(screen.getByLabelText("Камера, строка 3")).toHaveProperty(
      "value",
      "pan",
    );
    expect(screen.getByLabelText("Пометка в конце")).toHaveProperty(
      "value",
      "Ася — цифровой персонаж",
    );
    expect(screen.getByLabelText("Призыв")).toHaveProperty(
      "value",
      "Расскажи в комментах свой самый дорогой баг",
    );
    expect(
      screen.getByText("6 сцен · 30 с (по заголовку — 30 с)"),
    ).toBeTruthy();
    expect(screen.getByText(/голос ускорится до ×1,25/)).toBeTruthy(); // первая сцена: 2 с на фразу
    expect(screen.getAllByText("Без голоса").length).toBe(1);
    // Ася найдена среди сохранённых персонажей
    await waitFor(() =>
      expect(screen.getByLabelText("Персонаж")).toHaveProperty(
        "value",
        "c_asya",
      ),
    );
    // правка озвучки → перепроверка в ядре → предупреждение
    fireEvent.change(screen.getByLabelText("Озвучка, строка 2"), {
      target: {
        value: "Окей, разбираемся, и это очень длинная фраза на три секунды",
      },
    });
    expect(
      await screen.findByText(
        /не помещается даже на ×1,30/,
        {},
        { timeout: 2000 },
      ),
    ).toBeTruthy();
    expect(screen.getByLabelText("Предупреждения").textContent).toContain(
      "Строка 2",
    );
    // создание ролика
    fireEvent.change(screen.getByLabelText("Качество кадров"), {
      target: { value: "sd15" },
    });
    fireEvent.click(screen.getByText("Создать ролик"));
    await waitFor(() => expect(onCreated).toHaveBeenCalled());
    const body = fc.sent("POST /api/storyboard/create")[0].body as Record<
      string,
      unknown
    > & {
      storyboard: { rows: { voiceover: string }[] };
    };
    expect(body.character_id).toBe("c_asya");
    expect(body.live).toBe(true);
    expect(body.engine).toBe("sd15");
    expect(body.storyboard.rows[1].voiceover).toContain("очень длинная фраза");
    expect(onClose).toHaveBeenCalled();
    expect(fc.missing).toEqual([]);
  });

  it("«Сохранить как скил» и ошибка разбора", async () => {
    const fc = core();
    fc.on("POST /api/storyboard/parse", (c) =>
      (c.body as { text: string }).text.includes("|")
        ? PARSE
        : fail(422, "Не нашёл строк со временем вида «0–2» или «0:00–0:02»."),
    );
    render(
      <StoryboardDialog
        onClose={() => undefined}
        onCreated={() => undefined}
      />,
    );
    fireEvent.change(screen.getByLabelText("Текст раскадровки"), {
      target: { value: "просто тема" },
    });
    fireEvent.click(screen.getByText("Разобрать"));
    expect(await screen.findByText(/Не нашёл строк со временем/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Текст раскадровки"), {
      target: { value: data.text },
    });
    fireEvent.click(screen.getByText("Разобрать"));
    await screen.findByLabelText("Визуал, строка 1");
    fireEvent.click(screen.getByText("Сохранить как скил"));
    fireEvent.change(screen.getByLabelText("Название скила"), {
      target: { value: "Мой факап" },
    });
    fireEvent.click(screen.getByText("Сохранить"));
    expect(
      await screen.findByText(
        "Скил «Мой факап» сохранён — он есть в разделе «Скилы».",
      ),
    ).toBeTruthy();
    const body = fc.sent("POST /api/skills/from-storyboard")[0].body as {
      name: string;
      storyboard: { title: string };
    };
    expect(body.name).toBe("Мой факап");
    expect(body.storyboard.title).toBe("Я сломала прод в 2 часа ночи");
  });

  it("раскадровка от модели открывается сразу в таблице и помнит скил", async () => {
    const fc = core();
    render(
      <StoryboardDialog
        initial={{ ...PARSE, method: "llm" }}
        skillId="fakap"
        onClose={() => undefined}
        onCreated={() => undefined}
      />,
    );
    expect(screen.getByText(/Таблицу разобрала модель/)).toBeTruthy();
    fireEvent.click(screen.getByText("Создать ролик"));
    await waitFor(() =>
      expect(fc.sent("POST /api/storyboard/create").length).toBe(1),
    );
    expect(
      (fc.sent("POST /api/storyboard/create")[0].body as { skill_id: string })
        .skill_id,
    ).toBe("fakap");
  });
});

describe("Скилы", () => {
  function skillsCore() {
    const own: Skill = {
      ...SKILLS.skills[1],
      id: "u_own",
      name: "Мой рецепт",
      builtin: false,
    };
    return core()
      .on("GET /api/skills", { ...SKILLS, skills: [...SKILLS.skills, own] })
      .on("POST /api/skills/fakap/generate", {
        ...PARSE,
        raw: data.text,
        skill_id: "fakap",
      })
      .on("POST /api/skills/fakap/duplicate", {
        ...SKILLS.skills[0],
        id: "u_copy",
        builtin: false,
        name: "Копия",
      })
      .on("PUT /api/skills/u_copy", (c) => c.body as object)
      .on("POST /api/skills", (c) => ({ ...(c.body as object), id: "u_new" }))
      .on("DELETE /api/skills/u_own", { ok: true });
  }

  it("список, генерация раскадровки по скилу и переход к таблице", async () => {
    const fc = skillsCore();
    const onOpen = vi.fn();
    render(<SkillsPage onOpen={onOpen} />);
    expect(
      await screen.findByLabelText("Выбрать «Факап-история (я сломал(а)…)»"),
    ).toBeTruthy();
    for (const n of [
      "Хук + 3 факта",
      "До / после",
      "Миф vs правда",
      "Туториал за 30 сек",
      "Реакция / POV",
      "Сторителлинг с выводом",
      "Вопрос к аудитории",
      "Мой рецепт",
    ]) {
      expect(screen.getAllByText(n).length).toBeGreaterThan(0);
    }
    // у встроенных нет «Изменить» и «Удалить», у своего — есть
    expect(screen.queryByLabelText("Удалить «Хук + 3 факта»")).toBeNull();
    expect(screen.getByLabelText("Удалить «Мой рецепт»")).toBeTruthy();
    await waitFor(() =>
      expect(
        screen.getAllByRole("option", { name: "Персонаж: Ася" }).length,
      ).toBe(1),
    );
    fireEvent.change(screen.getByLabelText("Тема ролика"), {
      target: { value: "удалил базу на проде" },
    });
    fireEvent.change(screen.getByLabelText("Персонаж скила"), {
      target: { value: "Ася" },
    });
    fireEvent.click(screen.getByText("30 с"));
    fireEvent.click(screen.getByText("Написать раскадровку"));
    const dlg = await screen.findByRole("dialog", { name: "Раскадровка" });
    expect(fc.sent("POST /api/skills/fakap/generate")[0].body).toEqual({
      topic: "удалил базу на проде",
      character: "Ася",
      length_s: 30,
    });
    expect(within(dlg).getByLabelText("Титр, строка 4")).toHaveProperty(
      "value",
      "ОДНА БУКВА",
    );
    fireEvent.click(within(dlg).getByText("Создать ролик"));
    await waitFor(() => expect(onOpen).toHaveBeenCalledWith("p_new"));
    expect(
      (fc.sent("POST /api/storyboard/create")[0].body as { skill_id: string })
        .skill_id,
    ).toBe("fakap");
  });

  it("дублировать встроенный, править копию, создать и удалить свой", async () => {
    const fc = skillsCore();
    render(<SkillsPage onOpen={() => undefined} />);
    fireEvent.click(
      await screen.findByLabelText(
        "Дублировать «Факап-история (я сломал(а)…)»",
      ),
    );
    const ed = await screen.findByRole("dialog", { name: "Изменить скил" });
    fireEvent.change(within(ed).getByLabelText("Название"), {
      target: { value: "Факап про дизайн" },
    });
    fireEvent.change(within(ed).getByLabelText("Цель скила"), {
      target: { value: "охват, продажи" },
    });
    fireEvent.click(within(ed).getByLabelText("Убрать бит 6"));
    fireEvent.click(within(ed).getByText("Добавить бит"));
    fireEvent.change(within(ed).getByLabelText("Бит 6"), {
      target: { value: "Подпишись" },
    });
    fireEvent.change(within(ed).getByLabelText("Правила тона"), {
      target: { value: "Коротко\n\nС юмором" },
    });
    fireEvent.click(within(ed).getByText("Сохранить"));
    await waitFor(() =>
      expect(fc.sent("PUT /api/skills/u_copy").length).toBe(1),
    );
    const saved = fc.sent("PUT /api/skills/u_copy")[0].body as Skill;
    expect(saved.name).toBe("Факап про дизайн");
    expect(saved.goal).toEqual(["охват", "продажи"]);
    expect(saved.beats.map((b) => b.name)).toEqual([
      "Признание-хук",
      "Реакция",
      "Попытки",
      "Поворот",
      "Вывод",
      "Подпишись",
    ]);
    expect(saved.tone).toEqual(["Коротко", "С юмором"]);
    // новый скил
    fireEvent.click(screen.getByText("Новый скил"));
    const nw = await screen.findByRole("dialog", { name: "Новый скил" });
    fireEvent.change(within(nw).getByLabelText("Название"), {
      target: { value: "Распаковка" },
    });
    fireEvent.change(within(nw).getByLabelText("Шаблон галереи"), {
      target: { value: "quiz" },
    });
    fireEvent.click(within(nw).getByText("Сохранить"));
    await waitFor(() => expect(fc.sent("POST /api/skills").length).toBe(1));
    const created = fc.sent("POST /api/skills")[0].body as Skill;
    expect(created.name).toBe("Распаковка");
    expect(created.template_id).toBe("quiz");
    expect(created.beats.length).toBe(3);
    // удаление своего
    fireEvent.click(screen.getByLabelText("Удалить «Мой рецепт»"));
    fireEvent.click(await screen.findByText("Удалить"));
    await waitFor(() =>
      expect(fc.sent("DELETE /api/skills/u_own").length).toBe(1),
    );
  });

  it("ошибка модели показывается у формы", async () => {
    skillsCore().on(
      "POST /api/skills/fakap/generate",
      fail(502, "Нет связи с моделью."),
    );
    render(<SkillsPage onOpen={() => undefined} />);
    fireEvent.change(await screen.findByLabelText("Тема ролика"), {
      target: { value: "кофе" },
    });
    await screen.findByLabelText("Выбрать «Факап-история (я сломал(а)…)»");
    fireEvent.click(screen.getByText("Написать раскадровку"));
    expect(await screen.findByText("Нет связи с моделью.")).toBeTruthy();
  });
});
