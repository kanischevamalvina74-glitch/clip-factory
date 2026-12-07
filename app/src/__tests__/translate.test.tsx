import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VoicePicker } from "../audio";
import { SeriesTranslate } from "../pages/Series";
import { TranslateDialog } from "../pages/TranslateDialog";
import type { Project, Series } from "../types";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const s = {
  id: "s1",
  theme: "Сон",
  projects: [{ id: "a", title: "a", script: { title: "a", scenes: [] } }],
} as unknown as Series & { projects: Project[] };

describe("Перевод серии", () => {
  it("выбор языка и подсказка про голос", async () => {
    const calls: [string, RequestInit | undefined][] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push([url, init]);
        const data = url.includes("/api/translate/langs")
          ? {
              langs: [
                { id: "en", name: "Английский", voice: "en_US-joe-medium" },
                { id: "de", name: "Немецкий", voice: "de_DE-thorsten-medium" },
              ],
              voices: { en: false, de: false },
            }
          : { id: "s2", voice_installed: false };
        return new Response(JSON.stringify(data), { status: 200 });
      }),
    );
    const onDone = vi.fn();
    render(<SeriesTranslate s={s} onDone={onDone} onError={() => undefined} />);
    fireEvent.change(await screen.findByLabelText("Язык перевода"), {
      target: { value: "de" },
    });
    fireEvent.click(screen.getByText("Перевести"));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    const [url, init] = calls[calls.length - 1];
    expect(url).toContain("/api/series/s1/translate");
    expect(JSON.parse(String(init?.body))).toEqual({ lang: "de" });
    await screen.findByText(/скачайте голос языка «Немецкий»/);
  });

  it("серия без сценариев — перевода нет", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({
              langs: [{ id: "en", name: "Английский", voice: "x" }],
              voices: {},
            }),
          ),
      ),
    );
    const empty = {
      ...s,
      projects: [{ id: "b", title: "b", script: null }],
    } as unknown as Series & { projects: Project[] };
    const { container } = render(
      <SeriesTranslate
        s={empty}
        onDone={() => undefined}
        onError={() => undefined}
      />,
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(container.textContent).toBe("");
  });
});

describe("Голоса по языку ролика", () => {
  const voice = (id: string, name: string, lang?: string) => ({
    id,
    name,
    gender: "мужской",
    gender_verified: false,
    size_bytes: 1,
    license: "",
    note: "",
    lang,
    installed: true,
    download: { status: "idle" },
  });
  const stub = () =>
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const data = url.includes("/api/voices")
          ? {
              engine: "piper",
              engines: [],
              default_voice: "",
              default_speed: 1,
              custom_model: "",
              catalog: [
                voice("ru_RU-denis-medium", "Денис"),
                voice("en_US-joe-medium", "Joe (английский)", "en"),
              ],
            }
          : url.includes("/api/myvoice")
            ? { model_installed: false, profiles: [] }
            : {
                langs: [
                  { id: "en", name: "Английский", voice: "en_US-joe-medium" },
                ],
                voices: { en: false },
              };
        return new Response(JSON.stringify(data), { status: 200 });
      }),
    );

  it("свои голоса первыми, чужой язык — отдельно и с предупреждением", async () => {
    stub();
    const p = {
      id: "p1",
      title: "x",
      script: null,
      state: "draft",
      status: "draft",
      progress: 0,
      has_video: false,
      updated: 0,
      edit: { lang: "en" },
      audio: { voice_id: "ru_RU-denis-medium" },
    } as unknown as Project;
    render(<VoicePicker project={p} onProject={() => undefined} />);
    await screen.findByText(/Joe \(английский\)/);
    const group = document.querySelector("optgroup") as HTMLOptGroupElement;
    expect(group.label).toBe("Другие языки");
    expect(group.textContent).toContain("Денис");
    await screen.findByText(/Ролик на языке «Английский», а голос — «Русский»/);
  });

  it("диалог перевода ролика", async () => {
    stub();
    const onDone = vi.fn();
    render(
      <TranslateDialog
        id="p1"
        title="Сон"
        onDone={onDone}
        onClose={() => undefined}
      />,
    );
    await screen.findByText(/Голос этого языка ещё не скачан/);
    fireEvent.click(screen.getByRole("button", { name: "Перевести" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });
});
