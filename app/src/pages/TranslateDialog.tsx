import { useEffect, useState } from "react";
import { editorApi } from "../editorApi";
import { Modal } from "../ui";

/** Перевод одного ролика: копия на выбранном языке появляется в той же серии, перевод идёт в фоне. */
export function TranslateDialog({
  id,
  title,
  onDone,
  onClose,
}: {
  id: string;
  title: string;
  onDone: () => void;
  onClose: () => void;
}) {
  const [langs, setLangs] = useState<
    { id: string; name: string; voice: string }[]
  >([]);
  const [voices, setVoices] = useState<Record<string, boolean>>({});
  const [lang, setLang] = useState("en");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    editorApi
      .translateLangs()
      .then((r) => {
        setLangs(r.langs);
        setVoices(r.voices);
      })
      .catch((e: Error) => setErr(e.message));
  }, []);
  const go = async () => {
    setBusy(true);
    setErr(null);
    try {
      await editorApi.translateProject(id, lang);
      onDone();
      onClose();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal
      title="Перевести ролик"
      onClose={onClose}
      foot={
        <>
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Отмена
          </button>
          <button
            className="btn primary"
            onClick={() => void go()}
            disabled={busy || !langs.length}
          >
            {busy ? "Перевожу…" : "Перевести"}
          </button>
        </>
      }
    >
      <p className="muted small">
        Появится копия «{title}» на выбранном языке. Монтаж, вставки и музыка
        останутся, оригинал не изменится.
      </p>
      <select
        aria-label="Язык перевода"
        value={lang}
        onChange={(e) => setLang(e.target.value)}
        disabled={busy}
      >
        {langs.map((l) => (
          <option key={l.id} value={l.id}>
            {l.name}
          </option>
        ))}
      </select>
      {langs.length > 0 && voices[lang] === false && (
        <p className="muted small">
          Голос этого языка ещё не скачан: скачайте его в «Голосах» перед
          рендером.
        </p>
      )}
      {err && <div className="banner error">{err}</div>}
    </Modal>
  );
}
