import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverPanel } from "../pages/studio/CoverPanel";
import { SeriesBatch } from "../pages/Series";
import type { Project, Series } from "../types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Обложка", () => {
  it("меняет стиль, заголовок и берёт кадр плеера", () => {
    const onCover = vi.fn();
    render(
      <CoverPanel
        id="p1"
        cover={undefined}
        defaultTitle="Сон"
        t={4.256}
        bust="1"
        onCover={onCover}
      />,
    );
    const img = screen.getByAltText("Обложка ролика") as HTMLImageElement;
    expect(img.src).toContain("/api/projects/p1/cover.jpg?scale=0.3");
    fireEvent.click(screen.getByText("Обводка"));
    expect(onCover).toHaveBeenLastCalledWith({
      title: null,
      t: null,
      style: "outline",
      position: "center",
    });
    fireEvent.click(screen.getByText(/Взять кадр/));
    expect(onCover).toHaveBeenLastCalledWith(
      expect.objectContaining({ t: 4.26 }),
    );
    const input = screen.getByPlaceholderText("Сон");
    fireEvent.change(input, { target: { value: "  Своя  " } });
    fireEvent.blur(input);
    expect(onCover).toHaveBeenLastCalledWith(
      expect.objectContaining({ title: "Своя" }),
    );
    expect(
      (screen.getByText("Скачать JPG").closest("a") as HTMLAnchorElement).href,
    ).toContain("download=true");
  });
});

const proj = (
  id: string,
  has_video: boolean,
  status: Project["status"] = "draft",
) =>
  ({
    id,
    title: id,
    has_video,
    status,
    script: { title: id, scenes: [] },
  }) as unknown as Project;

describe("Пакетный экспорт серии", () => {
  it("рендер оставшихся и архив готовых", async () => {
    const f = vi.fn(
      async () =>
        new Response(JSON.stringify({ queued: 1, skipped: 1, jobs: ["j"] }), {
          status: 200,
        }),
    );
    vi.stubGlobal("fetch", f);
    const onDone = vi.fn();
    const s = {
      id: "s1",
      theme: "Сон",
      projects: [proj("a", true), proj("b", false), proj("c", false, "queued")],
    } as unknown as Series & {
      projects: Project[];
    };
    render(<SeriesBatch s={s} onDone={onDone} onError={() => undefined} />);
    const zip = screen
      .getByText("Скачать архив · 1 из 3")
      .closest("a") as HTMLAnchorElement;
    expect(zip.href).toContain("/api/series/s1/export.zip");
    fireEvent.click(screen.getByText("Отрендерить оставшиеся (1)"));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(f).toHaveBeenCalledWith(
      expect.stringContaining("/api/series/s1/render?only_missing=true"),
      expect.anything(),
    );
  });

  it("ничего не готово — нет архива, кнопка «все»", () => {
    const s = {
      id: "s1",
      theme: "Сон",
      projects: [proj("a", false), proj("b", false)],
    } as unknown as Series & { projects: Project[] };
    render(
      <SeriesBatch s={s} onDone={() => undefined} onError={() => undefined} />,
    );
    expect(screen.queryByText(/Скачать архив/)).toBeNull();
    expect(screen.getByText("Отрендерить все")).toBeTruthy();
  });
});
