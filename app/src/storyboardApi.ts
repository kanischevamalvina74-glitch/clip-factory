// Раскадровка («Вставить раскадровку») и «Скилы»: типы и запросы к ядру (core/clipfactory/storyboard/api.py).
import { CORE_URL } from "./api";
import type { Project } from "./types";

export type Camera = "auto" | "zoom_in" | "zoom_out" | "pan" | "static";

export const CAMERAS: Record<Camera, string> = {
  auto: "Авто",
  zoom_in: "Наезд / зум",
  zoom_out: "Отъезд",
  pan: "Панорама / таймлапс",
  static: "Статично",
};

export interface StoryRow {
  start: number;
  end: number;
  visual: string;
  action: string;
  voiceover: string; // пусто — сцена без голоса
  caption: string;
  camera: Camera;
}

export interface Storyboard {
  title: string;
  duration_s: number | null;
  character: string;
  rows: StoryRow[];
  cta: string;
  goal: string;
  disclaimer: string;
}

export interface RowTiming {
  speech_s: number;
  speed: number | null;
  status: "ok" | "faster" | "too_long" | "silent";
  message: string;
  window: number;
}

export interface StoryboardReport {
  storyboard: Storyboard;
  method: "rules" | "llm" | "edit";
  warnings: string[];
  timing: RowTiming[];
  text: string;
  total_s: number;
  character_match: { id: string; name: string } | null;
  raw?: string;
  skill_id?: string;
}

export interface Beat {
  name: string;
  duration_s: number;
  hint: string;
}

export interface Skill {
  id: string;
  name: string;
  description: string;
  goal: string[];
  beats: Beat[];
  tone: string[];
  caption_style: string;
  cta_patterns: string[];
  example: string;
  template_id: string | null;
  builtin: boolean;
  length_s?: number;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, {
      ...init,
      headers: { "Content-Type": "application/json" },
    });
  } catch {
    throw new Error("Ядро не запущено: запустите core (python -m clipfactory)");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = (await r.json()) as { detail?: unknown };
      msg =
        typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

const post = <T>(path: string, body: unknown) =>
  req<T>(path, { method: "POST", body: JSON.stringify(body) });

export const storyboardApi = {
  parse: (text: string, llm = true) =>
    post<StoryboardReport>("/api/storyboard/parse", { text, llm }),
  check: (storyboard: Storyboard) =>
    post<StoryboardReport>("/api/storyboard/check", { storyboard }),
  create: (b: {
    storyboard: Storyboard;
    character_id?: string | null;
    live: boolean;
    engine: "sd15" | "flux2_klein";
    skill_id?: string | null;
    render?: boolean;
  }) => post<Project & { warnings: string[] }>("/api/storyboard/create", b),
  skills: () =>
    req<{ skills: Skill[]; templates: { id: string; name: string }[] }>(
      "/api/skills",
    ),
  createSkill: (s: Skill) => post<Skill>("/api/skills", s),
  saveSkill: (s: Skill) =>
    req<Skill>(`/api/skills/${s.id}`, {
      method: "PUT",
      body: JSON.stringify(s),
    }),
  deleteSkill: (id: string) =>
    req<{ ok: boolean }>(`/api/skills/${id}`, { method: "DELETE" }),
  duplicateSkill: (id: string) =>
    post<Skill>(`/api/skills/${id}/duplicate`, {}),
  generate: (
    id: string,
    b: { topic: string; character?: string; length_s?: number },
  ) => post<StoryboardReport>(`/api/skills/${id}/generate`, b),
  skillFromStoryboard: (name: string, storyboard: Storyboard) =>
    post<Skill>("/api/skills/from-storyboard", { name, storyboard }),
};
