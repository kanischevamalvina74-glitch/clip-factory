import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Icon } from "../icons";
import { CAMERAS, storyboardApi } from "../storyboardApi";
import type {
  Camera,
  RowTiming,
  Storyboard,
  StoryboardReport,
  StoryRow,
} from "../storyboardApi";
import type { Character, Project } from "../types";
import { Modal } from "../ui";
import "../storyboard.css";

const PLACEHOLDER = `«Я сломала прод в 2 часа ночи» (30 сек)
Сек | Визуал | Действие Аси | Текст (озвучка) | Титр на экране
0–2 | Тёмная комната, красная ошибка крупно | Сидит, рука у лба | «Я сломала прод в 2 часа ночи» | Я СЛОМАЛА ПРОД
…
CTA: «Расскажи в комментах свой самый дорогой баг». Цель: охват + вовлечение.`;

const STATUS_CLASS: Record<RowTiming["status"], string> = {
  ok: "sb-ok",
  faster: "sb-warn",
  too_long: "sb-bad",
  silent: "sb-muted",
};

const fmt = (n: number) => String(Math.round(n * 100) / 100).replace(".", ",");

/**
 * «Вставить раскадровку»: текст таблицы → разбор (правила, если нужно — модель) → таблица, которую можно
 * поправить → ролик (серия из одного ролика со сценарием по строкам) или «Сохранить как скил».
 */
export function StoryboardDialog({
  initial,
  skillId,
  onClose,
  onCreated,
}: {
  initial?: StoryboardReport | null;
  skillId?: string | null;
  onClose: () => void;
  onCreated: (p: Project) => void;
}) {
  const [step, setStep] = useState<"text" | "preview">(
    initial ? "preview" : "text",
  );
  const [text, setText] = useState(initial?.raw ?? initial?.text ?? "");
  const [report, setReport] = useState<StoryboardReport | null>(
    initial ?? null,
  );
  const [sb, setSb] = useState<Storyboard | null>(initial?.storyboard ?? null);
  const [timing, setTiming] = useState<RowTiming[]>(initial?.timing ?? []);
  const [warnings, setWarnings] = useState<string[]>(initial?.warnings ?? []);
  const [chars, setChars] = useState<Character[]>([]);
  const [charId, setCharId] = useState<string>(
    initial?.character_match?.id ?? "",
  );
  const [live, setLive] = useState(true);
  const [engine, setEngine] = useState<"flux2_klein" | "sd15">("flux2_klein");
  const [busy, setBusy] = useState<null | "parse" | "create" | "skill">(null);
  const [err, setErr] = useState<string | null>(null);
  const [skillName, setSkillName] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const dirty = useRef(false);

  useEffect(() => {
    api
      .characters()
      .then(setChars)
      .catch(() => undefined);
  }, []);

  // правки в таблице — перепроверка окон и оценки голоса (с задержкой, чтобы не дёргать ядро на каждую букву)
  useEffect(() => {
    if (!sb || !dirty.current) return;
    const t = window.setTimeout(() => {
      storyboardApi
        .check(sb)
        .then((r) => {
          setTiming(r.timing);
          setWarnings(r.warnings);
        })
        .catch(() => undefined);
    }, 400);
    return () => window.clearTimeout(t);
  }, [sb]);

  async function parse() {
    setBusy("parse");
    setErr(null);
    try {
      const r = await storyboardApi.parse(text);
      setReport(r);
      setSb(r.storyboard);
      setTiming(r.timing);
      setWarnings(r.warnings);
      if (r.character_match) setCharId(r.character_match.id);
      dirty.current = false;
      setStep("preview");
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  function edit(patch: Partial<Storyboard>) {
    dirty.current = true;
    setSb((cur) => (cur ? { ...cur, ...patch } : cur));
  }

  function editRow(i: number, patch: Partial<StoryRow>) {
    dirty.current = true;
    setSb((cur) =>
      cur
        ? {
            ...cur,
            rows: cur.rows.map((r, k) => (k === i ? { ...r, ...patch } : r)),
          }
        : cur,
    );
  }

  async function create() {
    if (!sb) return;
    setBusy("create");
    setErr(null);
    try {
      const p = await storyboardApi.create({
        storyboard: sb,
        character_id: charId || null,
        live,
        engine,
        skill_id: skillId ?? null,
      });
      onCreated(p);
      onClose();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(null);
    }
  }

  async function saveSkill() {
    if (!sb || skillName === null) return;
    setBusy("skill");
    setErr(null);
    try {
      const s = await storyboardApi.skillFromStoryboard(
        skillName.trim() || sb.title,
        sb,
      );
      setSaved(`Скил «${s.name}» сохранён — он есть в разделе «Скилы».`);
      setSkillName(null);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const total = sb ? Math.max(...sb.rows.map((r) => r.end)) : 0;
  const foot =
    step === "text" ? (
      <>
        <button className="btn ghost" onClick={onClose}>
          Отмена
        </button>
        <button
          className="btn primary"
          disabled={!text.trim() || busy !== null}
          onClick={() => void parse()}
        >
          {busy === "parse" ? "Разбираю…" : "Разобрать"}
        </button>
      </>
    ) : (
      <>
        <button
          className="btn ghost"
          onClick={() => setStep("text")}
          disabled={busy !== null}
        >
          К тексту
        </button>
        <button
          className="btn"
          onClick={() => setSkillName(sb?.title ?? "")}
          disabled={busy !== null}
        >
          <Icon name="skills" size={14} />
          Сохранить как скил
        </button>
        <button
          className="btn primary"
          onClick={() => void create()}
          disabled={!sb || busy !== null}
        >
          {busy === "create" ? "Создаю…" : "Создать ролик"}
        </button>
      </>
    );

  return (
    <Modal title="Раскадровка" onClose={onClose} foot={foot} wide>
      {step === "text" && (
        <>
          <p className="muted small">
            Вставьте раскадровку: первая строка — название и длина, дальше
            строки «секунды | визуал | действие | озвучка | титр». Колонки —
            через «|», табуляцию или с новой строки. Строки, разорванные при
            копировании, склеятся.
          </p>
          <textarea
            className="sb-text"
            aria-label="Текст раскадровки"
            value={text}
            placeholder={PLACEHOLDER}
            onChange={(e) => setText(e.target.value)}
          />
        </>
      )}
      {step === "preview" && sb && (
        <>
          {report?.method === "llm" && (
            <div className="banner">
              Таблицу разобрала модель — проверьте строки перед созданием
              ролика.
            </div>
          )}
          <div className="sb-meta">
            <label>
              <span>Название</span>
              <input
                aria-label="Название ролика"
                value={sb.title}
                onChange={(e) => edit({ title: e.target.value })}
              />
            </label>
            <label>
              <span>Персонаж</span>
              <select
                aria-label="Персонаж"
                value={charId}
                onChange={(e) => setCharId(e.target.value)}
              >
                <option value="">
                  {sb.character
                    ? `«${sb.character}» не найден — без персонажа`
                    : "Без персонажа"}
                </option>
                {chars.map((c) => (
                  <option key={c.id ?? c.name} value={c.id ?? ""}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Призыв (CTA)</span>
              <input
                aria-label="Призыв"
                value={sb.cta}
                onChange={(e) => edit({ cta: e.target.value })}
              />
            </label>
            <label>
              <span>Цель</span>
              <input
                aria-label="Цель"
                value={sb.goal}
                onChange={(e) => edit({ goal: e.target.value })}
              />
            </label>
            <label>
              <span>Пометка в конце</span>
              <input
                aria-label="Пометка в конце"
                value={sb.disclaimer}
                placeholder="Ася — цифровой персонаж"
                onChange={(e) => edit({ disclaimer: e.target.value })}
              />
            </label>
          </div>
          <div className="sb-scroll">
            <table className="sb-table">
              <thead>
                <tr>
                  <th>Сек</th>
                  <th>Визуал</th>
                  <th>Действие</th>
                  <th>Текст (озвучка)</th>
                  <th>Титр на экране</th>
                  <th>Камера</th>
                </tr>
              </thead>
              <tbody>
                {sb.rows.map((r, i) => (
                  <tr key={i}>
                    <td className="sb-time">
                      <input
                        type="number"
                        step="0.5"
                        min="0"
                        aria-label={`Начало, строка ${i + 1}`}
                        value={r.start}
                        onChange={(e) =>
                          editRow(i, { start: Number(e.target.value) })
                        }
                      />
                      <span>–</span>
                      <input
                        type="number"
                        step="0.5"
                        min="0"
                        aria-label={`Конец, строка ${i + 1}`}
                        value={r.end}
                        onChange={(e) =>
                          editRow(i, { end: Number(e.target.value) })
                        }
                      />
                    </td>
                    <td>
                      <textarea
                        aria-label={`Визуал, строка ${i + 1}`}
                        value={r.visual}
                        onChange={(e) => editRow(i, { visual: e.target.value })}
                      />
                    </td>
                    <td>
                      <textarea
                        aria-label={`Действие, строка ${i + 1}`}
                        value={r.action}
                        onChange={(e) => editRow(i, { action: e.target.value })}
                      />
                    </td>
                    <td>
                      <textarea
                        aria-label={`Озвучка, строка ${i + 1}`}
                        value={r.voiceover}
                        placeholder="— без голоса"
                        onChange={(e) =>
                          editRow(i, { voiceover: e.target.value })
                        }
                      />
                      {timing[i] && (
                        <div
                          className={
                            "sb-timing " + STATUS_CLASS[timing[i].status]
                          }
                        >
                          {timing[i].message}
                        </div>
                      )}
                    </td>
                    <td>
                      <textarea
                        aria-label={`Титр, строка ${i + 1}`}
                        value={r.caption}
                        onChange={(e) =>
                          editRow(i, { caption: e.target.value })
                        }
                      />
                    </td>
                    <td>
                      <select
                        aria-label={`Камера, строка ${i + 1}`}
                        value={r.camera}
                        onChange={(e) =>
                          editRow(i, { camera: e.target.value as Camera })
                        }
                      >
                        {(Object.keys(CAMERAS) as Camera[]).map((c) => (
                          <option key={c} value={c}>
                            {CAMERAS[c]}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="sb-options">
            <span className="muted small">
              {sb.rows.length} сцен · {fmt(total)} с
              {sb.duration_s ? ` (по заголовку — ${fmt(sb.duration_s)} с)` : ""}
            </span>
            <label className="sb-check">
              <input
                type="checkbox"
                checked={live}
                onChange={(e) => setLive(e.target.checked)}
              />
              «Живые сцены»: кадры по «Визуалу» с персонажем
            </label>
            {live && (
              <select
                aria-label="Качество кадров"
                value={engine}
                onChange={(e) => setEngine(e.target.value as "sd15")}
              >
                <option value="flux2_klein">
                  Высокое качество (FLUX.2 klein)
                </option>
                <option value="sd15">Быстро (SD 1.5)</option>
              </select>
            )}
          </div>
          {warnings.length > 0 && (
            <ul className="sb-warnings" aria-label="Предупреждения">
              {warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}
          {skillName !== null && (
            <div className="sb-skill-save">
              <input
                aria-label="Название скила"
                value={skillName}
                placeholder="Название скила"
                onChange={(e) => setSkillName(e.target.value)}
              />
              <button
                className="btn primary small"
                disabled={busy !== null}
                onClick={() => void saveSkill()}
              >
                {busy === "skill" ? "Сохраняю…" : "Сохранить"}
              </button>
              <button
                className="btn ghost small"
                onClick={() => setSkillName(null)}
              >
                Отмена
              </button>
            </div>
          )}
          {saved && <div className="banner ok">{saved}</div>}
        </>
      )}
      {err && <div className="banner error">{err}</div>}
    </Modal>
  );
}
