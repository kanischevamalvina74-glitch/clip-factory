// Экран монтажа (макет E2): формат, шаблоны, ИИ-режиссёр, таймлайн, субтитры, стикеры, бит, музыка из интернета.
// Отдельный файл, чтобы не трогать общий api.ts.
import { CORE_URL } from "./api";
import type { Job, Project, ProjectAudio, Settings } from "./types";

export type FormatId = "talking" | "split" | "list" | "dialog" | "tutorial";
export type RoleId = "hook" | "problem" | "demo" | "twist" | "cta";

export interface CaptionStyle {
  enabled: boolean;
  style: "word" | "karaoke" | "two_lines" | "plate";
  case: "upper" | "title" | "lower";
  position: "auto" | "top" | "center" | "bottom" | "seam";
  font: "montserrat" | "montserrat_black" | "system";
  size: number;
  color: string;
  highlight: string;
  outline: number;
  shadow: boolean;
  animation: "pop" | "bounce" | "fade" | "none";
  keywords_auto: boolean;
  keywords: string[];
}

export interface Sticker {
  id: string;
  text: string;
  color: string;
  fg: string;
  start: number;
  end: number;
  x: number;
  y: number;
  rot: number;
}

export interface ProjectEdit {
  format: FormatId | null;
  template_id: string | null;
  captions: CaptionStyle;
  words: unknown[] | null;
  stickers: Sticker[];
  beat: { enabled: boolean; strength: number; unit: "half" | "beat" | "bar" };
  effects: { transition: "wipe" | "fade" | "cut"; progress_bar: boolean; beat_pulse: boolean; hook_punch?: boolean };
  character2_id: string | null;
  voice2_id: string | null;
  platform?: PlatformId | null;
  cover?: CoverSettings;
  broll?: BrollClip[];
  lang?: string;
  source_id?: string | null;
  motion?: ProjectMotion;
}

/** «Моушн»: анимированные титры, хук, концовка и переходы поверх ролика (движок на Node.js). */
export interface ProjectMotion {
  enabled: boolean;
  captions: "off" | "kinetic" | "highlight";
  hook_title: boolean;
  hook_text: string | null;
  end_card: boolean;
  cta_text: string | null;
  cta_sub: string | null;
  disclaimer: string;
  transitions: "off" | "swipe" | "flash";
}

export const DEFAULT_MOTION: ProjectMotion = {
  enabled: false,
  captions: "kinetic",
  hook_title: true,
  hook_text: null,
  end_card: true,
  cta_text: null,
  cta_sub: null,
  disclaimer: "Ася — цифровой персонаж",
  transitions: "swipe",
};

export type StockProvider = "pexels" | "pixabay";
export interface BrollClip {
  scene: number;
  file: string;
  provider: StockProvider;
  duration: number;
  start_s: number;
  dim: number;
  author: string;
  page_url: string;
}
export interface StockItem {
  provider: StockProvider;
  id: number;
  page_url: string;
  thumb: string;
  duration: number;
  width: number;
  height: number;
  author: string;
  download_url: string;
}
export interface BrollStatus {
  providers: { id: StockProvider; name: string; key_set: boolean; key_page: string }[];
}

export interface CoverSettings {
  title: string | null;
  t: number | null;
  style: "plate" | "outline" | "clean";
  position: "top" | "center" | "bottom";
}

export type PlatformId = "tiktok" | "reels" | "shorts" | "all";
/** Безопасная зона площадки: отступы интерфейса в пикселях кадра 1080×1920. */
export interface PlatformZone {
  id: PlatformId;
  label: string;
  top: number;
  bottom: number;
  left: number;
  right: number;
  note: string;
}

export interface TLWord {
  scene: number;
  text: string;
  start: number;
  end: number;
  key: boolean;
}

export interface TLScene {
  index: number;
  start: number;
  duration: number;
  role: RoleId;
  role_name: string;
  template: string;
  text: string;
}

export interface Timeline {
  total: number;
  estimated: boolean;
  scenes: TLScene[];
  words: TLWord[];
  words_custom: boolean;
  keywords_auto: string[];
  voice: { scene: number; start: number; end: number }[];
  music: null | {
    name: string;
    license?: string | null;
    attribution?: string | null;
    start_s: number;
    duration?: number | null;
    bpm?: number | null;
  };
  stickers: Sticker[];
  beats: { bpm: number | null; times: number[] };
  video: { full: number | null; preview: number | null; updated: number };
}

export interface EditorMeta {
  formats: { id: FormatId; name: string; short: string }[];
  roles: { id: RoleId; name: string }[];
  director: { id: string; label: string }[];
  stickers: { text: string; color: string; fg: string }[];
  templates: {
    id: string;
    name: string;
    short: string;
    category: string;
    category_name: string;
    format: FormatId | null;
    new: boolean;
    description?: string;
  }[];
  categories: Record<string, string>;
  platforms?: PlatformZone[];
}

export interface WebTrack {
  id: string;
  source: string;
  title: string;
  creator: string;
  license: string;
  license_name: string;
  license_url: string;
  page: string;
  audio_url: string;
  duration_s: number;
  attribution: string;
  genres: string[];
  personal_only: boolean;
}

export interface ExportInfo {
  title: string;
  description: string;
  attribution: string[];
  has_video: boolean;
  file: string;
}

export type StudioAudio = ProjectAudio & {
  music_license?: string | null;
  music_attribution?: string | null;
  music_page?: string | null;
};

export type StudioJob = Job & { kind?: "full" | "preview"; stage?: string | null; notice?: string | null };

export type StudioProject = Omit<Project, "audio" | "job"> & {
  audio?: StudioAudio;
  edit?: Partial<ProjectEdit>;
  job?: StudioJob | null;
  preview_job?: StudioJob | null;
  preview_mtime?: number | null;
  video_mtime?: number | null;
};

export type StudioSettings = Settings & { music_web?: { jamendo_client_id: string; allow_noncommercial: boolean } };

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, {
      ...init,
      headers: init?.body instanceof FormData ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Ядро не запущено: запустите core (python -m clipfactory)");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

const body = (b: unknown) => JSON.stringify(b);
const P = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export interface HookCheck {
  score: number;
  verdict: "сильный" | "средний" | "слабый";
  speech_s: number;
  phrase: string;
  tips: string[];
  good: string[];
}

export type HookVariant = HookCheck & {
  kind: "question" | "number" | "mistake" | "intrigue";
  kind_label: string;
  text: string;
  voiceover: string;
};

export interface SeriesExport {
  series: string;
  items: { n: number; id: string; title: string; ready: boolean; has_script: boolean }[];
  ready: number;
  total: number;
}

export const editorApi = {
  brollStatus: () => req<BrollStatus>("/api/broll/status"),
  brollKey: (provider: StockProvider, key: string) =>
    req<BrollStatus>("/api/broll/keys", { method: "PUT", body: body({ [provider]: key }) }),
  brollSearch: (q: string, provider: StockProvider, page = 1) =>
    req<{ items: StockItem[] }>(`/api/broll/search?q=${encodeURIComponent(q)}&provider=${provider}&page=${page}`),
  brollThumb: (url: string) => `${CORE_URL}/api/broll/thumb?url=${encodeURIComponent(url)}`,
  brollAdd: (id: string, scene: number, item: StockItem) =>
    req<StudioProject>(`${P(id)}/broll`, { method: "POST", body: body({ scene, item }) }),
  brollRemove: (id: string, scene: number) => req<StudioProject>(`${P(id)}/broll/${scene}`, { method: "DELETE" }),
  brollAuto: (id: string, provider: StockProvider) =>
    req<{ project: StudioProject; added: { scene: number }[]; missed: { scene: number; reason: string }[] }>(
      `${P(id)}/broll/auto`,
      { method: "POST", body: body({ provider }) },
    ),
  coverUrl: (id: string, scale: number, bust: string | number, download = false) =>
    `${CORE_URL}${P(id)}/cover.jpg?scale=${scale}&v=${encodeURIComponent(String(bust))}${download ? "&download=true" : ""}`,
  translateLangs: () =>
    req<{ langs: { id: string; name: string; voice: string }[]; voices: Record<string, boolean> }>("/api/translate/langs"),
  translateSeries: (sid: string, lang: string) =>
    req<{ id: string; voice_installed: boolean }>(`/api/series/${encodeURIComponent(sid)}/translate`, {
      method: "POST",
      body: body({ lang }),
    }),
  translateProject: (id: string, lang: string) =>
    req<StudioProject>(`${P(id)}/translate`, { method: "POST", body: body({ lang }) }),
  seriesExport: (sid: string) => req<SeriesExport>(`/api/series/${encodeURIComponent(sid)}/export`),
  seriesZipUrl: (sid: string) => `${CORE_URL}/api/series/${encodeURIComponent(sid)}/export.zip`,
  renderSeries: (sid: string, onlyMissing = true) =>
    req<{ queued: number; skipped: number; jobs: string[] }>(
      `/api/series/${encodeURIComponent(sid)}/render?only_missing=${onlyMissing}`,
      { method: "POST" },
    ),
  hookCheck: (text: string, voiceover: string, lang = "ru") =>
    req<HookCheck>("/api/hook/check", { method: "POST", body: body({ text, voiceover, lang }) }),
  hookSuggest: (id: string) => req<{ hooks: HookVariant[] }>(`${P(id)}/hook/suggest`, { method: "POST" }),
  meta: () => req<EditorMeta>("/api/editor/meta"),
  project: (id: string) => req<StudioProject>(P(id)),
  edit: (id: string) => req<ProjectEdit>(`${P(id)}/edit`),
  saveEdit: (id: string, patch: Partial<ProjectEdit>) =>
    req<StudioProject>(`${P(id)}/edit`, { method: "PUT", body: body(patch) }),
  timeline: (id: string) => req<Timeline>(`${P(id)}/timeline`),
  frameUrl: (id: string, t: number, scale: number, bust: string | number) =>
    `${CORE_URL}${P(id)}/frame.png?t=${t.toFixed(2)}&scale=${scale}&v=${bust}`,
  director: (id: string, action: string, extra = "") =>
    req<{ reply: string; project: StudioProject }>(`${P(id)}/director`, { method: "POST", body: body({ action, extra }) }),
  applyTemplate: (id: string, tid: string, rewrite = false) =>
    req<{ reply: string; project: StudioProject }>(`${P(id)}/template/${tid}?rewrite=${rewrite}`, { method: "POST" }),
  templatePreviewUrl: (tid: string) => `${CORE_URL}/api/edit-templates/${tid}/preview.png?scale=0.22`,
  saveWords: (id: string, words: TLWord[]) =>
    req<StudioProject>(`${P(id)}/words`, { method: "PUT", body: body({ words }) }),
  resetWords: (id: string) => req<StudioProject>(`${P(id)}/words`, { method: "DELETE" }),
  autoStickers: (id: string) => req<StudioProject>(`${P(id)}/stickers/auto`, { method: "POST" }),
  webSearch: (q: string, source: "openverse" | "jamendo") =>
    req<{ results: WebTrack[]; source: string; query: string }>(
      `/api/music/web/search?q=${encodeURIComponent(q)}&source=${source}`,
    ),
  webImport: (id: string, t: WebTrack) => req<StudioProject>(`${P(id)}/music/web`, { method: "POST", body: body(t) }),
  exportInfo: (id: string) => req<ExportInfo>(`${P(id)}/export`),
  render: (id: string, kind: "full" | "preview") => req<StudioJob>(`${P(id)}/render?kind=${kind}`, { method: "POST" }),
  videoUrl: (id: string, kind: "full" | "preview", bust: string | number) =>
    `${CORE_URL}${P(id)}/video?kind=${kind}&v=${bust}`,
  saveAudio: (id: string, audio: StudioAudio) => req<StudioProject>(P(id), { method: "PUT", body: body({ audio }) }),
  saveScript: (id: string, script: unknown) => req<StudioProject>(P(id), { method: "PUT", body: body({ script }) }),
};

export const ROLE_COLOR: Record<string, string> = {
  hook: "#E0A82E",
  problem: "#D0626B",
  demo: "#6E8BEF",
  twist: "#5BB48A",
  cta: "#A57BD6",
};

export function fmtTime(t: number): string {
  const s = Math.max(0, t);
  const m = Math.floor(s / 60);
  const sec = s - m * 60;
  return `${String(m).padStart(2, "0")}:${sec.toFixed(2).padStart(5, "0")}`;
}

// избранные треки «Из интернета» — локально в браузере
const FAV_KEY = "cf.music.favorites";
export function loadFavorites(): WebTrack[] {
  try {
    const v = JSON.parse(localStorage.getItem(FAV_KEY) || "[]");
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}
export function saveFavorites(list: WebTrack[]): void {
  try {
    localStorage.setItem(FAV_KEY, JSON.stringify(list.slice(0, 100)));
  } catch {
    /* хранилище недоступно */
  }
}
