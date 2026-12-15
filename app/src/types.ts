export type TemplateId =
  | "title"
  | "bullets"
  | "bar_chart"
  | "quote"
  | "cta"
  | "icon_text"
  | "step_map"
  | "card_grid"
  | "kinetic"
  | "compare"
  | "before_after"
  | "stat"
  | "timeline"
  | "quiz"
  | "meme"
  | "fact"
  | "step";

/** Шаг макета «Карта шагов» (core: script.StepPoint). */
export interface StepPoint {
  title: string;
  subtitle?: string | null;
}

/** Карточка макета «Сетка карточек» (core: script.CardItem): эмодзи/фигура или картинка. */
export interface CardItem {
  title: string;
  text?: string | null;
  icon?: string | null;
  image?: string | null;
}
export type Animation = "auto" | "fade" | "slide" | "pop" | "typewriter";

export interface Scene {
  template: TemplateId;
  duration_s: number;
  text: string;
  subtext?: string | null;
  items?: string[] | null;
  voiceover?: string | null;
  icon?: string | null;
  animation?: Animation;
  // поля раскадровки (core/clipfactory/storyboard): у обычных сценариев — по умолчанию
  visual?: string | null;
  camera?: "auto" | "zoom_in" | "zoom_out" | "pan" | "static";
  mute?: boolean;
  fixed?: boolean;
  footnote?: string | null;
  // макеты «Карта шагов» (3–6 шагов) и «Сетка карточек» (2–6 карточек)
  steps?: StepPoint[] | null;
  cards?: CardItem[] | null;
}

export interface Script {
  title: string;
  scenes: Scene[];
}

export interface Job {
  id: string;
  project_id: string;
  status: "queued" | "rendering" | "done" | "error";
  progress: number;
  error?: string | null;
  title?: string;
  /** Этап рендера, если ядро его сообщает («Моушн», «Сборка видео»…). */
  stage?: string | null;
  eta_s?: number | null;
}

/** Воркер рендера (GET /api/workers): встроенный в ядро или отдельный процесс `python -m clipfactory worker`. */
export interface RenderWorker {
  id: string;
  host: string;
  pid: number;
  threads: number;
  started: number;
  seen: number;
  jobs_done: number;
  alive: boolean;
  job: string | null;
}

export interface WorkersInfo {
  workers: RenderWorker[];
  alive: number;
  queued: number;
}

/** Аккаунт веб-версии (GET /api/auth/me). В настольной версии enabled=false — входа нет. */
export interface AuthUser {
  id: string;
  email: string;
  name: string;
  admin: boolean;
}

export interface AuthMe {
  enabled: boolean;
  user: AuthUser | null;
  signup: boolean;
}

export interface Project {
  id: string;
  series_id?: string | null;
  theme?: string;
  title: string;
  script: Script | null;
  state: string;
  status: "generating" | "draft" | "queued" | "rendering" | "done" | "error";
  progress: number;
  error?: string | null;
  music_path?: string | null;
  audio?: ProjectAudio;
  character?: Partial<CharacterUse>;
  has_video: boolean;
  length_s?: number | null;
  job?: Job | null;
  edit?: { lang?: string; source_id?: string | null };
  meta?: { source?: string; cta?: string; goal?: string; disclaimer?: string; skill_id?: string | null };
  updated: number;
}

export interface Series {
  id: string;
  theme: string;
  count: number;
  length_s: number;
  voice?: string | null;
  created: number;
  projects: Project[];
}

export interface LLMSettings {
  provider: "ollama" | "openai-compatible" | "groq" | "nvidia";
  groq_model?: string;
  nvidia_model?: string;
  ollama_base_url: string;
  ollama_model: string;
  api_base_url: string;
  api_key: string;
  api_key_set?: boolean;
  api_model: string;
  temperature: number;
  timeout_s: number;
}

export interface BrandSettings {
  background: string;
  background2: string;
  accent: string;
  text: string;
  muted: string;
  font: string;
  logo_path?: string | null;
}

export interface TTSSettings {
  engine: "none" | "piper";
  piper_path: string;
  piper_model: string;
  default_voice: string;
  default_speed: number;
  music_volume: number;
}

export interface ProjectAudio {
  voice_id?: string | null;
  voice_speed?: number | null;
  recording_mode?: "full" | "scenes";
  voice_profile?: string | null;
  music_source?: "none" | "library" | "upload" | null;
  music_id?: string | null;
  music_name?: string | null;
  music_volume?: number | null;
  music_ducking?: boolean;
  music_fade_s?: number;
  music_start_s?: number;
}

export interface DownloadState {
  status: "idle" | "downloading" | "done" | "error";
  progress: number;
  error?: string | null;
}

export interface CatalogVoice {
  id: string;
  name: string;
  gender: string;
  gender_verified: boolean;
  size_bytes: number;
  license: string;
  note: string;
  engine?: "piper" | "silero";
  license_kind?: "free" | "noncommercial" | "unknown";
  personal_only?: boolean;
  accent?: boolean;
  model?: string;
  lang?: string;
  needs?: string | null;
  installed: boolean;
  download: DownloadState;
}

export interface VoicesInfo {
  engine: string;
  engines: {
    id: string;
    name: string;
    available: boolean;
    binary_found?: boolean;
    hint?: string | null;
    /** Silero: найден ли torch и silero-stress. */
    torch?: boolean;
    stress?: boolean;
  }[];
  default_voice: string;
  default_speed: number;
  custom_model: string;
  catalog: CatalogVoice[];
}

export interface MusicTrack {
  id: string;
  title: string;
  author: string;
  mood: string;
  duration_s: number;
  size_bytes: number;
  license: string;
  source_page: string;
  installed: boolean;
  download: DownloadState;
}

export interface Settings {
  llm: LLMSettings;
  brand: BrandSettings;
  tts: TTSSettings;
  ui?: { first_run_done: boolean };
  asr?: { local: boolean; model: "base" | "small" };
  motion?: MotionSettings;
}

export type MotionEngine = "hyperframes" | "remotion" | "off";
export interface MotionSettings {
  engine: MotionEngine;
  browser_path: string;
  quality: "draft" | "standard";
}

export interface AsrStatus {
  installed: boolean;
  local: boolean;
  model: "base" | "small";
  models: { id: "base" | "small"; size: string; downloaded: boolean }[];
}

export interface SetupStatus {
  done: boolean;
  llm: { provider: string; model: string | null; ok?: boolean; message?: string; models?: string[] };
  voice: {
    default_voice: string;
    installed: string[];
    recommended: { id: string; name: string; size_bytes: number; installed: boolean; download: DownloadState } | null;
  };
  ffmpeg: boolean;
}

export interface PullState {
  status: "idle" | "downloading" | "done" | "error";
  model: string;
  progress: number;
  message: string;
  error: string | null;
}

export const TEMPLATE_LABELS: Record<TemplateId, string> = {
  title: "Заголовок",
  bullets: "Список",
  bar_chart: "Диаграмма",
  quote: "Цитата",
  cta: "Призыв",
  icon_text: "Иконка + текст",
  step_map: "Карта шагов",
  card_grid: "Сетка карточек",
  kinetic: "Кинетические титры",
  compare: "Сравнение",
  before_after: "До / После",
  stat: "Статистика",
  timeline: "Таймлайн",
  quiz: "Опрос / Викторина",
  meme: "Мем",
  fact: "Факт дня",
  step: "Шаг туториала",
};

/** Макеты, которые ИИ выбирает сам (core: script.TEMPLATES); остальные обычно ставят шаблоны роликов. */
export const AI_TEMPLATES: TemplateId[] = [
  "title",
  "bullets",
  "bar_chart",
  "quote",
  "cta",
  "icon_text",
  "step_map",
  "card_grid",
];

export const ANIMATION_LABELS: Record<Animation, string> = {
  auto: "Авто",
  fade: "Проявление",
  slide: "Выезд снизу",
  pop: "Появление с масштабом",
  typewriter: "Печатная машинка",
};

// ---------- персонаж ----------
export type CharStyle = "anime" | "flat" | "sketch" | "comic";
export type LayerId = "head" | "eyes" | "mouth" | "hair" | "body" | "clothes";
export type AccessoryId = "glasses_round" | "glasses_square" | "earrings" | "beanie" | "cap" | "headphones";

export interface CharLayer {
  variant: string;
  color: string;
  color2?: string | null;
  scale: number;
  dx: number;
  dy: number;
}

export interface Character {
  id?: string | null;
  name: string;
  style: CharStyle;
  head: CharLayer;
  eyes: CharLayer;
  mouth: CharLayer;
  hair: CharLayer;
  body: CharLayer;
  clothes: CharLayer;
  accessories: { id: AccessoryId; color: string }[];
  created?: number | null;
  updated?: number | null;
}

export interface CatalogLayer {
  name: string;
  color_label: string;
  color2_label?: string;
  scale_label: string | null;
  dx_label: string | null;
  dy_label: string | null;
  variants: Record<string, string>;
}

export interface CharCatalog {
  styles: { id: CharStyle; name: string; available: boolean; short: string; description: string }[];
  layers: string[];
  catalog: Record<LayerId, CatalogLayer> & { accessories: { name: string; color_label: string; items: Record<AccessoryId, string> } };
  skin_tones: string[];
  hair_colors: string[];
  canvas: { w: number; h: number };
  default: Character;
}

export interface CharPose {
  eye_open?: number;
  mouth?: number;
  head_rot?: number;
  head_dy?: number;
  arm_l?: { upper: number; fore: number; hand: "rest" | "point" | "open" };
  arm_r?: { upper: number; fore: number; hand: "rest" | "point" | "open" };
}

export interface CharSvg {
  svg: string;
  boxes: Record<string, [number, number, number, number]>;
  canvas: { w: number; h: number };
}

export interface CharacterUse {
  character_id?: string | null;
  placement: "left" | "right" | "bottom";
  size: "s" | "m" | "l";
  framing: "full" | "half";
  gestures: boolean;
  /** второй персонаж («Диалог двух персонажей», «Сплит-экран») — единый источник правды */
  partner_id?: string | null;
  /** кто начинает диалог */
  first_speaker?: "main" | "partner";
}

export interface PhotoResult {
  detected: boolean;
  message: string;
  features?: {
    face_shape: string;
    face_shape_label: string;
    skin: string;
    hair_color: string | null;
    hair_length: string;
    hair_length_label: string;
    glasses: boolean;
  };
  character?: Character;
}

export interface VoiceProfile {
  id: string;
  name: string;
  created: number;
  sample_s: number;
  consent: string;
}

export interface MyVoiceStatus {
  torch: boolean;
  cuda: boolean;
  needs: string | null;
  model_installed: boolean;
  model_size_bytes: number;
  models_dir: string;
  default_models_dir: string;
  download: DownloadState;
  device: string;
  use_gpu: boolean;
  consent_text: string;
  sample_min_s: number;
  sample_max_s: number;
  profiles: VoiceProfile[];
}

export interface Recordings {
  full: number | null;
  scenes: Record<string, number>;
}
