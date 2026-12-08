// «Моушн»: статус движков (HyperFrames / Remotion), пример на 3 секунды, «Пресеты моушна».
import { CORE_URL } from "./api";
import type { MotionEngine } from "./types";

export interface MotionEngineStatus {
  id: "hyperframes" | "remotion";
  package: boolean;
  browser: boolean;
  browser_path: string | null;
  node: string | null;
  node_required: string;
  ready: boolean;
  reason: string | null;
  version: string;
  license: string;
}

export interface MotionTemplate {
  id: string;
  kind: "captions" | "title" | "cta" | "transition";
  name: string;
  short: string;
}

export interface MotionTestState {
  status: "idle" | "running" | "done" | "error";
  progress: number;
  error: string | null;
  engine: string | null;
  seconds: number | null;
}

export interface MotionStatus {
  engine: MotionEngine;
  engines: MotionEngineStatus[];
  ready: boolean;
  reason: string | null;
  node: string | null;
  licenses: Record<string, { name: string; license: string; url: string; note: string }>;
  templates: MotionTemplate[];
  test: MotionTestState;
}

/** «Пресет моушна»: сторонний набор приёмов без лицензии — только на компьютер пользователя. */
export interface MotionPreset {
  id: string;
  name: string;
  repo: string;
  license: null;
  notice: string;
  downloaded: boolean;
  fetched_at: number | null;
  path: string | null;
}

/** Текст о лицензии Remotion — показывается везде, где можно выбрать Remotion. */
export const REMOTION_NOTE =
  "Remotion: бесплатно для частных лиц и компаний до 3 человек; для коммерческого использования большей компанией нужна лицензия компании.";

export const ENGINE_LABEL: Record<MotionEngine, string> = {
  hyperframes: "HyperFrames",
  remotion: "Remotion",
  off: "Выключен",
};

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, { ...init, headers: { "Content-Type": "application/json", ...init?.headers } });
  } catch {
    throw new Error("Ядро не запущено");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = (await r.json()) as { detail?: unknown };
      if (typeof j.detail === "string") msg = j.detail;
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

export const motionApi = {
  status: (refresh = false) => req<MotionStatus>("/api/motion" + (refresh ? "?refresh=true" : "")),
  startTest: () => req<MotionTestState>("/api/motion/test", { method: "POST" }),
  testState: () => req<MotionTestState>("/api/motion/test"),
  testVideoUrl: (bust: number | string) => `${CORE_URL}/api/motion/test/video?t=${bust}`,
  presets: () => req<{ notice: string; items: MotionPreset[] }>("/api/motion/presets"),
  fetchPreset: (id: string) =>
    req<MotionPreset>(`/api/motion/presets/${id}`, { method: "POST", body: JSON.stringify({ consent: true }) }),
  removePreset: (id: string) => req<{ items: MotionPreset[] }>(`/api/motion/presets/${id}`, { method: "DELETE" }),
};
