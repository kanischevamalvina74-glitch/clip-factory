import { useCallback, useEffect, useState } from "react";
import { DEFAULT_MOTION, type ProjectMotion } from "../../editorApi";
import { MotionEngineInstall } from "../../motion";
import { ENGINE_LABEL, REMOTION_NOTE, motionApi, type MotionStatus } from "../../motionApi";
import { Seg, Toggle } from "./shared";

/** «Моушн» ролика: анимированные титры, хук, концовка с дисклеймером, переходы (движок — в настройках). */
export function MotionPanel({
  value,
  firstText,
  lastText,
  onChange,
}: {
  value: ProjectMotion | undefined;
  firstText: string;
  lastText: string;
  onChange: (m: ProjectMotion) => void;
}) {
  const m = { ...DEFAULT_MOTION, ...(value ?? {}) };
  const set = (p: Partial<ProjectMotion>) => onChange({ ...m, ...p });
  const [st, setSt] = useState<MotionStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(
    () =>
      motionApi
        .status()
        .then(setSt)
        .catch((e: Error) => setErr(e.message)),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  const off = !m.enabled;
  return (
    <div className="st-col st-g12">
      <label className="st-row st-g8">
        <span className="st-b st-f1">Моушн</span>
        <Toggle label="Моушн" on={m.enabled} onChange={(v) => set({ enabled: v })} />
      </label>
      <span className="st-xs st-mu">
        Анимированные титры, заголовок, концовка и переходы поверх ролика
        {st ? ` · движок: ${ENGINE_LABEL[st.engine]}` : ""}. Рисуются при полном рендере, в быстром предпросмотре их
        нет.
      </span>
      {err && <span className="st-xs" style={{ color: "#e5534b" }}>{err}</span>}
      {st && st.engine === "off" && m.enabled && (
        <span className="st-xs" style={{ color: "#e0a526" }}>
          Движок выключен в настройках — ролик соберётся без «Моушн».
        </span>
      )}
      {st && st.engine !== "off" && !st.ready && m.enabled && (
        <MotionEngineInstall engine={st.engine} compact onReady={() => void load()} />
      )}
      {st?.engine === "remotion" && <span className="st-xs st-mu">{REMOTION_NOTE}</span>}
      <div className="st-col st-g8" style={off ? { opacity: 0.5 } : undefined}>
        <span className="st-sm st-mu">Титры</span>
        <Seg
          value={m.captions}
          options={[
            ["kinetic", "Кинетика"],
            ["highlight", "Плашка"],
            ["off", "Нет"],
          ]}
          onChange={(v) => set({ captions: v })}
        />
        {m.captions !== "off" && (
          <span className="st-xs st-mu">Заменяют обычные авто-субтитры; стиль букв и ключевые слова — из «Текста».</span>
        )}
        <label className="st-row st-g8">
          <span className="st-sm st-f1">Заголовок-хук в первой сцене</span>
          <Toggle label="Заголовок-хук" on={m.hook_title} onChange={(v) => set({ hook_title: v })} />
        </label>
        {m.hook_title && (
          <input
            className="st-input"
            maxLength={120}
            placeholder={firstText || "Текст заголовка"}
            value={m.hook_text ?? ""}
            onChange={(e) => set({ hook_text: e.target.value || null })}
          />
        )}
        <label className="st-row st-g8">
          <span className="st-sm st-f1">Концовка с призывом</span>
          <Toggle label="Концовка" on={m.end_card} onChange={(v) => set({ end_card: v })} />
        </label>
        {m.end_card && (
          <>
            <input
              className="st-input"
              maxLength={80}
              placeholder={lastText || "Призыв"}
              value={m.cta_text ?? ""}
              onChange={(e) => set({ cta_text: e.target.value || null })}
            />
            <input
              className="st-input"
              maxLength={120}
              placeholder="Подпись под кнопкой (необязательно)"
              value={m.cta_sub ?? ""}
              onChange={(e) => set({ cta_sub: e.target.value || null })}
            />
            <div className="st-col st-g4">
              <span className="st-xs st-mu">Строка-дисклеймер внизу концовки</span>
              <input
                className="st-input"
                maxLength={120}
                value={m.disclaimer}
                onChange={(e) => set({ disclaimer: e.target.value })}
              />
            </div>
          </>
        )}
        <span className="st-sm st-mu">Переходы на склейках</span>
        <Seg
          value={m.transitions}
          options={[
            ["swipe", "Шторка"],
            ["flash", "Вспышка"],
            ["off", "Нет"],
          ]}
          onChange={(v) => set({ transitions: v })}
        />
      </div>
    </div>
  );
}
