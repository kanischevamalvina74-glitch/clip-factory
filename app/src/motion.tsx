// «Моушн» в интерфейсе: готовность движка с кнопкой установки (как на экране «Модули»),
// раздел настроек (выбор движка, пример на 3 секунды, лицензии, «Пресеты моушна»).
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import {
  cancelModuleInstall,
  fetchModule,
  installModule,
  moduleInstallState,
  type ModuleInfo,
  type ModuleInstallState,
} from "./desktop";
import {
  ENGINE_LABEL,
  REMOTION_NOTE,
  motionApi,
  type MotionPreset,
  type MotionStatus,
  type MotionTestState,
} from "./motionApi";
import type { MotionEngine, MotionSettings } from "./types";
import { Field } from "./ui";

/** Статус выбранного движка и кнопка «Установить» — тот же модуль и установщик, что на экране «Модули». */
export function MotionEngineInstall({
  engine,
  onReady,
  compact = false,
}: {
  engine: Exclude<MotionEngine, "off">;
  onReady?: () => void;
  compact?: boolean;
}) {
  const id = `motion-${engine}`;
  const [mod, setMod] = useState<ModuleInfo | null>(null);
  const [inst, setInst] = useState<ModuleInstallState | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const running = inst?.status === "running" && inst.module === id;

  // onReady часто приходит как стрелочная функция: держим её в ref, чтобы
  // не перезапускать загрузку на каждом рендере родителя, и зовём её только
  // при переходе «не установлен → установлен» (иначе бесконечный цикл запросов).
  const onReadyRef = useRef(onReady);
  onReadyRef.current = onReady;
  const wasInstalled = useRef<boolean | null>(null);
  const load = useCallback(
    (refresh = false) =>
      fetchModule(id, refresh)
        .then((m) => {
          setMod(m);
          setErr(null);
          if (m.installed && wasInstalled.current === false) onReadyRef.current?.();
          wasInstalled.current = m.installed;
        })
        .catch((e: Error) => setErr(e.message)),
    [id],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!running) return;
    const h = window.setInterval(() => {
      void moduleInstallState()
        .then((s) => {
          setInst(s);
          if (s.status !== "running") void load(true);
        })
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(h);
  }, [running, load]);

  async function install() {
    setErr(null);
    try {
      setInst(await installModule(id));
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  if (!mod) return err ? <div className="form-error">{err}</div> : null;
  if (mod.installed) return compact ? null : <div className="ok-msg">{ENGINE_LABEL[engine]} готов к работе.</div>;
  const blocked = mod.install?.blocked;
  return (
    <div className="card" style={{ marginTop: 8 }} data-testid="motion-install">
      <div className="card-body">
        <div className="card-title">{mod.name}</div>
        <div className="card-meta">
          {mod.purpose}
          {mod.size_hint ? ` · ${mod.size_hint}` : ""}
        </div>
        {blocked ? (
          <div className="form-error">{blocked}</div>
        ) : (
          <div className="muted small">Модуль не установлен: без него ролик собирается как раньше.</div>
        )}
        {running && (
          <div className="small muted">
            {inst.steps > 1 && `Шаг ${inst.step} из ${inst.steps}. `}
            {inst.message}
          </div>
        )}
        {inst?.module === id && inst.status === "error" && <div className="form-error">{inst.error}</div>}
        {err && <div className="form-error">{err}</div>}
        <div className="row gap">
          {mod.install?.auto_install && (
            <button className="btn small primary" disabled={running} onClick={() => void install()}>
              {running ? "Устанавливаю…" : `Установить${mod.size_hint ? ` (${mod.size_hint})` : ""}`}
            </button>
          )}
          {running && (
            <button className="btn small ghost" onClick={() => void cancelModuleInstall().then(setInst)}>
              Отменить
            </button>
          )}
          {!running && (
            <button className="btn small ghost" onClick={() => void load(true)}>
              Проверить снова
            </button>
          )}
        </div>
        {blocked && mod.docs_url && (
          <div className="faint small">
            Node.js: <a href="https://nodejs.org/en/download" target="_blank" rel="noreferrer">nodejs.org</a>
          </div>
        )}
      </div>
    </div>
  );
}

function TestBlock({ status, onDone }: { status: MotionStatus; onDone: () => void }) {
  const [st, setSt] = useState<MotionTestState>(status.test);
  const [err, setErr] = useState<string | null>(null);
  const running = st.status === "running";
  useEffect(() => {
    if (!running) return;
    const h = window.setInterval(() => {
      void motionApi
        .testState()
        .then((s) => {
          setSt(s);
          if (s.status !== "running") onDone();
        })
        .catch(() => undefined);
    }, 1000);
    return () => window.clearInterval(h);
  }, [running, onDone]);
  async function start() {
    setErr(null);
    try {
      setSt(await motionApi.startTest());
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <>
      <div className="row gap">
        <button className="btn small ghost" disabled={running || !status.ready} onClick={() => void start()}>
          {running ? `Рисую пример… ${Math.round(st.progress * 100)}%` : "Проверить на примере (3 с)"}
        </button>
      </div>
      {err && <div className="form-error">{err}</div>}
      {st.status === "error" && <div className="form-error">{st.error}</div>}
      {st.status === "done" && (
        <>
          <div className="muted small">Пример готов за {st.seconds ?? "?"} с.</div>
          <video src={motionApi.testVideoUrl(st.seconds ?? 0)} controls muted style={{ width: 180, borderRadius: 8 }} />
        </>
      )}
    </>
  );
}

function PresetsBlock() {
  const [items, setItems] = useState<MotionPreset[]>([]);
  const [notice, setNotice] = useState("");
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    void motionApi
      .presets()
      .then((r) => {
        setItems(r.items);
        setNotice(r.notice);
      })
      .catch(() => undefined);
  }, []);
  async function get(id: string) {
    setBusy(id);
    setErr(null);
    try {
      const it = await motionApi.fetchPreset(id);
      setItems((xs) => xs.map((x) => (x.id === id ? it : x)));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  }
  async function remove(id: string) {
    try {
      setItems((await motionApi.removePreset(id)).items);
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  if (!items.length) return null;
  return (
    <>
      <h4 style={{ margin: "12px 0 4px" }}>Пресеты моушна</h4>
      <div className="muted small">
        Сторонние наборы приёмов анимации — для чтения и своих экспериментов. {notice}
      </div>
      <label className="row gap small" style={{ alignItems: "center" }}>
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        Скачиваю только для личного использования
      </label>
      {items.map((p) => (
        <div key={p.id} className="row gap small" style={{ alignItems: "center" }}>
          <span className="st-f1">
            {p.name} ·{" "}
            <a href={p.repo} target="_blank" rel="noreferrer">
              источник
            </a>
            {p.downloaded ? " · скачан" : ""}
          </span>
          {p.downloaded ? (
            <button className="btn small ghost" onClick={() => void remove(p.id)}>
              Удалить
            </button>
          ) : (
            <button className="btn small ghost" disabled={!agree || busy === p.id} onClick={() => void get(p.id)}>
              {busy === p.id ? "Скачиваю…" : "Скачать"}
            </button>
          )}
        </div>
      ))}
      {err && <div className="form-error">{err}</div>}
    </>
  );
}

/** Раздел настроек «Моушн»: движок, браузер, качество, пример, лицензии, пресеты. */
export function MotionSection() {
  const [st, setSt] = useState<MotionStatus | null>(null);
  const [cfg, setCfg] = useState<MotionSettings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(
    (refresh = false) =>
      motionApi
        .status(refresh)
        .then(setSt)
        .catch((e: Error) => setErr(e.message)),
    [],
  );
  useEffect(() => {
    void load();
    void api
      .settings()
      .then((s) => setCfg(s.motion ?? { engine: "hyperframes", browser_path: "", quality: "standard" }))
      .catch(() => undefined);
  }, [load]);

  async function save(patch: Partial<MotionSettings>) {
    if (!cfg) return;
    const next = { ...cfg, ...patch };
    setCfg(next);
    try {
      await api.saveSettings({ motion: next });
      await load(true);
    } catch (e) {
      setErr((e as Error).message);
    }
  }

  return (
    <>
      <h3>Анимированные вставки (моушн)</h3>
      <div className="muted small">
        Анимированные титры, заголовок-хук, концовка с призывом и переходы поверх ролика. Включается в студии на
        вкладке «Моушн». Без модуля ролики собираются как раньше.
      </div>
      {err && <div className="form-error">{err}</div>}
      {cfg && (
        <>
          <Field label="Движок">
            <select value={cfg.engine} onChange={(e) => void save({ engine: e.target.value as MotionEngine })}>
              <option value="hyperframes">HyperFrames (Apache-2.0, основной)</option>
              <option value="remotion">Remotion + Remocn</option>
              <option value="off">Выключен</option>
            </select>
          </Field>
          {cfg.engine === "remotion" && <div className="faint small">{REMOTION_NOTE}</div>}
          {cfg.engine === "hyperframes" && st?.licenses.hyperframes && (
            <div className="faint small">{st.licenses.hyperframes.note}</div>
          )}
          {cfg.engine !== "off" && <MotionEngineInstall engine={cfg.engine} onReady={() => void load()} />}
          <Field label="Качество">
            <select
              value={cfg.quality}
              onChange={(e) => void save({ quality: e.target.value as MotionSettings["quality"] })}
            >
              <option value="standard">Обычное</option>
              <option value="draft">Черновик (быстрее)</option>
            </select>
          </Field>
          <Field
            label="Свой браузер (необязательно)"
            hint="Путь к Chrome, Chromium или Edge, если скачанный при установке не запускается. Пусто — скачанный."
          >
            <input
              value={cfg.browser_path}
              placeholder="C:\Program Files\Google\Chrome\Application\chrome.exe"
              onChange={(e) => setCfg({ ...cfg, browser_path: e.target.value })}
              onBlur={() => void save({ browser_path: cfg.browser_path.trim() })}
            />
          </Field>
        </>
      )}
      {st && st.engine !== "off" && <TestBlock status={st} onDone={() => void load()} />}
      <PresetsBlock />
    </>
  );
}
