import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { editorApi, fmtTime, loadFavorites, saveFavorites, type WebTrack } from "../editorApi";
import { CORE_URL, api } from "../api";

describe("fmtTime", () => {
  it("форматирует минуты и секунды с сотыми", () => {
    expect(fmtTime(0)).toBe("00:00.00");
    expect(fmtTime(5.5)).toBe("00:05.50");
    expect(fmtTime(75.25)).toBe("01:15.25");
  });
  it("отрицательное время даёт ноль", () => {
    expect(fmtTime(-3)).toBe("00:00.00");
  });
});

describe("избранные треки", () => {
  beforeEach(() => localStorage.clear());
  const track = (i: number) => ({ id: String(i), title: `t${i}` }) as unknown as WebTrack;

  it("пусто, если ничего не сохранено", () => {
    expect(loadFavorites()).toEqual([]);
  });
  it("сохраняет и читает обратно", () => {
    saveFavorites([track(1), track(2)]);
    expect(loadFavorites().map((t) => (t as unknown as { id: string }).id)).toEqual(["1", "2"]);
  });
  it("хранит не больше 100", () => {
    saveFavorites(Array.from({ length: 150 }, (_, i) => track(i)));
    expect(loadFavorites()).toHaveLength(100);
  });
  it("битые данные не роняют экран", () => {
    localStorage.setItem("cf.music.favorites", "{не json");
    expect(loadFavorites()).toEqual([]);
    localStorage.setItem("cf.music.favorites", '{"a":1}');
    expect(loadFavorites()).toEqual([]);
  });
});

describe("запросы к ядру", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  const ok = (data: unknown) => ({ ok: true, status: 200, json: async () => data });

  it("saveEdit шлёт PUT с JSON и экранирует id", async () => {
    fetchMock.mockResolvedValue(ok({ id: "a b" }));
    await editorApi.saveEdit("a b", { format: "split" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${CORE_URL}/api/projects/a%20b/edit`);
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body)).toEqual({ format: "split" });
    expect(init.headers["Content-Type"]).toBe("application/json");
  });

  it("ошибка ядра показывает detail", async () => {
    fetchMock.mockResolvedValue({ ok: false, status: 422, json: async () => ({ detail: "Нет озвучки" }) });
    await expect(editorApi.project("x")).rejects.toThrow("Нет озвучки");
  });

  it("ошибка без тела показывает код", async () => {
    fetchMock.mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => {
        throw new Error("no body");
      },
    });
    await expect(api.health()).rejects.toThrow("500");
  });

  it("ядро не запущено: понятное сообщение", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.health()).rejects.toThrow(/Ядро не запущено/);
  });

  it("адреса кадра и видео без запроса", () => {
    expect(editorApi.frameUrl("p", 1.234, 0.5, 7)).toBe(`${CORE_URL}/api/projects/p/frame.png?t=1.23&scale=0.5&v=7`);
    expect(editorApi.videoUrl("p", "preview", "z")).toBe(`${CORE_URL}/api/projects/p/video?kind=preview&v=z`);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
