import { useEffect, useState } from "react";
import { charApi } from "../../charApi";
import {
  type CharacterV2,
} from "../../charTypes";
import type { CharStyle, PhotoResult } from "../../types";
import { I } from "./shared";

/* ---------------- по фото (человек) ---------------- */
export function PhotoDialog({
  style,
  onClose,
  onApply,
}: {
  style: CharStyle;
  onClose: () => void;
  onApply: (c: CharacterV2) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [res, setRes] = useState<PhotoResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  async function analyze() {
    if (!file) return;
    setBusy(true);
    setErr(null);
    try {
      setRes(await charApi.fromPhoto(file, style));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const f = res?.features;
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Создать по фото">
        <div className="modal-head">
          Создать по фото
          <button className="cc-icon" onClick={onClose} title="Закрыть">
            <I n="x" s={14} />
          </button>
        </div>
        <div className="modal-body">
          <p className="muted small">
            Фото разбирается только на этом компьютере и не сохраняется. Определяются форма лица, тон кожи, цвет и
            длина волос, очки — приблизительно, дальше всё можно поправить.
          </p>
          <div className="photo-drop">
            {url && <img className="photo-prev" src={url} alt="Выбранное фото" />}
            <label className="btn small">
              <I n="img" s={14} /> {file ? "Другое фото" : "Выбрать фото"}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                hidden
                onChange={(e) => {
                  const x = e.target.files?.[0] ?? null;
                  setFile(x);
                  setRes(null);
                  if (url) URL.revokeObjectURL(url);
                  setUrl(x ? URL.createObjectURL(x) : null);
                }}
              />
            </label>
          </div>
          {res && !res.detected && <div className="form-error">{res.message}</div>}
          {f && (
            <dl className="feature-list">
              <dt>Форма лица</dt>
              <dd>{f.face_shape_label}</dd>
              <dt>Тон кожи</dt>
              <dd>
                <span className="feature-sw" style={{ background: f.skin }} /> {f.skin.toUpperCase()}
              </dd>
              <dt>Волосы</dt>
              <dd>
                {f.hair_color && <span className="feature-sw" style={{ background: f.hair_color }} />}
                {f.hair_length_label}
              </dd>
              <dt>Очки</dt>
              <dd>{f.glasses ? "есть" : "нет"}</dd>
            </dl>
          )}
          {err && <div className="form-error">{err}</div>}
        </div>
        <div className="modal-foot">
          <button className="btn ghost" onClick={onClose}>
            Отмена
          </button>
          {res?.character ? (
            <button className="btn primary" onClick={() => onApply(res.character as CharacterV2)}>
              Применить к персонажу
            </button>
          ) : (
            <button className="btn primary" disabled={!file || busy} onClick={() => void analyze()}>
              {busy ? "Анализ…" : "Анализировать"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
