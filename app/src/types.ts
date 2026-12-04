export type TemplateId = "title" | "bullets" | "bar_chart" | "quote" | "cta" | "icon_text";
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
  has_video: boolean;
  job?: Job | null;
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
  provider: "ollama" | "openai-compatible";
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
  music_volume: number;
}

export interface Settings {
  llm: LLMSettings;
  brand: BrandSettings;
  tts: TTSSettings;
}

export const TEMPLATE_LABELS: Record<TemplateId, string> = {
  title: "Заголовок",
  bullets: "Список",
  bar_chart: "Диаграмма",
  quote: "Цитата",
  cta: "Призыв",
  icon_text: "Иконка + текст",
};

export const ANIMATION_LABELS: Record<Animation, string> = {
  auto: "Авто",
  fade: "Проявление",
  slide: "Выезд снизу",
  pop: "Появление с масштабом",
  typewriter: "Печатная машинка",
};
