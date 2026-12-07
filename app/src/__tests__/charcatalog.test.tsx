/**
 * Инспектор части: быстрые цвета из палитры каталога (кожа, волосы, глаза).
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PartPanel } from "../pages/character/PartPanel";
import type { CharacterV2, PartDef, PartState } from "../charTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const def: PartDef = {
  id: "hair",
  name: "Причёска",
  group: "head",
  icon: "hair",
  shapes: { braids: "Косички", afro: "Афро" },
  sliders: [],
  colors: [
    { key: "color", label: "Цвет", palette: "hair" },
    { key: "color2", label: "Кончики", palette: "hair" },
  ],
  patterns: {},
  anim: [],
  badge: null,
  optional: false,
  gradient: true,
};
const part: PartState = {
  shape: "braids",
  on: true,
  color: "#1f1a1c",
  color2: null,
  pattern: "solid",
  grad: false,
  grad_at: 60,
  p: {},
  anim: {},
};

describe("Палитры в инспекторе", () => {
  it("быстрый цвет из палитры меняет цвет части", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ part: "hair", thumbs: {} }), {
            status: 200,
          }),
      ),
    );
    const onChange = vi.fn();
    render(
      <PartPanel
        def={def}
        badge={null}
        part={part}
        ch={{ parts: { hair: part } } as unknown as CharacterV2}
        speciesName="Человек"
        palettes={{ hair: ["#1f1a1c", "#f2a7c3"], skin: ["#f6d7c3"] }}
        onChange={onChange}
        onReset={() => undefined}
      />,
    );
    const group = screen.getByRole("group", { name: "Палитра: Цвет" });
    expect(group.querySelectorAll("button")).toHaveLength(2);
    expect(
      screen.getByRole("group", { name: "Палитра: Кончики" }),
    ).toBeTruthy();
    expect(screen.getByLabelText("Цвет #1F1A1C").className).toContain("on");
    fireEvent.click(screen.getByLabelText("Цвет #F2A7C3"));
    expect(onChange).toHaveBeenCalledWith({ color: "#f2a7c3" });
    fireEvent.click(screen.getByLabelText("Кончики #1F1A1C"));
    expect(onChange).toHaveBeenCalledWith({ color2: "#1f1a1c" });
  });

  it("без палитры — только выбор цвета", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(JSON.stringify({ part: "hair", thumbs: {} }), {
            status: 200,
          }),
      ),
    );
    render(
      <PartPanel
        def={{ ...def, colors: [{ key: "color", label: "Цвет" }] }}
        badge={null}
        part={part}
        ch={{ parts: { hair: part } } as unknown as CharacterV2}
        speciesName="Человек"
        onChange={() => undefined}
        onReset={() => undefined}
      />,
    );
    expect(screen.queryByRole("group", { name: /Палитра/ })).toBeNull();
  });
});
