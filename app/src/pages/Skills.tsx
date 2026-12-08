import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { Icon } from "../icons";
import { storyboardApi } from "../storyboardApi";
import type { Beat, Skill, StoryboardReport } from "../storyboardApi";
import type { Character, Project } from "../types";
import { ConfirmDialog, Modal } from "../ui";
import { StoryboardDialog } from "./StoryboardImport";
import "../storyboard.css";

const LENGTHS = [15, 30, 45, 60];

const EMPTY: Skill = {
  id: "",
  name: "",
  description: "",
  goal: ["охват"],
  beats: [
    { name: "Хук", duration_s: 3, hint: "" },
    { name: "Суть", duration_s: 20, hint: "" },
    { name: "Призыв", duration_s: 5, hint: "" },
  ],
  tone: [],
  caption_style: "",
  cta_patterns: [],
  example: "",
  template_id: null,
  builtin: false,
};

const lines = (s: string) =>
  s
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);

/**
 * «Скилы» — рецепты роликов: модель пишет по скилу раскадровку в формате таблицы, дальше — тот же предпросмотр,
 * что у «Вставить раскадровку». Встроенные скилы только копируются, свои — меняются и удаляются.
 */
export default function SkillsPage({
  onOpen,
}: {
  onOpen: (id: string) => void;
}) {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [templates, setTemplates] = useState<{ id: string; name: string }[]>(
    [],
  );
  const [chars, setChars] = useState<Character[]>([]);
  const [picked, setPicked] = useState<string>("fakap");
  const [topic, setTopic] = useState("");
  const [charName, setCharName] = useState("");
  const [length, setLength] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState<Skill | null>(null);
  const [deleting, setDeleting] = useState<Skill | null>(null);
  const [result, setResult] = useState<StoryboardReport | null>(null);
  const [importOpen, setImportOpen] = useState(false);

  const load = useCallback(() => {
    storyboardApi
      .skills()
      .then((r) => {
        setSkills(r.skills);
        setTemplates(r.templates);
      })
      .catch((e: Error) => setErr(e.message));
  }, []);

  useEffect(() => {
    load();
    api
      .characters()
      .then(setChars)
      .catch(() => undefined);
  }, [load]);

  const current = skills.find((s) => s.id === picked) ?? null;

  async function generate() {
    if (!current || topic.trim().length < 2) return;
    setBusy(true);
    setErr(null);
    try {
      const r = await storyboardApi.generate(current.id, {
        topic: topic.trim(),
        character: charName || undefined,
        length_s: length ?? undefined,
      });
      setResult(r);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function duplicate(s: Skill) {
    setErr(null);
    try {
      const c = await storyboardApi.duplicateSkill(s.id);
      load();
      setEditing(c);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  const opened = (p: Project) => onOpen(p.id);

  return (
    <div className="page pad">
      <header className="page-head">
        <h1>Скилы</h1>
        <button className="btn" onClick={() => setImportOpen(true)}>
          <Icon name="storyboard" size={14} />
          Вставить раскадровку
        </button>
        <button
          className="btn"
          onClick={() =>
            setEditing({ ...EMPTY, beats: EMPTY.beats.map((b) => ({ ...b })) })
          }
        >
          <Icon name="plus" size={14} />
          Новый скил
        </button>
      </header>
      <p className="lead">
        Скил — рецепт ролика: структура по секундам, тон, титры и призыв.
        Выберите скил, тему и персонажа — модель напишет раскадровку, вы
        поправите её в таблице и создадите ролик.
      </p>

      <div className="skills-gen">
        <div className="row">
          <select
            aria-label="Скил"
            value={picked}
            onChange={(e) => setPicked(e.target.value)}
          >
            {skills.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <input
            className="topic"
            aria-label="Тема ролика"
            placeholder="Тема: например, «как я удалил базу на проде»"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void generate();
            }}
          />
        </div>
        <div className="row">
          <select
            aria-label="Персонаж скила"
            value={charName}
            onChange={(e) => setCharName(e.target.value)}
          >
            <option value="">Персонаж: без имени</option>
            {chars.map((c) => (
              <option key={c.id ?? c.name} value={c.name}>
                Персонаж: {c.name}
              </option>
            ))}
          </select>
          <div className="chips">
            <button
              className={"chip" + (length === null ? " on" : "")}
              onClick={() => setLength(null)}
            >
              Как в скиле{current?.length_s ? ` · ${current.length_s} с` : ""}
            </button>
            {LENGTHS.map((n) => (
              <button
                key={n}
                className={"chip" + (length === n ? " on" : "")}
                onClick={() => setLength(n)}
              >
                {n} с
              </button>
            ))}
          </div>
          <button
            className="btn primary"
            disabled={busy || !current || topic.trim().length < 2}
            onClick={() => void generate()}
          >
            <Icon name="sparkle" />
            {busy ? "Пишу раскадровку…" : "Написать раскадровку"}
          </button>
        </div>
        {err && <div className="form-error">{err}</div>}
      </div>

      <div className="skills-grid">
        {skills.map((s) => (
          <div
            key={s.id}
            className={"skill-card" + (s.id === picked ? " on" : "")}
          >
            <div className="skill-name">{s.name}</div>
            <div className="muted small">{s.description}</div>
            <div className="skill-tags">
              {s.goal.map((g) => (
                <span key={g} className="skill-tag">
                  {g}
                </span>
              ))}
              <span className="skill-tag">
                {s.beats.length} битов ·{" "}
                {s.length_s ?? s.beats.reduce((a, b) => a + b.duration_s, 0)} с
              </span>
              {s.builtin && <span className="skill-tag">встроенный</span>}
            </div>
            <div className="skill-actions">
              <button
                className="btn small"
                onClick={() => setPicked(s.id)}
                aria-label={`Выбрать «${s.name}»`}
              >
                Выбрать
              </button>
              <button
                className="btn ghost small"
                onClick={() => void duplicate(s)}
                aria-label={`Дублировать «${s.name}»`}
              >
                <Icon name="duplicate" size={12} />
                Дублировать
              </button>
              {!s.builtin && (
                <>
                  <button
                    className="btn ghost small"
                    onClick={() => setEditing(s)}
                    aria-label={`Изменить «${s.name}»`}
                  >
                    Изменить
                  </button>
                  <button
                    className="btn ghost small"
                    onClick={() => setDeleting(s)}
                    aria-label={`Удалить «${s.name}»`}
                  >
                    <Icon name="trash" size={12} />
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>

      {editing && (
        <SkillEditor
          skill={editing}
          templates={templates}
          onClose={() => setEditing(null)}
          onSaved={(s) => {
            setEditing(null);
            setPicked(s.id);
            load();
          }}
        />
      )}
      {deleting && (
        <ConfirmDialog
          title="Удалить скил?"
          text={`Скил «${deleting.name}» удалится. Ролики, сделанные по нему, останутся.`}
          confirm="Удалить"
          onClose={() => setDeleting(null)}
          onConfirm={async () => {
            await storyboardApi.deleteSkill(deleting.id);
            if (picked === deleting.id) setPicked("fakap");
            load();
          }}
        />
      )}
      {result && (
        <StoryboardDialog
          initial={result}
          skillId={result.skill_id ?? picked}
          onClose={() => {
            setResult(null);
            load();
          }}
          onCreated={opened}
        />
      )}
      {importOpen && (
        <StoryboardDialog
          onClose={() => {
            setImportOpen(false);
            load();
          }}
          onCreated={opened}
        />
      )}
    </div>
  );
}

export function SkillEditor({
  skill,
  templates,
  onClose,
  onSaved,
}: {
  skill: Skill;
  templates: { id: string; name: string }[];
  onClose: () => void;
  onSaved: (s: Skill) => void;
}) {
  const [s, setS] = useState<Skill>(skill);
  const [goal, setGoal] = useState(skill.goal.join(", "));
  const [tone, setTone] = useState(skill.tone.join("\n"));
  const [cta, setCta] = useState(skill.cta_patterns.join("\n"));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const setBeat = (i: number, patch: Partial<Beat>) =>
    setS((cur) => ({
      ...cur,
      beats: cur.beats.map((b, k) => (k === i ? { ...b, ...patch } : b)),
    }));

  async function save() {
    setBusy(true);
    setErr(null);
    const body: Skill = {
      ...s,
      goal: goal
        .split(/[,;\n]+/)
        .map((x) => x.trim())
        .filter(Boolean),
      tone: lines(tone),
      cta_patterns: lines(cta),
    };
    try {
      onSaved(
        s.id
          ? await storyboardApi.saveSkill(body)
          : await storyboardApi.createSkill(body),
      );
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal
      title={s.id ? "Изменить скил" : "Новый скил"}
      onClose={onClose}
      wide
      foot={
        <>
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Отмена
          </button>
          <button
            className="btn primary"
            onClick={() => void save()}
            disabled={busy || !s.name.trim() || s.beats.length === 0}
          >
            {busy ? "Сохраняю…" : "Сохранить"}
          </button>
        </>
      }
    >
      <div className="skill-form">
        <label>
          Название
          <input
            aria-label="Название"
            value={s.name}
            onChange={(e) => setS({ ...s, name: e.target.value })}
          />
        </label>
        <label>
          Описание
          <textarea
            aria-label="Описание"
            value={s.description}
            onChange={(e) => setS({ ...s, description: e.target.value })}
          />
        </label>
        <label>
          Цель (через запятую: охват, вовлечение, продажи…)
          <input
            aria-label="Цель скила"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
          />
        </label>
        <div>
          <div className="muted small">
            Структура: биты по порядку, секунды и что происходит
          </div>
          {s.beats.map((b, i) => (
            <div className="skill-beat" key={i}>
              <input
                aria-label={`Бит ${i + 1}`}
                value={b.name}
                onChange={(e) => setBeat(i, { name: e.target.value })}
              />
              <input
                aria-label={`Секунды бита ${i + 1}`}
                type="number"
                min="1"
                max="60"
                value={b.duration_s}
                onChange={(e) =>
                  setBeat(i, { duration_s: Number(e.target.value) })
                }
              />
              <input
                aria-label={`Что происходит в бите ${i + 1}`}
                value={b.hint}
                onChange={(e) => setBeat(i, { hint: e.target.value })}
              />
              <button
                className="icon-btn"
                aria-label={`Убрать бит ${i + 1}`}
                onClick={() =>
                  setS({ ...s, beats: s.beats.filter((_, k) => k !== i) })
                }
              >
                <Icon name="close" />
              </button>
            </div>
          ))}
          <button
            className="btn ghost small"
            disabled={s.beats.length >= 12}
            onClick={() =>
              setS({
                ...s,
                beats: [...s.beats, { name: "Бит", duration_s: 4, hint: "" }],
              })
            }
          >
            <Icon name="plus" size={12} />
            Добавить бит
          </button>
        </div>
        <label>
          Правила тона (по одному в строке)
          <textarea
            aria-label="Правила тона"
            value={tone}
            onChange={(e) => setTone(e.target.value)}
          />
        </label>
        <label>
          Стиль титров
          <input
            aria-label="Стиль титров"
            value={s.caption_style}
            onChange={(e) => setS({ ...s, caption_style: e.target.value })}
          />
        </label>
        <label>
          Варианты призыва (по одному в строке)
          <textarea
            aria-label="Варианты призыва"
            value={cta}
            onChange={(e) => setCta(e.target.value)}
          />
        </label>
        <label>
          Шаблон галереи для роликов без «Живых сцен»
          <select
            aria-label="Шаблон галереи"
            value={s.template_id ?? ""}
            onChange={(e) =>
              setS({ ...s, template_id: e.target.value || null })
            }
          >
            <option value="">Без шаблона</option>
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Пример раскадровки
          <textarea
            className="example"
            aria-label="Пример раскадровки"
            value={s.example}
            onChange={(e) => setS({ ...s, example: e.target.value })}
          />
        </label>
      </div>
      {err && <div className="banner error">{err}</div>}
    </Modal>
  );
}
