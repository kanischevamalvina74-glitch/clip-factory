import { useCallback, useEffect, useRef, useState } from "react";
import {
  editorApi,
  fmtTime,
  type PlatformZone,
  type StudioProject,
} from "../../editorApi";
import { SafeOverlay } from "./safezones";
import { I, clamp } from "./shared";

// ======================================================================
// Плеер: кадр с сервера по времени (сразу после правки) или собранный предпросмотр со звуком
export function Player({
  id,
  t,
  total,
  playing,
  rate,
  volume,
  captionsOn,
  previewFresh,
  project,
  bust,
  onToggleCaptions,
  onT,
  onPlaying,
  onRate,
  onVolume,
  onBuildPreview,
  safeZone = null,
}: {
  id: string;
  t: number;
  total: number;
  playing: boolean;
  rate: number;
  volume: number;
  captionsOn: boolean;
  previewFresh: boolean;
  project: StudioProject;
  bust: string;
  onToggleCaptions: () => void;
  onT: (t: number) => void;
  onPlaying: (p: boolean) => void;
  onRate: (r: number) => void;
  onVolume: (v: number) => void;
  onBuildPreview: () => void;
  safeZone?: PlatformZone | null;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const [frameSrc, setFrameSrc] = useState<string | null>(null);
  const loadingFrame = useRef(false);
  const wantT = useRef(t);
  const [fit, setFit] = useState<"fit" | "100">("fit");
  const [size, setSize] = useState({ w: 250, h: 444 });
  const useVideo = previewFresh && !!project.preview_mtime;
  const pj = project.preview_job;
  const building = pj?.status === "queued" || pj?.status === "rendering";

  // размер кадра под окно
  useEffect(() => {
    const el = stageRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      if (fit === "100") {
        setSize({ w: 360, h: 640 });
        return;
      }
      const h = Math.max(200, r.height - 24);
      const w = Math.min(r.width - 24, (h * 9) / 16);
      setSize({ w: Math.round(w), h: Math.round((w * 16) / 9) });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit]);

  // кадр по времени: следующий запрашиваем, когда пришёл предыдущий
  const requestFrame = useCallback(
    (time: number) => {
      wantT.current = time;
      if (loadingFrame.current) return;
      loadingFrame.current = true;
      const url = editorApi.frameUrl(id, time, size.h > 600 ? 0.6 : 0.4, bust);
      const img = new Image();
      img.onload = img.onerror = () => {
        loadingFrame.current = false;
        setFrameSrc(url);
        if (Math.abs(wantT.current - time) > 0.02) requestFrame(wantT.current);
      };
      img.src = url;
    },
    [id, bust, size.h],
  );

  useEffect(() => {
    if (!useVideo) requestFrame(t);
  }, [t, useVideo, requestFrame]);

  // воспроизведение
  useEffect(() => {
    const v = videoRef.current;
    if (useVideo && v) {
      v.playbackRate = rate;
      v.volume = volume;
      if (playing) {
        if (Math.abs(v.currentTime - t) > 0.2) v.currentTime = t;
        void v.play().catch(() => onPlaying(false));
      } else v.pause();
      return;
    }
    if (!playing) return;
    let raf = 0;
    let last = performance.now();
    let cur = t >= total - 0.05 ? 0 : t;
    const step = (now: number) => {
      cur += ((now - last) / 1000) * rate;
      last = now;
      if (cur >= total) {
        onT(total);
        onPlaying(false);
        return;
      }
      onT(cur);
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
    // t намеренно не в зависимостях: таймер ведёт время сам
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, useVideo, rate, total]);

  useEffect(() => {
    const v = videoRef.current;
    if (v) v.volume = volume;
  }, [volume]);

  // перемотка, когда видео на паузе
  useEffect(() => {
    const v = videoRef.current;
    if (useVideo && v && !playing && Math.abs(v.currentTime - t) > 0.04) v.currentTime = t;
  }, [t, useVideo, playing]);

  const scrubRef = useRef<HTMLDivElement>(null);
  const scrubTo = (clientX: number) => {
    const r = scrubRef.current!.getBoundingClientRect();
    onT(clamp(((clientX - r.left) / r.width) * total, 0, total));
  };

  return (
    <section className="st-ctr" aria-label="Предпросмотр">
      <div className="st-row st-ctr-head">
        <span className="st-sm st-mu">Предпросмотр</span>
        <button className={"st-chip sm" + (captionsOn ? " on" : "")} onClick={onToggleCaptions} aria-pressed={captionsOn}>
          <I n="cap" size={14} />
          Авто-субтитры
        </button>
        <span className="st-f1" />
        {useVideo ? (
          <span className="st-xs st-mu">Видео со звуком</span>
        ) : building ? (
          <span className="st-xs st-mu">Собираю предпросмотр {Math.round((pj?.progress ?? 0) * 100)}%</span>
        ) : (
          <button className="st-chip" onClick={onBuildPreview} title="Быстрый рендер в малом разрешении — со звуком и точными длинами">
            <I n="play" size={12} />
            {project.preview_mtime ? "Обновить предпросмотр" : "Собрать предпросмотр"}
          </button>
        )}
        {pj?.status === "error" && !building && (
          <span className="st-xs" style={{ color: "#E5534B" }} title={pj.error ?? ""}>
            ошибка
          </span>
        )}
        <span className="st-chip">9:16</span>
        <button className="st-chip" onClick={() => setFit((f) => (f === "fit" ? "100" : "fit"))}>
          {fit === "fit" ? "Вписать" : "360 px"}
          <I n="down" size={12} />
        </button>
        <button
          className="st-btn sq gh s"
          aria-label="Во весь экран"
          onClick={() => stageRef.current?.querySelector<HTMLElement>(".st-frame")?.requestFullscreen?.()}
        >
          <I n="max" size={14} />
        </button>
      </div>
      <div className="st-stage" ref={stageRef}>
        <div className="st-frame" style={{ width: size.w, height: size.h }}>
          {useVideo ? (
            <video
              ref={videoRef}
              src={editorApi.videoUrl(id, "preview", project.preview_mtime ?? 0)}
              playsInline
              preload="auto"
              onTimeUpdate={(e) => playing && onT(e.currentTarget.currentTime)}
              onEnded={() => onPlaying(false)}
            />
          ) : frameSrc ? (
            <img src={frameSrc} alt="Кадр ролика" draggable={false} />
          ) : (
            <div className="st-center st-mu st-sm" style={{ height: "100%" }}>
              Рисую кадр…
            </div>
          )}
          {safeZone && <SafeOverlay zone={safeZone} />}
        </div>
      </div>
      <div className="st-ctl">
        <span className="st-tc">{fmtTime(t)}</span>
        <span className="st-tc st-mu2">/ {fmtTime(total)}</span>
        <div
          className="st-scrub st-f1"
          ref={scrubRef}
          role="slider"
          aria-label="Перемотка"
          aria-valuemin={0}
          aria-valuemax={total}
          aria-valuenow={t}
          tabIndex={0}
          onPointerDown={(e) => {
            onPlaying(false);
            (e.target as HTMLElement).setPointerCapture(e.pointerId);
            scrubTo(e.clientX);
          }}
          onPointerMove={(e) => e.buttons && scrubTo(e.clientX)}
        >
          <i style={{ width: `${total ? (t / total) * 100 : 0}%` }} />
          <b style={{ left: `${total ? (t / total) * 100 : 0}%` }} />
        </div>
        <button className="st-btn sq gh" aria-label="Кадр назад" onClick={() => onT(Math.max(0, t - 1 / 30))}>
          <I n="sb" />
        </button>
        <button className="st-play" aria-label={playing ? "Пауза" : "Играть"} onClick={() => onPlaying(!playing)}>
          <I n={playing ? "pause" : "play"} />
        </button>
        <button className="st-btn sq gh" aria-label="Кадр вперёд" onClick={() => onT(Math.min(total, t + 1 / 30))}>
          <I n="sf" />
        </button>
        <div className="st-f1" />
        <button className="st-xs st-mu st-link" onClick={() => onRate(rate === 1 ? 1.5 : rate === 1.5 ? 2 : rate === 2 ? 0.5 : 1)}>
          {rate}×
        </button>
        <div className="st-row st-g8 st-mu st-sm" title={useVideo ? "Громкость" : "Звук — в собранном предпросмотре"}>
          <I n="vol" />
          <input
            type="range"
            className="st-vol"
            min={0}
            max={1}
            step={0.05}
            value={volume}
            aria-label="Громкость"
            onChange={(e) => onVolume(Number(e.target.value))}
          />
        </div>
      </div>
    </section>
  );
}
