import { useEffect, useState } from "react";
import { api } from "../../api";
import type { Project } from "../../types";
import { I } from "./shared";

/**
 * «Использовать в ролике»: список роликов, выбранный получает этого персонажа
 * (тот же запрос, что и выбор персонажа в монтаже: PUT /api/projects/{id} с character).
 */
export function UseInVideo({
  characterId,
  beforeUse,
  onDone,
  onError,
}: {
  characterId: string | null;
  beforeUse: () => Promise<string | null>;
  onDone: (title: string) => void;
  onError: (msg: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<Project[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    api
      .projects()
      .then(setList)
      .catch((e: Error) => onError(e.message));
    const close = () => setOpen(false);
    const t = window.setTimeout(
      () => window.addEventListener("click", close, { once: true }),
      0,
    );
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("click", close);
    };
  }, [open, onError]);

  async function use(p: Project) {
    setBusy(p.id);
    try {
      const id = (await beforeUse()) ?? characterId;
      if (!id) return;
      await api.saveProjectCharacter(p.id, { character_id: id });
      setOpen(false);
      onDone(p.title);
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="ce-use" onClick={(e) => e.stopPropagation()}>
      <button
        className="cc-btn ce-btn-lg"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <I n="film" s={16} /> Использовать в ролике
      </button>
      {open && (
        <div className="ce-menu" role="menu" aria-label="Ролики">
          <div className="cc-h ce-menu-h">Добавить персонажа в ролик</div>
          {list === null && (
            <div className="cc-xs cc-mu ce-menu-note">Загружаю ролики…</div>
          )}
          {list?.length === 0 && (
            <div className="cc-xs cc-mu ce-menu-note">
              Роликов пока нет — создайте серию, и персонажа можно будет
              выбрать.
            </div>
          )}
          {list?.map((p) => (
            <button
              key={p.id}
              role="menuitem"
              className="cc-pop-it"
              disabled={busy !== null}
              onClick={() => void use(p)}
            >
              <I n="film" s={14} />
              <span className="cc-f1 cc-ell">{p.title || "Без названия"}</span>
              {p.character?.character_id === characterId && characterId && (
                <span className="cc-xs cc-mu">уже с ним</span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
