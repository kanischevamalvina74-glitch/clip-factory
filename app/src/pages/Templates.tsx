import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { editorApi } from "../editorApi";
import type { EditorMeta } from "../editorApi";
import { Icon } from "../icons";
import { Field, Modal } from "../ui";

type VideoTemplate = EditorMeta["templates"][number];
type SceneLayout = { id: string; name: string; description: string; base: boolean };

const LENGTHS = [15, 30, 45, 60];

/** Длина ролика по умолчанию — из «10–30 с» в описании шаблона: самая длинная из LENGTHS, что влезает. */
export function defaultLength(short: string): number {
  const m = short.match(/(\d+)\s*[–-]\s*(\d+)\s*с/);
  if (!m) return 30;
  const hi = Number(m[2]);
  const fit = LENGTHS.filter((l) => l <= hi);
  return fit.length ? fit[fit.length - 1] : LENGTHS[0];
}

export default function TemplatesPage({ onCreated }: { onCreated: () => void }) {
  const [meta, setMeta] = useState<EditorMeta | null>(null);
  const [layouts, setLayouts] = useState<SceneLayout[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [cat, setCat] = useState("all");
  const [pick, setPick] = useState<VideoTemplate | null>(null);

  useEffect(() => {
    editorApi
      .meta()
      .then(setMeta)
      .catch((e: Error) => setErr(e.message));
    api
      .templates()
      .then(setLayouts)
      .catch(() => undefined);
  }, []);

  const templates = meta?.templates ?? [];
  const usedCats = new Set(templates.map((g) => g.category));
  const cats = Object.entries(meta?.categories ?? {}).filter(([k]) => usedCats.has(k));
  const list = templates.filter((g) => cat === "all" || g.category === cat);

  return (
    <div className="page pad tpl-page">
      <h1>Шаблоны</h1>
      <p className="lead">
        Готовые основы роликов: формат, стиль субтитров и макеты сцен. Выберите шаблон — ИИ напишет сценарий на вашу
        тему, а в монтаже шаблон можно сменить.
      </p>
      {err && <div className="form-error">{err}</div>}

      <section className="tpl-section" aria-label="Шаблоны роликов">
        <div className="tpl-head">
          <h2>Шаблоны роликов</h2>
          <span className="muted small">{templates.length} шаблонов</span>
        </div>
        <div className="chips tpl-chips" role="group" aria-label="Категории">
          <button className={"chip" + (cat === "all" ? " on" : "")} aria-pressed={cat === "all"} onClick={() => setCat("all")}>
            Все
          </button>
          {cats.map(([k, v]) => (
            <button key={k} className={"chip" + (cat === k ? " on" : "")} aria-pressed={cat === k} onClick={() => setCat(k)}>
              {v}
            </button>
          ))}
        </div>
        <div className="tpl-grid">
          {list.map((g) => (
            <article key={g.id} className="tpl" aria-label={g.name}>
              <div className="tpl-thumb">
                <img src={editorApi.templatePreviewUrl(g.id)} alt={`Пример: ${g.name}`} loading="lazy" />
                {g.new && <span className="tpl-new">NEW</span>}
                <span className="tpl-cat">{g.category_name}</span>
              </div>
              <div className="tpl-body">
                <div className="tpl-name">{g.name}</div>
                <div className="faint small">{g.short}</div>
                {g.description && <p className="muted small">{g.description}</p>}
              </div>
              <button className="btn primary full" onClick={() => setPick(g)}>
                <Icon name="sparkle" size={14} />
                Создать ролик по шаблону
              </button>
            </article>
          ))}
        </div>
      </section>

      <section className="tpl-section" aria-label="Макеты сцен">
        <div className="tpl-head">
          <h2>Макеты сцен</h2>
          <span className="muted small">{layouts.length} макетов</span>
        </div>
        <p className="muted small">
          Каждая сцена ролика строится по одному из макетов. ИИ выбирает макет сам, в монтаже его можно сменить для любой
          сцены. Макеты с пометкой «из шаблона» ставят шаблоны роликов.
        </p>
        <div className="tpl-grid tpl-grid-scenes">
          {layouts.map((t) => (
            <article key={t.id} className="tpl" aria-label={t.name}>
              <div className="tpl-thumb">
                <img src={api.sceneTemplatePreviewUrl(t.id)} alt={`Макет: ${t.name}`} loading="lazy" />
                {!t.base && <span className="tpl-cat">из шаблона</span>}
              </div>
              <div className="tpl-body">
                <div className="tpl-name">{t.name}</div>
                <p className="muted small">{t.description}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      {pick && <CreateFromTemplate g={pick} onClose={() => setPick(null)} onCreated={onCreated} />}
    </div>
  );
}

function CreateFromTemplate({ g, onClose, onCreated }: { g: VideoTemplate; onClose: () => void; onCreated: () => void }) {
  const [theme, setTheme] = useState("");
  const [length, setLength] = useState(() => defaultLength(g.short));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const sent = useRef(false);
  const ok = theme.trim().length >= 2;

  async function go() {
    if (!ok || sent.current) return;
    sent.current = true;
    setBusy(true);
    setErr(null);
    try {
      await api.createSeries({ theme: theme.trim(), count: 1, length_s: length, template_id: g.id });
      onClose();
      onCreated();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
      sent.current = false;
    }
  }

  return (
    <Modal
      title={`Ролик по шаблону «${g.name}»`}
      onClose={onClose}
      foot={
        <>
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Отмена
          </button>
          <button className="btn primary" onClick={() => void go()} disabled={busy || !ok}>
            <Icon name="sparkle" />
            {busy ? "Создаю…" : "Создать ролик"}
          </button>
        </>
      }
    >
      <p className="muted">
        ИИ напишет сценарий на вашу тему в стиле «{g.name}» ({g.short}). Ролик появится в «Сериях», оттуда его можно открыть
        в монтаже.
      </p>
      <Field label="Тема ролика">
        <input
          value={theme}
          maxLength={500}
          autoFocus
          placeholder="Например: «Python или Java — что учить первым»"
          onChange={(e) => setTheme(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void go()}
        />
      </Field>
      <div className="field">
        <span className="field-label">Длина</span>
        <div className="chips" role="group" aria-label="Длина ролика">
          {LENGTHS.map((l) => (
            <button key={l} className={"chip" + (length === l ? " on" : "")} aria-pressed={length === l} onClick={() => setLength(l)}>
              {l} сек
            </button>
          ))}
        </div>
      </div>
      {err && <div className="form-error">{err}</div>}
    </Modal>
  );
}
