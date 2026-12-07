import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PlatformZone, Sticker } from "../editorApi";
import {
  PlatformPanel,
  SafeOverlay,
  moveInside,
  stickerInside,
} from "../pages/studio/safezones";

const TT: PlatformZone = {
  id: "tiktok",
  label: "TikTok",
  top: 160,
  bottom: 480,
  left: 60,
  right: 150,
  note: "Справа кнопки.",
};
const ALL: PlatformZone = {
  id: "all",
  label: "Все сразу",
  top: 220,
  bottom: 480,
  left: 60,
  right: 150,
  note: "",
};
const st = (text: string, x: number, y: number): Sticker => ({
  id: text,
  text,
  color: "#FFD43B",
  fg: "#111",
  start: 0,
  end: 2,
  x,
  y,
  rot: 0,
});

afterEach(cleanup);

describe("Безопасные зоны", () => {
  it("стикер у правого края сдвигается внутрь", () => {
    const s = st("СКИДКА", 0.95, 0.9);
    expect(stickerInside(TT, s)).toBe(false);
    const m = moveInside(TT, s);
    expect(stickerInside(TT, m)).toBe(true);
    expect(stickerInside(TT, st("ОК", 0.5, 0.5))).toBe(true);
  });

  it("панель показывает проблемы и сдвигает все стикеры", () => {
    const onStickers = vi.fn();
    const onChange = vi.fn();
    const stickers = [st("ЖМИ", 0.97, 0.5), st("ОК", 0.5, 0.5)];
    render(
      <PlatformPanel
        zones={[TT, ALL]}
        value="tiktok"
        show
        stickers={stickers}
        captionsBottom
        onChange={onChange}
        onShow={() => undefined}
        onStickers={onStickers}
      />,
    );
    expect(screen.getByText(/«ЖМИ» заходит под интерфейс/)).toBeTruthy();
    expect(screen.getByText(/подняты над нижней панелью/)).toBeTruthy();
    fireEvent.click(screen.getByText("Сдвинуть внутрь"));
    const moved = onStickers.mock.calls[0][0] as Sticker[];
    expect(moved.every((s) => stickerInside(TT, s))).toBe(true);
    expect(moved[1]).toEqual(stickers[1]);
    fireEvent.click(screen.getByText("Нет"));
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it("без площадки — только выбор", () => {
    render(
      <PlatformPanel
        zones={[TT]}
        value={null}
        show
        stickers={[st("ЖМИ", 0.97, 0.5)]}
        captionsBottom={false}
        onChange={() => undefined}
        onShow={() => undefined}
        onStickers={() => undefined}
      />,
    );
    expect(screen.queryByText(/заходит под интерфейс/)).toBeNull();
  });

  it("полосы интерфейса в плеере", () => {
    render(<SafeOverlay zone={TT} />);
    expect(screen.getByLabelText("Интерфейс TikTok")).toBeTruthy();
  });
});
