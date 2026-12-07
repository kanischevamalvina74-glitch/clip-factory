import { useEffect, useState } from "react";
import { editorApi, type HookCheck, type HookVariant } from "../../editorApi";
import { Toggle } from "./shared";

const PILL: Record<HookCheck["verdict"], string> = {
  сильный: "#2fb171",
  средний: "#e0a526",
  слабый: "#e5534b",
};

function Score({ c }: { c: HookCheck }) {
  return (
    <span className="st-xs" style={{ color: PILL[c.verdict], fontWeight: 600 }}>
      {c.score}/100 · {c.verdict}
    </span>
  );
}

/** Хук первых 3 секунд: проверка первой сцены на лету, варианты от ИИ, «удар» в начале. */
export function HookPanel({
  id,
  text,
  voiceover,
  lang = "ru",
  punch,
  onPunch,
  beforeSuggest,
  onApply,
}: {
  id: string;
  text: string;
  voiceover: string;
  /** Язык ролика: правила проверки (пустые начала, сильные слова) зависят от языка. */
  lang?: string;
  punch: boolean;
  onPunch: (v: boolean) => void;
  beforeSuggest: () => Promise<void>;
  onApply: (text: string, voiceover: string) => void;
}) {
  const [check, setCheck] = useState<HookCheck | null>(null);
  const [variants, setVariants] = useState<HookVariant[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!text.trim()) return;
    const h = window.setTimeout(() => {
      editorApi
        .hookCheck(text, voiceover, lang)
        .then(setCheck)
        .catch(() => undefined);
    }, 400);
    return () => window.clearTimeout(h);
  }, [text, voiceover, lang]);

  async function suggest() {
    setBusy(true);
    setErr(null);
    try {
      await beforeSuggest();
      setVariants((await editorApi.hookSuggest(id)).hooks);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="st-col st-g12">
      <span className="st-b">Хук первых 3 секунд</span>
      <span className="st-xs st-mu">
        За первые секунды зритель решает, листать ли дальше. Здесь — первая
        сцена.
      </span>
      <div className="st-card st-col st-g4">
        <div className="st-row st-g8">
          <span className="st-m st-f1">{text || "—"}</span>
          {check && <Score c={check} />}
        </div>
        {voiceover && <span className="st-xs st-mu">Голос: {voiceover}</span>}
        {check?.good.map((g) => (
          <span key={g} className="st-xs" style={{ color: PILL["сильный"] }}>
            ✓ {g}
          </span>
        ))}
        {check?.tips.map((t) => (
          <span key={t} className="st-xs">
            • {t}
          </span>
        ))}
      </div>
      <button
        className="st-btn s pr"
        disabled={busy}
        onClick={() => void suggest()}
      >
        {busy
          ? "Пишу варианты…"
          : variants.length
            ? "Ещё варианты от ИИ"
            : "Варианты хука от ИИ"}
      </button>
      {err && (
        <span className="st-xs" style={{ color: PILL["слабый"] }}>
          {err}
        </span>
      )}
      {variants.map((v) => (
        <div key={v.text} className="st-card st-col st-g4">
          <div className="st-row st-g8">
            <span className="st-xs st-mu st-f1">{v.kind_label}</span>
            <Score c={v} />
          </div>
          <span className="st-m">{v.text}</span>
          <span className="st-xs st-mu">Голос: {v.voiceover}</span>
          <div className="st-row">
            <button
              className="st-btn s"
              onClick={() => onApply(v.text, v.voiceover)}
            >
              Взять
            </button>
          </div>
        </div>
      ))}
      <label className="st-row st-g8">
        <span className="st-sm st-f1">
          «Удар» в начале: вспышка и наезд камеры
        </span>
        <Toggle label="Удар в начале" on={punch} onChange={onPunch} />
      </label>
    </div>
  );
}
