import { describe, expect, it } from "vitest";
import { fmtSlider, type SliderDef } from "../charTypes";
import { modelBadge, modelName } from "../lib/modelLabel";
import type { Settings } from "../types";
import type { StudioProject } from "../editorApi";
import { clamp, normEdit, round2, sameJSON, speechOf, voiceLabel, wave } from "../pages/studio/shared";
import { badgeGen, capital, mainColor, shortName } from "../pages/character/shared";
import type { CharacterV2 } from "../charTypes";

const sl = (p: Partial<SliderDef>): SliderDef => ({ id: "s", label: "s", min: -100, max: 100, default: 0, unit: "", fmt: "", ...p });

describe("fmtSlider", () => {
  it("сторона: центр, слева, справа", () => {
    expect(fmtSlider(sl({ fmt: "side" }), 10)).toBe("центр");
    expect(fmtSlider(sl({ fmt: "side" }), -40)).toBe("слева");
    expect(fmtSlider(sl({ fmt: "side" }), 40)).toBe("справа");
  });
  it("градусы со знаком, проценты, числа", () => {
    expect(fmtSlider(sl({ unit: "°" }), 12.4)).toBe("+12°");
    expect(fmtSlider(sl({ unit: "°" }), -5)).toBe("-5°");
    expect(fmtSlider(sl({ unit: "%" }), 33.6)).toBe("34%");
    expect(fmtSlider(sl({}), 7)).toBe("7");
  });
});

describe("подпись модели", () => {
  const s = (provider: string) =>
    ({ llm: { provider, ollama_model: "qwen3:8b", api_model: "gpt-x" } }) as unknown as Settings;
  it("ollama и api", () => {
    expect(modelBadge(s("ollama"))).toBe("Ollama · локально");
    expect(modelName(s("ollama"))).toBe("qwen3:8b");
    expect(modelBadge(s("openai"))).toBe("API");
    expect(modelName(s("openai"))).toBe("gpt-x");
  });
  it("без настроек", () => {
    expect(modelBadge(null)).toBe("—");
    expect(modelName(null)).toBe("");
  });
});

describe("Монтаж: помощники", () => {
  it("clamp, round2, sameJSON", () => {
    expect(clamp(5, 0, 3)).toBe(3);
    expect(clamp(-1, 0, 3)).toBe(0);
    expect(round2(1.23456)).toBe(1.23);
    expect(sameJSON({ a: [1] }, { a: [1] })).toBe(true);
    expect(sameJSON({ a: 1 }, { a: 2 })).toBe(false);
  });

  it("speechOf: озвучка важнее текста, иначе текст и пункты", () => {
    expect(speechOf({ voiceover: " Привет ", text: "x" } as never)).toBe("Привет");
    expect(speechOf({ voiceover: "", text: "Три шага", items: ["раз", "два"] } as never)).toBe("Три шага раз два");
  });

  it("normEdit: значения по умолчанию", () => {
    const e = normEdit(undefined);
    expect(e.format).toBeNull();
    expect(e.captions.enabled).toBe(true);
    expect(e.captions.position).toBe("auto");
    expect(e.stickers).toEqual([]);
    expect(e.beat).toEqual({ enabled: false, strength: 0.6, unit: "beat" });
    expect(e.effects.transition).toBe("wipe");
  });

  it("normEdit: частичная правка не теряет остальное", () => {
    const e = normEdit({ captions: { color: "#000000" } as never, beat: { enabled: true } as never });
    expect(e.captions.color).toBe("#000000");
    expect(e.captions.highlight).toBe("#FFD43B");
    expect(e.beat).toEqual({ enabled: true, strength: 0.6, unit: "beat" });
  });

  it("voiceLabel", () => {
    const p = (voice_id?: string) => ({ audio: voice_id === undefined ? undefined : { voice_id } }) as unknown as StudioProject;
    expect(voiceLabel(p("recorded"))).toBe("Своя запись");
    expect(voiceLabel(p(undefined))).toBe("Голос по умолчанию");
    expect(voiceLabel(p("custom"))).toBe("Голос по умолчанию");
    expect(voiceLabel(p("ruslan"))).toBe("Голос: ruslan");
  });

  it("wave детерминирована и в пределах 0..1", () => {
    const a = wave(3, 50);
    expect(a).toEqual(wave(3, 50));
    expect(a).toHaveLength(50);
    expect(Math.min(...a)).toBeGreaterThanOrEqual(0.25);
    expect(Math.max(...a)).toBeLessThanOrEqual(1);
  });
});

describe("Персонаж: помощники", () => {
  it("shortName, capital, badgeGen", () => {
    expect(shortName("Волосы и чёлка")).toBe("Волосы");
    expect(shortName("Очки / маска")).toBe("Очки");
    expect(capital("лиса")).toBe("Лиса");
    expect(badgeGen("животное")).toBe("животного");
    expect(badgeGen("человек")).toBe("человек");
  });
  it("mainColor: первая окрашенная часть по приоритету, иначе серый", () => {
    const ch = (parts: Record<string, { color?: string }>) => ({ parts }) as unknown as CharacterV2;
    expect(mainColor(ch({ skin: { color: "#111111" }, fur: { color: "#ff8800" } }))).toBe("#ff8800");
    expect(mainColor(ch({ skin: { color: "#111111" } }))).toBe("#111111");
    expect(mainColor(ch({}))).toBe("#888888");
  });
});
