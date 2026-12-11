/**
 * Экранные тесты: приложение целиком (App → страница) на ответах настоящего ядра из fixtures/core.json.
 * Проверяют, что экраны открываются без ошибок, показывают данные ядра и отправляют в ядро верные запросы.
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
import App from "../App";
import type { Settings } from "../types";
import { FakeCore, fail, fix } from "./fakeCore";

let core: FakeCore;
let errors: unknown[][];

beforeEach(() => {
  core = new FakeCore().install();
  errors = [];
  vi.spyOn(console, "error").mockImplementation(
    (...a: unknown[]) => void errors.push(a),
  );
  // монтаж меряет плеер; в jsdom этого API нет
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.location.hash = "";
});

function open(hash: string) {
  window.location.hash = hash;
  return render(<App />);
}

/** Экран не упал и не просил у ядра того, чего оно не отдаёт. */
function healthy(allowMissing: string[] = []) {
  expect(errors.map((e) => String(e[0]).slice(0, 160))).toEqual([]);
  expect(
    [...new Set(core.missing)].filter((m) => !allowMissing.includes(m)),
  ).toEqual([]);
}

describe("Оболочка приложения", () => {
  it("открывает серии и переходит по меню", async () => {
    open("");
    expect(await screen.findByRole("heading", { name: "Ролики" })).toBeTruthy();
    expect(screen.getByText("Локально · бесплатно")).toBeTruthy();
    // пять разделов вместо восьми пунктов
    expect(within(screen.getByRole("navigation", { name: "Разделы" })).getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Ролики",
      "Создать",
      "Шаблоны",
      "Мой стиль",
      "Настройки",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Настройки" }));
    expect(
      await screen.findByRole("heading", { name: "Настройки" }),
    ).toBeTruthy();
    expect(window.location.hash).toBe("#settings");
    fireEvent.click(screen.getByRole("button", { name: "Мой стиль" }));
    const tabs = await screen.findByRole("tablist", { name: "Мой стиль" });
    fireEvent.click(within(tabs).getByRole("tab", { name: "Голоса" }));
    expect(await screen.findByRole("heading", { name: "Голоса" })).toBeTruthy();
    expect(window.location.hash).toBe("#voices");
    // список Ollama: ядро ходит в Ollama, в фикстуре его нет; «Мой стиль» открывается на персонаже — он создаёт персонажа по умолчанию
    healthy(["GET /api/llm/models", "POST /api/character/default"]);
  });

  it("без ядра показывает понятную ошибку", async () => {
    core.down = true;
    open("");
    expect(
      (await screen.findAllByText("Ядро не отвечает")).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText(/Ядро не запущено/)).toBeTruthy();
  });

  it("мастер первого запуска появляется, пока настройка не завершена", async () => {
    core.on("GET /api/setup/status", {
      ...fix<object>("GET /api/setup/status"),
      done: false,
    });
    open("");
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});

describe("Аккаунты веб-версии", () => {
  it("без входа показывает форму, после входа — приложение и «Выйти»", async () => {
    const user = {
      id: "u1",
      email: "anna@example.com",
      name: "Анна",
      admin: false,
    };
    core.on("GET /api/auth/me", { enabled: true, user: null, signup: true });
    core.on("POST /api/auth/login", () => ({ user }));
    core.on("POST /api/auth/logout", { ok: true });
    open("series");
    const form = await screen.findByRole("form", { name: "Вход" });
    fireEvent.change(within(form).getByLabelText("Email"), {
      target: { value: "anna@example.com" },
    });
    fireEvent.change(within(form).getByLabelText("Пароль"), {
      target: { value: "секрет-123" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Войти" }));
    expect(await screen.findByText("anna@example.com")).toBeTruthy();
    expect(core.sent("POST /api/auth/login")[0].body).toEqual({
      email: "anna@example.com",
      password: "секрет-123",
    });
    fireEvent.click(screen.getByRole("button", { name: "Выйти" }));
    expect(await screen.findByRole("form", { name: "Вход" })).toBeTruthy();
  });

  it("ошибка входа видна, регистрация переключается", async () => {
    core.on("GET /api/auth/me", { enabled: true, user: null, signup: true });
    core.on(
      "POST /api/auth/login",
      () =>
        new Response(JSON.stringify({ detail: "Неверный email или пароль" }), {
          status: 401,
        }),
    );
    open("series");
    const form = await screen.findByRole("form", { name: "Вход" });
    fireEvent.change(within(form).getByLabelText("Email"), {
      target: { value: "a@b.ru" },
    });
    fireEvent.change(within(form).getByLabelText("Пароль"), {
      target: { value: "xxxxxxxx" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Войти" }));
    expect(await screen.findByText("Неверный email или пароль")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /зарегистрироваться/ }));
    expect(
      await screen.findByRole("form", { name: "Регистрация" }),
    ).toBeTruthy();
  });
});

describe("Ролики", () => {
  it("показывает серии ядра и ведёт к «Новому ролику»", async () => {
    open("series");
    expect(await screen.findByText("Сон")).toBeTruthy();
    expect(screen.getByText(/2 видео · 30 сек/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Новый ролик/ }));
    expect(await screen.findByRole("heading", { name: "О чём ролик?" })).toBeTruthy();
    expect(window.location.hash).toBe("#create");
    healthy();
  });

  it("ролик готов — праздник с «Скачать / Поделиться / Сделать ещё»", async () => {
    let done = false;
    const job = { id: "j1", project_id: "p1", status: "rendering", progress: 0.5, title: "Три факта о сне", stage: "Сборка видео" };
    core.on("GET /api/jobs", () => [done ? { ...job, status: "done", progress: 1 } : job]);
    open("series");
    expect(await screen.findByRole("region", { name: "Собираю «Три факта о сне»" })).toBeTruthy();
    expect(screen.getByText(/Сборка видео/)).toBeTruthy();
    done = true;
    const card = await screen.findByRole("region", { name: "Ролик готов" }, { timeout: 4000 });
    expect(within(card).getByRole("link", { name: /Скачать/ }).getAttribute("href")).toMatch(/\/api\/projects\/p1\/video/);
    expect(within(card).getByRole("button", { name: /Поделиться/ })).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: /Сделать ещё/ }));
    expect(await screen.findByRole("heading", { name: "Новый ролик" })).toBeTruthy();
  });
  it("показывает воркеров рендера и предупреждает, когда очередь некому брать", async () => {
    const now = Date.now() / 1000;
    const w = { pid: 1, threads: 2, started: now - 600, jobs_done: 3 };
    core.on("GET /api/jobs", [
      {
        id: "j1",
        project_id: "p1",
        status: "rendering",
        progress: 0.4,
        title: "Три факта о сне",
      },
    ]);
    core.on("GET /api/workers", {
      alive: 1,
      queued: 0,
      workers: [
        { ...w, id: "local-pc", host: "pc", seen: now, alive: true, job: "j1" },
        {
          ...w,
          id: "gpu-1",
          host: "gpu-box",
          seen: now - 7200,
          alive: false,
          job: null,
        },
      ],
    });
    open("series");
    const block = await screen.findByRole("region", {
      name: "Воркеры рендера",
    });
    expect(within(block).getByText("Воркеры · 1 из 2")).toBeTruthy();
    expect(within(block).getByText("Встроенный в ядро")).toBeTruthy();
    expect(within(block).getByText(/рендерит «Три факта о сне»/)).toBeTruthy();
    expect(within(block).getByText(/не отвечает · 2 ч назад/)).toBeTruthy();
    healthy();
  });

  it("очередь без живых воркеров — подсказка запустить воркер", async () => {
    core.on("GET /api/workers", { alive: 0, queued: 2, workers: [] });
    open("series");
    expect(
      await screen.findByText(/2 в очереди, но ни один воркер не отвечает/),
    ).toBeTruthy();
  });

});

describe("Новый ролик", () => {
  it("три нажатия: тема → «Создать сразу» с разумными значениями", async () => {
    const created: unknown[] = [];
    core.on("POST /api/series", (c) => {
      created.push(c.body);
      return fix("GET /api/series/s1");
    });
    open("create");
    const theme = await screen.findByPlaceholderText(/Например/);
    fireEvent.change(theme, { target: { value: "Привычки для учёбы" } });
    fireEvent.click(screen.getByRole("button", { name: "Создать сразу" }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(created[0]).toEqual({ theme: "Привычки для учёбы", count: 1, length_s: 30, auto_render: true });
    expect(await screen.findByRole("heading", { name: "Ролики" })).toBeTruthy();
    healthy();
  });

  it("по шагам: шаблон-карточка и голос попадают в запрос", async () => {
    const created: Record<string, unknown>[] = [];
    core.on("POST /api/series", (c) => {
      created.push(c.body as Record<string, unknown>);
      return fix("GET /api/series/s1");
    });
    open("create");
    fireEvent.change(await screen.findByPlaceholderText(/Например/), { target: { value: "Python или Java" } });
    fireEvent.click(screen.getByRole("button", { name: /Дальше/ }));
    expect(await screen.findByRole("heading", { name: "Как будет выглядеть?" })).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /Сравнение/ }));
    fireEvent.click(screen.getByRole("button", { name: /Дальше/ }));
    expect(await screen.findByRole("heading", { name: "Кто озвучит?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: /Без голоса/ }));
    fireEvent.click(screen.getByRole("button", { name: /Дальше/ }));
    expect(await screen.findByRole("heading", { name: "Всё готово к запуску" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Создать ролик/ }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(created[0]).toMatchObject({ theme: "Python или Java", count: 1, template_id: "compare", voice: "none", auto_render: true });
  });

  it("ошибка ядра при создании видна пользователю", async () => {
    core.on("POST /api/series", fail(502, "Модель не ответила"));
    open("create");
    fireEvent.change(await screen.findByPlaceholderText(/Например/), {
      target: { value: "Тема" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Создать сразу" }));
    expect(await screen.findByText("Модель не ответила")).toBeTruthy();
  });
});

describe("Настройки", () => {
  it("сохраняет выбранного провайдера модели", async () => {
    const base = fix<Settings>("GET /api/settings");
    core.on("PUT /api/settings", (c) => ({
      ...base,
      llm: { ...base.llm, ...(c.body as { llm: object }).llm },
    }));
    core.on("GET /api/llm/models", { models: ["qwen2.5:7b"] });
    open("settings");
    await screen.findByRole("heading", { name: "Настройки" });
    fireEvent.click(screen.getByRole("radio", { name: /Другой сервис/ }));
    fireEvent.change(screen.getByPlaceholderText("sk-…"), {
      target: { value: "sk-test" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Сохранить" })[0]); // первая — у модели сценариев
    expect(await screen.findByText("Сохранено")).toBeTruthy();
    const put = core.sent("PUT /api/settings")[0].body as {
      llm: Record<string, unknown>;
    };
    expect(put.llm).toMatchObject({
      provider: "openai-compatible",
      api_key: "sk-test",
    });
    healthy();
  });

  it("проверка подключения показывает ответ ядра", async () => {
    core.on("GET /api/llm/models", { models: [] });
    core.on("POST /api/settings/test", {
      ok: false,
      message: "Ollama не запущена",
    });
    open("settings");
    fireEvent.click(
      await screen.findByRole("button", { name: "Проверить подключение" }),
    );
    expect(await screen.findByText("Ollama не запущена")).toBeTruthy();
  });
});

describe("Голоса", () => {
  it("фильтрует по языку и скачивает голос", async () => {
    core.on("POST /api/voices/en_US-joe-medium/download", {
      status: "downloading",
      progress: 0,
    });
    open("voices");
    await screen.findByRole("heading", { name: "Голоса" });
    const total = fix<{ catalog: unknown[] }>("GET /api/voices").catalog.length;
    const lang = screen.getByLabelText("Язык голоса");
    expect((lang as HTMLSelectElement).value).toBe("ru");
    fireEvent.change(lang, { target: { value: "en" } });
    expect(screen.getByText(`3 из ${total}`)).toBeTruthy();
    const joe = screen
      .getByText(/Joe/)
      .closest(".voice-card, .card, li, div") as HTMLElement;
    fireEvent.click(
      within(joe.parentElement as HTMLElement).getAllByRole("button", {
        name: /Скачать/,
      })[0],
    );
    await waitFor(() =>
      expect(
        core.sent("POST /api/voices/en_US-joe-medium/download"),
      ).toHaveLength(1),
    );
    healthy();
  });
});

describe("Сценарий ролика", () => {
  it("открывает сценарий, сохраняет правку и ставит рендер", async () => {
    const p1 = fix<Record<string, unknown>>("GET /api/projects/p1");
    core.on("PUT /api/projects/p1", (c) => ({ ...p1, ...(c.body as object) }));
    core.on("POST /api/projects/p1/render", {
      ...fix<object[]>("GET /api/jobs")[0],
      id: "j1",
      project_id: "p1",
      status: "queued",
    });
    open("script/p1");
    const title = await screen.findByDisplayValue("Три факта о сне");
    fireEvent.change(title, { target: { value: "Три факта о сне взрослых" } });
    expect(await screen.findByText("Изменено")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: /Рендер MP4/ })[0]);
    await waitFor(() =>
      expect(core.sent("POST /api/projects/p1/render")).toHaveLength(1),
    );
    const put = core.sent("PUT /api/projects/p1");
    expect(put.length).toBeGreaterThan(0);
    expect(JSON.stringify(put[put.length - 1].body)).toContain(
      "Три факта о сне взрослых",
    );
    healthy();
  });
});

describe("Монтаж", () => {
  it("открывает студию, панели и экспорт", async () => {
    core.on("POST /api/projects/p1/render", {
      id: "j1",
      project_id: "p1",
      status: "queued",
      progress: 0,
    });
    core.on("POST /api/hook/check", fix("GET /api/projects/p1/hook"));
    open("editor/p1");
    const tabs = await screen.findByRole("tablist", { name: "Панели" });
    fireEvent.click(within(tabs).getByRole("tab", { name: /Хук/ }));
    expect(await screen.findByText("Хук первых 3 секунд")).toBeTruthy();
    await waitFor(() =>
      expect(core.sent("POST /api/hook/check").length).toBeGreaterThan(0),
    );
    fireEvent.click(screen.getByRole("button", { name: /Экспорт/ }));
    const dlg = await screen.findByRole("dialog", { name: "Экспорт" });
    fireEvent.click(within(dlg).getByRole("button", { name: /Собрать видео/ }));
    await waitFor(() =>
      expect(
        core.calls.some(
          (c) =>
            c.path === "/api/projects/p1/render" && c.query.includes("full"),
        ),
      ).toBe(true),
    );
    healthy();
  });

  it("переводит ролик прямо из монтажа и возвращает к сериям", async () => {
    const sent: unknown[] = [];
    core.on("POST /api/projects/p1/translate", (c) => {
      sent.push(c.body);
      return { ...fix<object>("GET /api/projects/p1"), id: "p3" };
    });
    open("editor/p1");
    await screen.findByRole("tablist", { name: "Панели" });
    fireEvent.click(screen.getByRole("button", { name: /^Перевести$/ }));
    const dlg = await screen.findByRole("dialog");
    fireEvent.change(within(dlg).getByLabelText("Язык перевода"), {
      target: { value: "de" },
    });
    fireEvent.click(within(dlg).getByRole("button", { name: "Перевести" }));
    await waitFor(() => expect(sent).toEqual([{ lang: "de" }]));
    expect(await screen.findByRole("heading", { name: "Ролики" })).toBeTruthy();
    healthy();
  });
});
