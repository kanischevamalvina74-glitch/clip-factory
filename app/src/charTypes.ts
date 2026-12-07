/* Типы и иконки редактора персонажей v2 (каталог приходит с сервера: /api/character/v2). */
import type { Character, CharStyle } from "./types";

export const ICONS: Record<string, string> = {
  "play":"<path d=\"M7 4.5v15l12-7.5z\"/>",
  "pause":"<path d=\"M8 5v14M16 5v14\"/>",
  "trash":"<path d=\"M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13\"/>",
  "undo":"<path d=\"M9 14L4 9l5-5\"/><path d=\"M4 9h10a6 6 0 010 12h-3\"/>",
  "redo":"<path d=\"M15 14l5-5-5-5\"/><path d=\"M20 9H10a6 6 0 000 12h3\"/>",
  "zin":"<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"M21 21l-5-5M8 11h6M11 8v6\"/>",
  "zout":"<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"M21 21l-5-5M8 11h6\"/>",
  "user":"<circle cx=\"12\" cy=\"8\" r=\"4\"/><path d=\"M4 21a8 8 0 0116 0\"/>",
  "smile":"<circle cx=\"12\" cy=\"12\" r=\"9\"/><path d=\"M8 14s1.5 2 4 2 4-2 4-2M9 9.5h.01M15 9.5h.01\"/>",
  "eye":"<path d=\"M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>",
  "lock":"<rect x=\"5\" y=\"11\" width=\"14\" height=\"10\" rx=\"2\"/><path d=\"M8 11V7a4 4 0 018 0v4\"/>",
  "search":"<circle cx=\"11\" cy=\"11\" r=\"7\"/><path d=\"M20 20l-4-4\"/>",
  "cd":"<path d=\"M6 9l6 6 6-6\"/>",
  "plus":"<path d=\"M12 5v14M5 12h14\"/>",
  "x":"<path d=\"M6 6l12 12M18 6L6 18\"/>",
  "check":"<path d=\"M5 12l5 5 9-10\"/>",
  "film":"<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M7 3v18M17 3v18M3 8h4M3 16h4M17 8h4M17 16h4\"/>",
  "layers":"<path d=\"M12 3l9 5-9 5-9-5z\"/><path d=\"M3 13l9 5 9-5\"/>",
  "copy":"<rect x=\"8\" y=\"8\" width=\"12\" height=\"12\" rx=\"2\"/><path d=\"M16 8V5a1 1 0 00-1-1H5a1 1 0 00-1 1v10a1 1 0 001 1h3\"/>",
  "rot":"<path d=\"M3 12a9 9 0 1 0 3-6.7L3 8\"/><path d=\"M3 3v5h5\"/>",
  "sliders":"<path d=\"M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0\"/><circle cx=\"16\" cy=\"6\" r=\"2\"/><circle cx=\"10\" cy=\"12\" r=\"2\"/><circle cx=\"18\" cy=\"18\" r=\"2\"/>",
  "pal":"<path d=\"M12 3a9 9 0 000 18c1.1 0 1.5-.8 1.5-1.5 0-1.2-1-1.5-1-2.5s.8-1.5 2-1.5H17a4 4 0 004-4c0-4.7-4-8.5-9-8.5z\"/><circle cx=\"7.5\" cy=\"11\" r=\"1\"/><circle cx=\"10\" cy=\"7\" r=\"1\"/><circle cx=\"15\" cy=\"7\" r=\"1\"/>",
  "shirt":"<path d=\"M8 3l-5 3 2 5 3-1v11h8V10l3 1 2-5-5-3a4 4 0 01-8 0z\"/>",
  "glasses":"<circle cx=\"6.5\" cy=\"14\" r=\"3.5\"/><circle cx=\"17.5\" cy=\"14\" r=\"3.5\"/><path d=\"M10 14h4M3 14l1.5-6M21 14l-1.5-6\"/>",
  "hp":"<path d=\"M4 15v-3a8 8 0 0116 0v3\"/><rect x=\"3\" y=\"14\" width=\"4\" height=\"7\" rx=\"1.5\"/><rect x=\"17\" y=\"14\" width=\"4\" height=\"7\" rx=\"1.5\"/>",
  "hat":"<path d=\"M3 18h18M5 18c0-6 3-10 7-10s7 4 7 10\"/><path d=\"M12 8V5\"/>",
  "face":"<path d=\"M12 3c4.5 0 7 3.5 7 8 0 5-3.5 10-7 10s-7-5-7-10c0-4.5 2.5-8 7-8z\"/><path d=\"M9.5 11h.01M14.5 11h.01M10 16c1 .8 3 .8 4 0\"/>",
  "brow":"<path d=\"M3 11c2-3 6-3.5 8-2M13 9c2-1.5 6-1 8 2\"/>",
  "nose":"<path d=\"M12 4c0 6-3 9-3 11.5S11 18 12 18s3-1 3-2.5\"/>",
  "lips":"<path d=\"M3 12c3-4 6-3 9-1.5C15 9 18 8 21 12c-3 4-6 5-9 5s-6-1-9-5z\"/><path d=\"M3 12h18\"/>",
  "ear":"<path d=\"M7 9a5 5 0 0110 0c0 3-2 4-3 6s-1 5-4 5a3 3 0 01-3-3\"/><path d=\"M10 9a2 2 0 014 0c0 1.5-1.5 2-1.5 3\"/>",
  "hair":"<path d=\"M4 20c0-10 3-16 8-16s8 6 8 16\"/><path d=\"M7 11c3 0 6-2 7-5 1 3 2 4 3 5\"/>",
  "drop":"<path d=\"M12 3s7 7.5 7 12a7 7 0 01-14 0c0-4.5 7-12 7-12z\"/>",
  "body":"<circle cx=\"12\" cy=\"4.5\" r=\"2.5\"/><path d=\"M12 7v8M12 15l-3 6M12 15l3 6M6 10l6-2 6 2\"/>",
  "pose":"<circle cx=\"14\" cy=\"4\" r=\"2.5\"/><path d=\"M13 7l-3 6 4 3-2 5M10 13l-5-1M13 8l5 3\"/>",
  "spark":"<path d=\"M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z\"/>",
  "paw":"<circle cx=\"7\" cy=\"9\" r=\"2\"/><circle cx=\"12\" cy=\"6\" r=\"2\"/><circle cx=\"17\" cy=\"9\" r=\"2\"/><path d=\"M8 17c0-3 2-5 4-5s4 2 4 5-2 3-4 3-4 0-4-3z\"/>",
  "bot":"<rect x=\"4\" y=\"8\" width=\"16\" height=\"12\" rx=\"3\"/><path d=\"M12 4v4M9 13h.01M15 13h.01M9 17h6\"/><circle cx=\"12\" cy=\"3.5\" r=\"1\"/>",
  "cup":"<path d=\"M5 8h12v8a4 4 0 01-4 4H9a4 4 0 01-4-4zM17 10h1.5a2.5 2.5 0 010 5H17M8 3c0 1.5 1 1.5 1 3M12 3c0 1.5 1 1.5 1 3\"/>",
  "drag":"<path d=\"M12 3c-3 4-8 5-8 10a6 6 0 0012 0M12 3c2 2 6 3 8 1-1 4-2 6-4 7\"/><circle cx=\"10\" cy=\"11\" r=\"0.5\"/>",
  "wave":"<path d=\"M3 12h2M7 8v8M11 5v14M15 9v6M19 7v10M21 12h0\"/>",
  "cap":"<rect x=\"3\" y=\"5\" width=\"18\" height=\"14\" rx=\"2\"/><path d=\"M7 13h3M7 16h6M13 13h4M15 16h2\"/>",
  "chat":"<path d=\"M4 5h11v8H8l-4 3zM10 16h6l4 3v-8h-3\"/>",
  "dots":"<circle cx=\"5\" cy=\"12\" r=\"1\"/><circle cx=\"12\" cy=\"12\" r=\"1\"/><circle cx=\"19\" cy=\"12\" r=\"1\"/>",
  "star":"<path d=\"M12 3l2.8 5.8 6.2.9-4.5 4.4 1 6.2L12 17.4 6.5 20.3l1-6.2L3 9.7l6.2-.9z\"/>",
  "tail":"<path d=\"M4 20c6 0 9-3 9-8s3-8 7-8c-1 3-2 4-4 5 2 0 3 1 3 2-3 0-4 2-4 4 0 4-4 5-11 5z\"/>",
  "wing":"<path d=\"M3 18c3-8 8-13 18-14-2 3-3 5-5 6 1 1 1 2 0 3-2 0-3 1-4 2 0 2-1 3-9 3z\"/>",
  "muzzle":"<path d=\"M5 10c0-3 3-5 7-5s7 2 7 5-3 7-7 9c-4-2-7-6-7-9z\"/><path d=\"M10 12h4l-2 2z\"/>",
  "hand":"<path d=\"M8 13V5a1.5 1.5 0 013 0v6M11 10V4a1.5 1.5 0 013 0v7M14 10V5.5a1.5 1.5 0 013 0V14a7 7 0 01-12 4l-2.5-4a1.5 1.5 0 012.5-1.6L8 15\"/>",
  "gem":"<path d=\"M6 4h12l3 5-9 11L3 9z\"/><path d=\"M3 9h18M9 4l3 16 3-16\"/>",
  "shoe":"<path d=\"M3 17v-5l4-1 3 3h4l6 2a2 2 0 011 2v1H3z\"/>",
  "jacket":"<path d=\"M8 3l-5 4v13h5V9M16 3l5 4v13h-5V9M8 3l4 4 4-4M12 7v13\"/>",
  "pants":"<path d=\"M6 3h12l1 18h-5l-2-11-2 11H5z\"/>",
  "lash":"<path d=\"M3 13c4-5 14-5 18 0M6 10L5 7M10 9l-.5-3M14 9l.5-3M18 10l1-3\"/>",
  "blush":"<circle cx=\"7\" cy=\"14\" r=\"3\"/><circle cx=\"17\" cy=\"14\" r=\"3\"/><path d=\"M9 7h.01M15 7h.01\"/>",
  "shuffle":"<path d=\"M3 7h4l10 10h4M3 17h4l3-3M14 10l3-3h4M18 4l3 3-3 3M18 14l3 3-3 3\"/>",
  "cursor":"<path d=\"M5 3l14 7-6 2-2 6z\"/>",
  "hide":"<path d=\"M3 3l18 18M10.6 6.1A9.6 9.6 0 0112 6c6.5 0 10 6 10 6a17 17 0 01-3 3.6M6.6 6.6C3.8 8.3 2 12 2 12s3.5 7 10 7a9.7 9.7 0 005-1.4\"/>",
  "dl":"<path d=\"M12 4v12M7 11l5 5 5-5M4 20h16\"/>",
  "img":"<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><circle cx=\"9\" cy=\"10\" r=\"2\"/><path d=\"M21 16l-5-5-9 9\"/>",
  "wand":"<path d=\"M4 20L16 8M14 4v2M18 8h2M17 3l-1 1M20 6l-1 1M12 6h0\"/><path d=\"M15 9l-2-2\"/>",
  "heart":"<path d=\"M12 20s-7-4.5-7-10a4 4 0 017-2.6A4 4 0 0119 10c0 5.5-7 10-7 10z\"/>",
  "dice":"<rect x=\"4\" y=\"4\" width=\"16\" height=\"16\" rx=\"3.5\"/><circle cx=\"8.5\" cy=\"8.5\" r=\"0.9\"/><circle cx=\"15.5\" cy=\"8.5\" r=\"0.9\"/><circle cx=\"12\" cy=\"12\" r=\"0.9\"/><circle cx=\"8.5\" cy=\"15.5\" r=\"0.9\"/><circle cx=\"15.5\" cy=\"15.5\" r=\"0.9\"/>",
  "grid":"<rect x=\"3\" y=\"3\" width=\"7\" height=\"7\" rx=\"1\"/><rect x=\"14\" y=\"3\" width=\"7\" height=\"7\" rx=\"1\"/><rect x=\"3\" y=\"14\" width=\"7\" height=\"7\" rx=\"1\"/><rect x=\"14\" y=\"14\" width=\"7\" height=\"7\" rx=\"1\"/>",
};

export type KindId = "human" | "animal" | "mascot" | "object" | "fantasy";

export interface PartState {
  shape: string;
  on: boolean;
  color: string | null;
  color2: string | null;
  pattern: string;
  grad: boolean;
  grad_at: number;
  p: Record<string, number>;
  anim: Record<string, number>;
}

/** Персонаж модели v2: поля v1 (слои человека) остаются — их сервер синхронизирует сам. */
export interface CharacterV2 extends Character {
  schema_version?: number;
  kind: KindId;
  species: string;
  parts: Record<string, PartState>;
  emotion: string;
  pose: string;
  blink: boolean;
  lipsync: boolean;
  seed: number;
  /** «Объём»: мягкие тени, блики, тень на земле (по умолчанию включён). */
  volume?: boolean;
}

export interface SliderDef {
  id: string;
  label: string;
  min: number;
  max: number;
  default: number;
  unit: string;
  fmt: string;
}

export interface AnimDef {
  id: string;
  label: string;
  type: "toggle" | "slider";
  min?: number;
  max?: number;
  default: number;
}

export interface PartDef {
  id: string;
  name: string;
  group: string;
  icon: string;
  shapes: Record<string, string>;
  sliders: SliderDef[];
  colors: { key: "color" | "color2"; label: string; palette?: string }[];
  patterns: Record<string, string>;
  anim: AnimDef[];
  badge: string | null | boolean;
  optional: boolean;
  gradient: boolean;
}

export interface SpeciesDef {
  id: string;
  kind: KindId;
  name: string;
  parts: string[];
  defaults: Record<string, PartState>;
}

export interface CatalogV2 {
  kinds: { id: KindId; name: string; icon: string }[];
  species: Record<string, SpeciesDef>;
  kind_species: Record<KindId, string[]>;
  default_species: Record<KindId, string>;
  groups: { id: string; name: string }[];
  parts: Record<string, PartDef>;
  badges: Record<string, string>;
  emotions: { id: string; name: string }[];
  poses: { id: string; name: string }[];
  /** Быстрые цвета: тон кожи, волосы, глаза (часть ссылается на палитру по имени). */
  palettes?: Record<string, string[]>;
}

export type Box = [number, number, number, number];

export interface CharView {
  svg: string;
  boxes: Record<string, Box>;
  part_boxes: Record<string, Box>;
  order: string[];
  canvas: { w: number; h: number };
  view: [number, number, number, number];
}

export const STYLE_TABS: { id: CharStyle; name: string }[] = [
  { id: "anime", name: "Аниме" },
  { id: "flat", name: "Плоский рисунок" },
  { id: "sketch", name: "Скетч" },
  { id: "comic", name: "Комикс" },
];

/** Иконка части из каталога → иконка набора макета. */
export const PART_ICON: Record<string, string> = {
  head: "face", drop: "drop", eyes: "eye", brow: "brow", nose: "nose", mouth: "lips", hair: "hair", body: "body",
  clothes: "shirt", shoe: "shoe", jacket: "jacket", scarf: "shirt", backpack: "layers", glasses: "glasses",
  accessories: "gem", headphones: "hp", hat: "hat", ear: "ear", muzzle: "muzzle", whisker: "brow", paw: "paw",
  tail: "tail", wing: "wing", horn: "spark", crest: "spark", scales: "grid", glow: "star", ghost: "smile",
  bot: "bot", screen: "img", antenna: "wand", joint: "hand", cup: "cup", lid: "cap", handle: "cup", steam: "wave",
  book: "img", phone: "img", smile: "smile",
};

export const KIND_ICON: Record<KindId, string> = { human: "user", animal: "paw", mascot: "bot", object: "cup", fantasy: "drag" };

export const EMOTION_ICON: Record<string, string> = {
  neutral: "M8 15h8", happy: "M8 14s1.5 2.5 4 2.5 4-2.5 4-2.5", sad: "M8 16.5s1.5-2.5 4-2.5 4 2.5 4 2.5",
  surprised: "M12 13.2a2 2.2 0 1 0 .01 0", angry: "M8 16s1.5-1.5 4-1.5 4 1.5 4 1.5M7 8l3 1.5M17 8l-3 1.5",
  thinking: "M9 15h6l2-1", wink: "M8 14s1.5 2.5 4 2.5 4-2.5 4-2.5M14 9.5h3",
};

/** Человечки ленты поз (24×24, линии). */
export const POSE_ICON: Record<string, string> = {
  stand: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-3 4M12 9l3 4M12 14l-2.5 6M12 14l2.5 6",
  wave: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-3 4M12 9l3-2 1-4M12 14l-2.5 6M12 14l2.5 6",
  point: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-6 0M12 9l3 4M12 14l-2.5 6M12 14l2.5 6",
  think: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-3 4M12 9l3 2-2 -5M12 14l-2.5 6M12 14l2.5 6",
  hips: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-3.5 2 3 2M12 9l3.5 2-3 2M12 14l-2.5 6M12 14l2.5 6",
  shrug: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v7M12 9l-3 1-1-3M12 9l3 1 1-3M12 14l-2.5 6M12 14l2.5 6",
  jump: "M12 2.5a1.8 1.8 0 1 0 .01 0M12 6v6M12 8l-4-4M12 8l4-4M12 12l-4 4M12 12l4 4",
  sit: "M12 3.5a1.8 1.8 0 1 0 .01 0M12 7v6M12 9l-3 4M12 9l3 4M12 13h5v6M12 13l-1 6",
};

export function fmtSlider(s: SliderDef, v: number): string {
  if (s.fmt === "side") return Math.abs(v) < 15 ? "центр" : v < 0 ? "слева" : "справа";
  const n = Math.round(v);
  if (s.unit === "°") return `${n > 0 ? "+" : ""}${n}°`;
  return s.unit === "%" ? `${n}%` : String(n);
}

/* ---------------- «Генерация» персонажа (/api/character/gen/*, /api/characters/{id}/portraits) ---------------- */
/** id пресета стиля; список приходит с сервера (каталог STYLE_CATALOG в ядре). */
export type GenStyleId = string;
export type GenReference = "none" | "character" | "photo";
export type GenMode = "description" | "photo";
export type GenFraming = "head" | "waist" | "full";

/** Пресет стиля из каталога ядра; swatch и motif — для карточки-миниатюры (рисуется здесь, без картинок из сети). */
export interface GenStyle {
  id: GenStyleId;
  name: string;
  group: string;
  swatch: [string, string, string];
  motif: string;
}

export interface GenAvailability {
  available: boolean;
  cloud_images: boolean;
  local_images: boolean;
  cloud_model: string | null;
  flux: boolean;
  images_pack: boolean;
  reasons: string[];
  local_reason: string;
  cloud_reason: string;
}

export interface GenOptions {
  styles: GenStyle[];
  style_groups: string[];
  modes: { id: GenMode; name: string }[];
  framings: { id: GenFraming; name: string }[];
  default_framing: GenFraming;
  default_style: GenStyleId;
  custom_style_max: number;
  default_count: number;
  max_count: number;
  references: { id: GenReference; name: string }[];
  availability: GenAvailability;
}

/** Сгенерированный вариант картинки персонажа. url — путь в ядре (без адреса). */
export interface PortraitVariant {
  id: string;
  url: string;
  created: number;
  description: string;
  style: string;
  style_name: string;
  custom_style: string;
  mode?: GenMode;
  framing?: GenFraming;
  subject: string;
  look: string;
  prompt: string;
  reference: GenReference;
  seed: number;
  backend: string;
  engine: string;
  model: string;
}

export interface Portraits {
  character_id: string;
  selected: string | null;
  variants: PortraitVariant[];
}

export interface GenJob {
  id: string;
  character_id: string;
  status: "running" | "done" | "error" | "cancelled";
  progress: number;
  stage: string | null;
  eta_s: number | null;
  variants: PortraitVariant[];
  notices: string[];
  error: string | null;
  backend: string;
  engine: string;
  model: string;
  count: number;
  seed: number;
  started: number;
}

export interface GenParams {
  description: string;
  style: GenStyleId;
  customStyle?: string;
  mode: GenMode;
  framing: GenFraming;
  count: number;
  seed?: number | null;
  reference: GenReference;
  photo?: File | null;
}
