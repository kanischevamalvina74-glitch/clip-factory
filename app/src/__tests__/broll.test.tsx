import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BrollPanel, sceneQuery } from "../pages/studio/BrollPanel";
import type { BrollClip } from "../editorApi";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const status = (pexels: boolean) => ({
  providers: [
    {
      id: "pexels",
      name: "Pexels",
      key_set: pexels,
      key_page: "https://www.pexels.com/api/",
    },
    {
      id: "pixabay",
      name: "Pixabay",
      key_set: false,
      key_page: "https://pixabay.com/api/docs/",
    },
  ],
});
const item = {
  provider: "pexels",
  id: 11,
  page_url: "",
  thumb: "https://images.pexels.com/a.jpg",
  duration: 8,
  width: 1080,
  height: 1920,
  author: "Аня",
  download_url: "https://videos.pexels.com/a.mp4",
};

function api(routes: Record<string, unknown>, calls: string[]) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    const k = Object.keys(routes).find((r) => url.includes(r));
    return new Response(JSON.stringify(k ? routes[k] : {}), { status: 200 });
  });
}

const props = (over: Partial<Parameters<typeof BrollPanel>[0]> = {}) => ({
  id: "p1",
  scene: 0,
  sceneText: "Почему кофе бодрит утром",
  scenes: 3,
  clips: [] as BrollClip[],
  beforeChange: async () => undefined,
  onServer: vi.fn(),
  onClips: vi.fn(),
  ...over,
});

describe("Видеовставки", () => {
  it("запрос из текста сцены", () => {
    expect(sceneQuery("Почему ты не высыпаешься за 8 часов?")).toBe(
      "высыпаешься часов",
    );
  });

  it("без ключа просит ключ и сохраняет его", async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      api(
        { "/api/broll/status": status(false), "/api/broll/keys": status(true) },
        calls,
      ),
    );
    render(<BrollPanel {...props()} />);
    const input = await screen.findByLabelText("Ключ Pexels");
    fireEvent.change(input, { target: { value: "abc" } });
    fireEvent.click(screen.getByText("Сохранить"));
    await screen.findByText("Найти");
    expect(calls).toContain("PUT http://127.0.0.1:8790/api/broll/keys");
  });

  it("поиск, выбор ролика и автоподбор", async () => {
    const calls: string[] = [];
    const project = { id: "p1", edit: {} };
    vi.stubGlobal(
      "fetch",
      api(
        {
          "/api/broll/status": status(true),
          "/api/broll/search": { items: [item] },
          "/broll/auto": {
            project,
            added: [{ scene: 1 }],
            missed: [{ scene: 2, reason: "нет" }],
          },
          "/api/projects/p1/broll": project,
        },
        calls,
      ),
    );
    const p = props();
    render(<BrollPanel {...p} />);
    expect(
      (await screen.findByLabelText("Что искать")) as HTMLInputElement,
    ).toHaveProperty("value", "кофе бодрит утром");
    fireEvent.click(screen.getByText("Найти"));
    const btn = await screen.findByLabelText("Вставить ролик 11");
    expect((btn.querySelector("img") as HTMLImageElement).src).toContain(
      "/api/broll/thumb?url=",
    );
    fireEvent.click(btn);
    await waitFor(() => expect(p.onServer).toHaveBeenCalledWith(project));
    fireEvent.click(screen.getByText("Подобрать для всех сцен"));
    await screen.findByText("Подобрано для сцен: 2. Не нашлось: 3");
  });

  it("настройки вставки сцены", async () => {
    vi.stubGlobal("fetch", api({ "/api/broll/status": status(true) }, []));
    const clip: BrollClip = {
      scene: 0,
      file: "pexels-11.mp4",
      provider: "pexels",
      duration: 8,
      start_s: 0,
      dim: 0.45,
      author: "Аня",
      page_url: "",
    };
    const p = props({ clips: [clip] });
    render(<BrollPanel {...p} />);
    await screen.findByText("Вставка: Pexels · Аня · 8 с");
    fireEvent.change(screen.getByLabelText("Затемнение"), {
      target: { value: "0.6" },
    });
    expect(p.onClips).toHaveBeenCalledWith([{ ...clip, dim: 0.6 }]);
  });
});
