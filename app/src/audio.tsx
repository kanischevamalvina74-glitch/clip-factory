import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { langName, splitByLang, voiceLang } from "./lib/langs";
import type { MusicTrack, Project, ProjectAudio, VoiceProfile, VoicesInfo } from "./types";
import { Field } from "./ui";

let current: HTMLAudioElement | null = null;

/** Проигрывает звук с ядра; возвращает текст ошибки ядра, если что-то пошло не так. */
export async function playUrl(url: string): Promise<void> {
  current?.pause();
  let r: Response;
  try {
    r = await fetch(url);
  } catch {
    throw new Error("Ядро не запущено");
  }
  if (!r.ok) {
    let msg = String(r.status);
    try {
      const j = (await r.json()) as { detail?: string };
      if (j.detail) msg = j.detail;
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  const blobUrl = URL.createObjectURL(await r.blob());
  current = new Audio(blobUrl);
  current.onended = () => URL.revokeObjectURL(blobUrl);
  await current.play();
}

export function stopAudio() {
  current?.pause();
  current = null;
}

export function formatMb(bytes: number) {
  return `${Math.round(bytes / 1_000_000)} МБ`;
}

export function useVoices(pollWhileDownloading = true) {
  const [info, setInfo] = useState<VoicesInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const reload = useCallback(
    () =>
      api
        .voices()
        .then((v) => {
          setInfo(v);
          setErr(null);
        })
        .catch((e: Error) => setErr(e.message)),
    [],
  );
  useEffect(() => {
    void reload();
  }, [reload]);
  const downloading = !!info?.catalog.some((v) => v.download.status === "downloading");
  useEffect(() => {
    if (!pollWhileDownloading || !downloading) return;
    const t = window.setInterval(() => void reload(), 800);
    return () => window.clearInterval(t);
  }, [downloading, pollWhileDownloading, reload]);
  return { info, err, reload };
}

export function useMusic() {
  const [tracks, setTracks] = useState<MusicTrack[]>([]);
  const reload = useCallback(() => api.music().then(setTracks).catch(() => undefined), []);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { tracks, reload };
}

export const SPEED_MIN = 0.8;
export const SPEED_MAX = 1.3;

export function speedLabel(v: number) {
  if (Math.abs(v - 1) < 0.01) return "обычная";
  return v < 1 ? `медленнее · ×${v.toFixed(2)}` : `быстрее · ×${v.toFixed(2)}`;
}

/** Выбор голоса проекта: только скачанные голоса + прослушивание + скорость. */
export function VoicePicker({ project, onProject }: { project: Project; onProject: (p: Project) => void }) {
  const { info } = useVoices(false);
  const [err, setErr] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const audio = project.audio ?? {};
  const lang = project.edit?.lang || "ru";
  const installed = info?.catalog.filter((v) => v.installed) ?? [];
  const { own, other } = splitByLang(installed, lang);
  const speed = audio.voice_speed ?? info?.default_speed ?? 1;
  const value = audio.voice_id ?? "";
  const effective = value || (info?.engine === "piper" ? info.default_voice : "");
  const save = (patch: ProjectAudio) =>
    api
      .saveAudio(project.id, patch)
      .then((p) => {
        onProject(p);
        setErr(null);
      })
      .catch((e: Error) => setErr(e.message));
  const defName = info?.catalog.find((v) => v.id === info.default_voice)?.name;
  const canPreview = !!effective && installed.some((v) => v.id === effective);
  const [profiles, setProfiles] = useState<VoiceProfile[]>([]);
  useEffect(() => {
    api
      .myvoice()
      .then((s) => setProfiles(s.model_installed ? s.profiles : []))
      .catch(() => undefined);
  }, []);
  const profile = audio.voice_profile ?? "";
  return (
    <div className="stack">
      <Field label="Голос">
        <div className="row gap-s">
          <select
            value={value}
            onChange={(e) => void save({ voice_id: e.target.value === "" ? null : e.target.value })}
          >
            <option value="">По умолчанию{defName && info?.engine === "piper" ? ` (${defName})` : ""}</option>
            <option value="none">Без голоса</option>
            <option value="recorded">Моя запись (микрофон или файл)</option>
            {own.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name} · {v.gender}
              </option>
            ))}
            {other.length > 0 && (
              <optgroup label="Другие языки">
                {other.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name} · {v.gender}
                  </option>
                ))}
              </optgroup>
            )}
            {info?.custom_model && <option value="custom">Свой файл .onnx</option>}
          </select>
          <button
            className="btn ghost small"
            title="Прослушать"
            disabled={!canPreview || playing}
            onClick={() => {
              setPlaying(true);
              playUrl(profile ? api.profilePreviewUrl(profile, effective, speed) : api.voicePreviewUrl(effective, speed))
                .catch((e: Error) => setErr(e.message))
                .finally(() => setPlaying(false));
            }}
          >
            {playing ? "…" : <Icon name="play" size={14} />}
          </button>
        </div>
      </Field>
      {(() => {
        const cur = info?.catalog.find((v) => v.id === effective);
        return cur && voiceLang(cur) !== lang ? (
          <div className="notice small">
            Ролик на языке «{langName(lang)}», а голос — «{langName(voiceLang(cur))}». Выберите голос языка ролика.
          </div>
        ) : null;
      })()}
      {installed.length === 0 && <div className="muted small">Скачайте голос в разделе «Голоса».</div>}
      {value !== "recorded" && value !== "none" && profiles.length > 0 && (
        <Field label="Тембр" hint="Текст читает выбранный голос, а звучит он вашим тембром (раздел «Мой голос»)">
          <select value={profile} onChange={(e) => void save({ voice_profile: e.target.value || null })}>
            <option value="">Как у голоса</option>
            {profiles.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Field>
      )}
      <Field label={`Скорость: ${speedLabel(speed)}`}>
        <input
          type="range"
          min={SPEED_MIN}
          max={SPEED_MAX}
          step={0.05}
          value={speed}
          onChange={(e) => onProject({ ...project, audio: { ...audio, voice_speed: Number(e.target.value) } })}
          onMouseUp={(e) => void save({ voice_speed: Number((e.target as HTMLInputElement).value) })}
          onKeyUp={(e) => void save({ voice_speed: Number((e.target as HTMLInputElement).value) })}
          onTouchEnd={(e) => void save({ voice_speed: Number((e.target as HTMLInputElement).value) })}
        />
      </Field>
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}

export function musicLabel(project: Project, tracks: MusicTrack[]): string | null {
  const a = project.audio ?? {};
  const src = a.music_source ?? (project.music_path ? "upload" : "none");
  if (src === "library" && a.music_id) {
    const t = tracks.find((x) => x.id === a.music_id);
    return t ? `${t.title} · ${t.mood}` : a.music_id;
  }
  if (src === "upload" && project.music_path) return a.music_name ?? "Свой файл";
  return null;
}

/** Музыка проекта: библиотека / свой файл / нет, громкость, приглушение, плавность, обрезка. */
export function MusicPicker({
  project,
  onProject,
  defaultVolume,
}: {
  project: Project;
  onProject: (p: Project) => void;
  defaultVolume: number;
}) {
  const { tracks } = useMusic();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const a = project.audio ?? {};
  const src = a.music_source ?? (project.music_path ? "upload" : "none");
  const save = (patch: ProjectAudio) =>
    api
      .saveAudio(project.id, patch)
      .then((p) => {
        onProject(p);
        setErr(null);
      })
      .catch((e: Error) => setErr(e.message));
  const local = (patch: ProjectAudio) => onProject({ ...project, audio: { ...a, ...patch } });
  const volume = a.music_volume ?? defaultVolume;
  const commit = (key: keyof ProjectAudio) => (e: React.SyntheticEvent) =>
    void save({ [key]: Number((e.target as HTMLInputElement).value) });
  return (
    <div className="stack">
      <div className="segmented">
        <button className={src === "none" ? "on" : ""} onClick={() => void save({ music_source: "none" })}>
          Без музыки
        </button>
        <button
          className={src === "library" ? "on" : ""}
          onClick={() => void save({ music_source: "library", music_id: a.music_id ?? tracks[0]?.id ?? null })}
        >
          Библиотека
        </button>
        <button
          className={src === "upload" ? "on" : ""}
          onClick={() => (project.music_path ? void save({ music_source: "upload" }) : undefined)}
          title={project.music_path ? "" : "Сначала загрузите файл"}
        >
          Свой файл
        </button>
      </div>
      {src === "library" && (
        <div className="track-list">
          {tracks.map((t) => (
            <div key={t.id} className={"track-item" + (a.music_id === t.id ? " sel" : "")}>
              <button className="track-pick" onClick={() => void save({ music_source: "library", music_id: t.id })}>
                <span className="track-name">{t.title}</span>
                <span className="muted small">
                  {t.mood} · {t.author} · {Math.round(t.duration_s)} с · {t.license}
                </span>
              </button>
              <button
                className="btn ghost small"
                title="Прослушать (при первом запуске трек скачается)"
                disabled={busy === t.id}
                onClick={() => {
                  setBusy(t.id);
                  playUrl(api.trackPreviewUrl(t.id))
                    .catch((e: Error) => setErr(e.message))
                    .finally(() => setBusy(null));
                }}
              >
                {busy === t.id ? "…" : <Icon name="play" size={14} />}
              </button>
            </div>
          ))}
          <button className="btn ghost small" onClick={stopAudio}>
            <Icon name="pause" size={14} /> Стоп
          </button>
        </div>
      )}
      <div className="row gap wrap">
        <label className="btn ghost small">
          {project.music_path ? "Заменить свой файл" : "Загрузить свой файл"}
          <input
            type="file"
            accept="audio/*"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f)
                api
                  .uploadMusic(project.id, f)
                  .then(onProject)
                  .catch((er: Error) => setErr(er.message));
            }}
          />
        </label>
        {project.music_path && (
          <button className="btn ghost small" onClick={() => void api.removeMusic(project.id).then(onProject)}>
            Удалить файл
          </button>
        )}
      </div>
      {src !== "none" && (
        <>
          <Field label={`Громкость: ${Math.round(volume * 100)}%`}>
            <input
              type="range"
              min={0}
              max={1}
              step={0.02}
              value={volume}
              onChange={(e) => local({ music_volume: Number(e.target.value) })}
              onMouseUp={commit("music_volume")}
              onKeyUp={commit("music_volume")}
              onTouchEnd={commit("music_volume")}
            />
          </Field>
          <label className="check-row">
            <input
              type="checkbox"
              checked={a.music_ducking ?? true}
              onChange={(e) => void save({ music_ducking: e.target.checked })}
            />
            Приглушать под голосом
          </label>
          <Field label={`Плавное появление и затухание: ${(a.music_fade_s ?? 1.5).toFixed(1)} с`}>
            <input
              type="range"
              min={0}
              max={5}
              step={0.5}
              value={a.music_fade_s ?? 1.5}
              onChange={(e) => local({ music_fade_s: Number(e.target.value) })}
              onMouseUp={commit("music_fade_s")}
              onKeyUp={commit("music_fade_s")}
              onTouchEnd={commit("music_fade_s")}
            />
          </Field>
          <Field label="Начать трек с секунды" hint="Музыка зацикливается до конца ролика">
            <input
              type="number"
              min={0}
              max={600}
              step={1}
              value={a.music_start_s ?? 0}
              onChange={(e) => void save({ music_start_s: Math.max(0, Math.min(600, Number(e.target.value) || 0)) })}
            />
          </Field>
        </>
      )}
      {err && <div className="form-error">{err}</div>}
      <div className="muted small">Библиотека — только треки CC0. Для своих файлов используйте музыку, на которую у вас есть права.</div>
    </div>
  );
}
