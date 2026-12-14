import type {
  AsrStatus,
  CharCatalog,
  CharPose,
  CharSvg,
  Character,
  CharacterUse,
  DownloadState,
  Job,
  MusicTrack,
  MyVoiceStatus,
  PhotoResult,
  Project,
  PullState,
  ProjectAudio,
  Recordings,
  Script,
  Series,
  SetupStatus,
  Settings,
  VoiceProfile,
  VoicesInfo,
  WorkersInfo,
  AuthMe,
  AuthUser,
} from "./types";
import { IS_REMOTE, remoteCoreUrl } from "./remote";

// Android-«пульт» ходит к ядру на ПК (адрес и токен из сопряжения), остальные сборки — к локальному ядру.
export const CORE_URL: string =
  remoteCoreUrl() ?? (import.meta.env.VITE_CORE_URL as string | undefined) ?? "http://127.0.0.1:8790";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, {
      ...init,
      headers: init?.body instanceof FormData ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error(
      IS_REMOTE
        ? "ПК не отвечает: он спит или телефон не в той сети. Нажмите «Разбудить ПК» вверху"
        : "Ядро не запущено: запустите core (python -m clipfactory)",
    );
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

const json = (body: unknown) => JSON.stringify(body);

export const api = {
  authMe: () =>
    req<AuthMe>("/api/auth/me").catch((e: Error) => {
      // старое ядро без аккаунтов — значит, входа нет
      if (e.message === "404" || e.message === "Not Found") return { enabled: false, user: null, signup: false };
      throw e;
    }),
  login: (email: string, password: string) =>
    req<{ user: AuthUser }>("/api/auth/login", { method: "POST", body: json({ email, password }), credentials: "include" }),
  register: (email: string, password: string, name: string) =>
    req<{ user: AuthUser }>("/api/auth/register", {
      method: "POST",
      body: json({ email, password, name }),
      credentials: "include",
    }),
  logout: () => req<{ ok: boolean }>("/api/auth/logout", { method: "POST", credentials: "include" }),
  health: () => req<{ ok: boolean; version: string; provider: string; model: string }>("/api/health"),
  settings: () => req<Settings>("/api/settings"),
  asr: () => req<AsrStatus>("/api/asr"),
  saveSettings: (patch: Partial<Record<keyof Settings, unknown>>) =>
    req<Settings>("/api/settings", { method: "PUT", body: json(patch) }),
  testSettings: (patch: Partial<Record<keyof Settings, unknown>>) =>
    req<{ ok: boolean; message: string; models?: string[] }>("/api/settings/test", { method: "POST", body: json(patch) }),
  ollamaModels: (base?: string) =>
    req<{ models: string[] }>("/api/llm/models" + (base ? `?base_url=${encodeURIComponent(base)}` : "")),
  setupStatus: (checkLlm = true) => req<SetupStatus>(`/api/setup/status?check_llm=${checkLlm}`),
  setupDone: () => req<{ ok: boolean }>("/api/setup/done", { method: "POST" }),
  ollamaPull: (model?: string) => req<PullState>("/api/llm/pull", { method: "POST", body: json(model ? { model } : {}) }),
  ollamaPullState: () => req<PullState>("/api/llm/pull"),
  templates: () => req<{ id: string; name: string; description: string; base: boolean }[]>("/api/templates"),
  sceneTemplatePreviewUrl: (tid: string) => `${CORE_URL}/api/templates/${tid}/preview.png?scale=0.22`,
  voices: () => req<VoicesInfo>("/api/voices"),
  downloadVoice: (id: string) => req<DownloadState>(`/api/voices/${id}/download`, { method: "POST" }),
  deleteVoice: (id: string) => req<{ ok: boolean }>(`/api/voices/${id}`, { method: "DELETE" }),
  voicePreviewUrl: (id: string, speed: number) =>
    `${CORE_URL}/api/voices/${id}/preview.wav?speed=${speed.toFixed(2)}`,
  music: () => req<MusicTrack[]>("/api/music"),
  downloadTrack: (id: string) => req<DownloadState>(`/api/music/${id}/download`, { method: "POST" }),
  trackPreviewUrl: (id: string) => `${CORE_URL}/api/music/${id}/preview`,
  saveAudio: (id: string, audio: ProjectAudio) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json({ audio }) }),
  series: () => req<Series[]>("/api/series"),
  createSeries: (b: {
    theme: string;
    count: number;
    length_s: number;
    voice?: string;
    character?: Partial<CharacterUse>;
    auto_render?: boolean;
    template_id?: string;
  }) =>
    req<Series>("/api/series", { method: "POST", body: json(b) }),
  deleteSeries: (id: string) => req<{ ok: boolean; removed: number }>(`/api/series/${id}`, { method: "DELETE" }),
  projects: () => req<Project[]>("/api/projects"),
  project: (id: string) => req<Project>(`/api/projects/${id}`),
  deleteProject: (id: string) => req<{ ok: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  regenerate: (id: string, hint?: string) =>
    req<Project>(`/api/projects/${id}/regenerate`, { method: "POST", body: json(hint ? { hint } : {}) }),
  saveProject: (id: string, b: { title?: string; script?: Script }) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json(b) }),
  chat: (id: string, message: string) =>
    req<{ reply: string; project: Project }>(`/api/projects/${id}/chat`, { method: "POST", body: json({ message }) }),
  render: (id: string) => req<Job>(`/api/projects/${id}/render`, { method: "POST" }),
  jobs: () => req<Job[]>("/api/jobs"),
  workers: () => req<WorkersInfo>("/api/workers"),
  /** Картинка карточки «Сетки карточек»: ядро сохраняет файл и отдаёт путь для cards[i].image. */
  uploadCardImage: (id: string, f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<{ path: string }>(`/api/projects/${id}/card-image`, { method: "POST", body: fd });
  },
  uploadMusic: (id: string, f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<Project>(`/api/projects/${id}/music`, { method: "POST", body: fd });
  },
  removeMusic: (id: string) => req<Project>(`/api/projects/${id}/music`, { method: "DELETE" }),
  uploadLogo: (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<Settings>("/api/brand/logo", { method: "POST", body: fd });
  },
  removeLogo: () => req<Settings>("/api/brand/logo", { method: "DELETE" }),
  previewUrl: (id: string, idx: number, bust: number) =>
    `${CORE_URL}/api/projects/${id}/scenes/${idx}/preview.png?scale=0.4&v=${bust}`,
  recordings: (id: string) => req<Recordings>(`/api/projects/${id}/recordings`),
  uploadRecording: (id: string, key: string, f: Blob, name: string) => {
    const fd = new FormData();
    fd.append("file", f, name);
    return req<{ duration_s: number; recordings: Recordings; project: Project }>(`/api/projects/${id}/recordings/${key}`, {
      method: "POST",
      body: fd,
    });
  },
  deleteRecording: (id: string, key: string) => req<Recordings>(`/api/projects/${id}/recordings/${key}`, { method: "DELETE" }),
  recordingUrl: (id: string, key: string, bust: number) => `${CORE_URL}/api/projects/${id}/recordings/${key}.wav?v=${bust}`,
  myvoice: () => req<MyVoiceStatus>("/api/myvoice"),
  myvoiceSettings: (b: { models_dir?: string; use_gpu?: boolean }) =>
    req<MyVoiceStatus>("/api/myvoice/settings", { method: "PUT", body: json(b) }),
  myvoiceDownload: () => req<DownloadState>("/api/myvoice/model/download", { method: "POST" }),
  myvoiceDeleteModel: () => req<MyVoiceStatus>("/api/myvoice/model", { method: "DELETE" }),
  createProfile: (name: string, consent: boolean, f: Blob, fname: string) => {
    const fd = new FormData();
    fd.append("name", name);
    fd.append("consent", consent ? "true" : "false");
    fd.append("file", f, fname);
    return req<VoiceProfile>("/api/myvoice/profiles", { method: "POST", body: fd });
  },
  deleteProfile: (id: string) => req<{ ok: boolean }>(`/api/myvoice/profiles/${id}`, { method: "DELETE" }),
  profileSampleUrl: (id: string) => `${CORE_URL}/api/myvoice/profiles/${id}/sample.wav`,
  profilePreviewUrl: (id: string, voice: string, speed: number) =>
    `${CORE_URL}/api/myvoice/profiles/${id}/preview.wav?voice=${encodeURIComponent(voice)}&speed=${speed.toFixed(2)}`,
  videoUrl: (id: string, bust: number) => `${CORE_URL}/api/projects/${id}/video?v=${bust}`,
  // персонажи
  charCatalog: () => req<CharCatalog>("/api/character/catalog"),
  charSvg: (character: Character, pose: CharPose = {}) =>
    req<CharSvg>("/api/character/svg", { method: "POST", body: json({ character, pose }) }),
  characters: () => req<Character[]>("/api/characters"),
  createCharacter: (c: Character) => req<Character>("/api/characters", { method: "POST", body: json(c) }),
  saveCharacter: (c: Character) => req<Character>(`/api/characters/${c.id}`, { method: "PUT", body: json(c) }),
  deleteCharacter: (id: string) => req<{ ok: boolean }>(`/api/characters/${id}`, { method: "DELETE" }),
  charFromPhoto: (f: File, style: string, name?: string) => {
    const fd = new FormData();
    fd.append("file", f);
    const q = new URLSearchParams({ style, ...(name ? { name } : {}) });
    return req<PhotoResult>(`/api/character/from-photo?${q}`, { method: "POST", body: fd });
  },
  saveProjectCharacter: (id: string, character: Partial<CharacterUse>) =>
    req<Project>(`/api/projects/${id}`, { method: "PUT", body: json({ character }) }),
};
