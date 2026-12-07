import { useEffect, useState } from "react";
import { editorApi, fmtTime, type CoverSettings } from "../../editorApi";
import { I, Seg } from "./shared";

const DEFAULT: CoverSettings = {
  title: null,
  t: null,
  style: "plate",
  position: "center",
};

/** Обложка ролика: кадр из видео + крупный заголовок. Сохраняется в настройках монтажа. */
export function CoverPanel({
  id,
  cover,
  defaultTitle,
  t,
  bust,
  onCover,
}: {
  id: string;
  cover: CoverSettings | undefined;
  defaultTitle: string;
  t: number;
  bust: string;
  onCover: (c: CoverSettings) => void;
}) {
  const c = { ...DEFAULT, ...(cover ?? {}) };
  const [title, setTitle] = useState(c.title ?? "");
  useEffect(() => setTitle(c.title ?? ""), [c.title]);
  const set = (patch: Partial<CoverSettings>) => onCover({ ...c, ...patch });
  const commitTitle = () => {
    const v = title.trim();
    if ((v || null) !== c.title) set({ title: v || null });
  };
  return (
    <div className="st-col st-g12">
      <div className="st-row">
        <span className="st-b st-f1">Обложка</span>
        <span className="st-xs st-mu">1080×1920</span>
      </div>
      <img
        src={editorApi.coverUrl(id, 0.3, bust)}
        alt="Обложка ролика"
        style={{
          width: 150,
          alignSelf: "center",
          borderRadius: 6,
          aspectRatio: "9 / 16",
          background: "#0c0e14",
        }}
      />
      <label className="st-col st-g4">
        <span className="st-xs st-mu">Заголовок</span>
        <input
          className="st-input"
          value={title}
          placeholder={defaultTitle}
          maxLength={90}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={commitTitle}
          onKeyDown={(e) => e.key === "Enter" && commitTitle()}
        />
      </label>
      <Seg
        value={c.style}
        options={[
          ["plate", "Плашка"],
          ["outline", "Обводка"],
          ["clean", "Тень"],
        ]}
        onChange={(v) => set({ style: v })}
      />
      <Seg
        value={c.position}
        options={[
          ["top", "Сверху"],
          ["center", "Центр"],
          ["bottom", "Снизу"],
        ]}
        onChange={(v) => set({ position: v })}
      />
      <div className="st-row st-g8">
        <span className="st-sm st-f1">
          Кадр: {c.t === null ? "первая сцена" : fmtTime(c.t)}
        </span>
        <button
          className="st-btn s"
          onClick={() => set({ t: Math.round(t * 100) / 100 })}
        >
          Взять кадр {fmtTime(t)}
        </button>
      </div>
      <span className="st-xs st-mu">
        Заголовок стоит в центре 3:4 — так его видно и в сетке профиля
        Instagram. Если выбрана площадка, он не заходит под её интерфейс.
      </span>
      <a
        className="st-btn s"
        href={editorApi.coverUrl(id, 1, bust, true)}
        download
      >
        <I n="dl" size={14} />
        Скачать JPG
      </a>
    </div>
  );
}
