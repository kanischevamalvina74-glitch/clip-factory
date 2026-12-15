/**
 * Поля макетов «Карта шагов» (step_map) и «Сетка карточек» (card_grid) в редакторе сценария.
 *
 * Ядро требует 3–6 шагов и 2–6 карточек (core: script.Scene), поэтому при смене макета поля заполняются
 * заранее (из пунктов сцены), а кнопки «Убрать» и «Добавить» не дают выйти за пределы.
 */
import { useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "../icons";
import type { CardItem, Scene, StepPoint, TemplateId } from "../types";

export const STEP_MIN = 3;
export const STEP_MAX = 6;
export const CARD_MIN = 2;
export const CARD_MAX = 6;
// те же пределы длины, что в core/clipfactory/script.py
const STEP_TITLE_MAX = 48;
const STEP_SUB_MAX = 90;
const CARD_TITLE_MAX = 40;
const CARD_TEXT_MAX = 100;

/** «Заголовок — подпись» / «Заголовок: подпись» → [заголовок, подпись]. */
function splitPair(s: string): [string, string] {
  const m = s.trim().match(/^(.*?)(?:\s+[—–-]\s+|:\s+)(.+)$/);
  return m ? [m[1].trim(), m[2].trim()] : [s.trim(), ""];
}

/** Сцена с другим макетом. Для «Карты шагов» и «Сетки карточек» поля заполняются из пунктов сцены
 *  и добиваются до минимума, чтобы ядро приняло сценарий сразу. */
export function withTemplate(s: Scene, template: TemplateId): Scene {
  const items = (s.items ?? []).filter((x) => x.trim());
  if (template === "step_map" && !(s.steps && s.steps.length >= STEP_MIN)) {
    const steps: StepPoint[] = items.slice(0, STEP_MAX).map((x) => {
      const [title, subtitle] = splitPair(x);
      return { title, subtitle: subtitle || null };
    });
    while (steps.length < STEP_MIN) steps.push({ title: `Шаг ${steps.length + 1}`, subtitle: null });
    return { ...s, template, steps };
  }
  if (template === "card_grid" && !(s.cards && s.cards.length >= CARD_MIN)) {
    const cards: CardItem[] = items.slice(0, CARD_MAX).map((x) => {
      const [title, text] = splitPair(x);
      return { title, text: text || null, icon: null, image: null };
    });
    while (cards.length < CARD_MIN) cards.push({ title: `Карточка ${cards.length + 1}`, text: null, icon: "⭐", image: null });
    return { ...s, template, cards };
  }
  return { ...s, template };
}

export function StepsEditor({ steps, onChange }: { steps: StepPoint[]; onChange: (steps: StepPoint[]) => void }) {
  const set = (i: number, patch: Partial<StepPoint>) => onChange(steps.map((x, k) => (k === i ? { ...x, ...patch } : x)));
  return (
    <div className="layout-fields" role="group" aria-label="Шаги">
      <div className="row between">
        <span className="field-label">Шаги</span>
        <span className="faint small">
          {steps.length} из {STEP_MIN}–{STEP_MAX}
        </span>
      </div>
      {steps.map((st, i) => (
        <div key={i} className="layout-row">
          <span className="layout-num">{i + 1}</span>
          <div className="stack grow">
            <input
              value={st.title}
              maxLength={STEP_TITLE_MAX}
              aria-label={`Шаг ${i + 1}: название`}
              placeholder="Название шага"
              onChange={(e) => set(i, { title: e.target.value })}
            />
            <input
              value={st.subtitle ?? ""}
              maxLength={STEP_SUB_MAX}
              aria-label={`Шаг ${i + 1}: подпись`}
              placeholder="Подпись (необязательно)"
              onChange={(e) => set(i, { subtitle: e.target.value || null })}
            />
          </div>
          <button
            className="icon-btn"
            title="Убрать шаг"
            aria-label={`Убрать шаг ${i + 1}`}
            disabled={steps.length <= STEP_MIN}
            onClick={() => onChange(steps.filter((_, k) => k !== i))}
          >
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
      <button
        className="btn ghost small"
        disabled={steps.length >= STEP_MAX}
        onClick={() => onChange([...steps, { title: `Шаг ${steps.length + 1}`, subtitle: null }])}
      >
        <Icon name="plus" size={14} /> Шаг
      </button>
      <span className="field-hint">Шаги появляются по ходу озвучки — называйте их в том же порядке.</span>
    </div>
  );
}

export function CardsEditor({
  projectId,
  cards,
  onChange,
}: {
  projectId: string;
  cards: CardItem[];
  onChange: (cards: CardItem[]) => void;
}) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const target = useRef(0);
  const set = (i: number, patch: Partial<CardItem>) => onChange(cards.map((x, k) => (k === i ? { ...x, ...patch } : x)));

  async function upload(f: File | undefined) {
    if (!f) return;
    const i = target.current;
    setBusy(i);
    setErr(null);
    try {
      const r = await api.uploadCardImage(projectId, f);
      set(i, { image: r.path });
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  return (
    <div className="layout-fields" role="group" aria-label="Карточки">
      <div className="row between">
        <span className="field-label">Карточки</span>
        <span className="faint small">
          {cards.length} из {CARD_MIN}–{CARD_MAX}
        </span>
      </div>
      <input
        ref={fileRef}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        data-testid="card-image-file"
        onChange={(e) => void upload(e.target.files?.[0])}
      />
      {cards.map((c, i) => (
        <div key={i} className="layout-row">
          <input
            className="layout-icon"
            value={c.icon ?? ""}
            maxLength={16}
            aria-label={`Карточка ${i + 1}: эмодзи`}
            title="Эмодзи или фигура (star, circle…)"
            placeholder="🙂"
            disabled={!!c.image}
            onChange={(e) => set(i, { icon: e.target.value || null })}
          />
          <div className="stack grow">
            <input
              value={c.title}
              maxLength={CARD_TITLE_MAX}
              aria-label={`Карточка ${i + 1}: заголовок`}
              placeholder="Заголовок"
              onChange={(e) => set(i, { title: e.target.value })}
            />
            <input
              value={c.text ?? ""}
              maxLength={CARD_TEXT_MAX}
              aria-label={`Карточка ${i + 1}: текст`}
              placeholder="Короткий текст (необязательно)"
              onChange={(e) => set(i, { text: e.target.value || null })}
            />
            <div className="row gap-s">
              {c.image ? (
                <>
                  <span className="faint small">Картинка выбрана</span>
                  <button className="btn ghost small" onClick={() => set(i, { image: null })}>
                    Убрать картинку
                  </button>
                </>
              ) : (
                <button
                  className="btn ghost small"
                  disabled={busy !== null}
                  onClick={() => {
                    target.current = i;
                    fileRef.current?.click();
                  }}
                >
                  {busy === i ? "Загружаю…" : "Картинка вместо эмодзи"}
                </button>
              )}
            </div>
          </div>
          <button
            className="icon-btn"
            title="Убрать карточку"
            aria-label={`Убрать карточку ${i + 1}`}
            disabled={cards.length <= CARD_MIN}
            onClick={() => onChange(cards.filter((_, k) => k !== i))}
          >
            <Icon name="close" size={14} />
          </button>
        </div>
      ))}
      <button
        className="btn ghost small"
        disabled={cards.length >= CARD_MAX}
        onClick={() =>
          onChange([...cards, { title: `Карточка ${cards.length + 1}`, text: null, icon: "⭐", image: null }])
        }
      >
        <Icon name="plus" size={14} /> Карточка
      </button>
      {err && <div className="form-error">{err}</div>}
    </div>
  );
}
