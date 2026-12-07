import { useEffect } from "react";
import { KIND_ICON, type CatalogV2, type CharacterV2 } from "../../charTypes";
import { I } from "./shared";

/* ---------------- список сохранённых ---------------- */
export function CharList({
  list,
  cat,
  current,
  onOpen,
  onClose,
}: {
  list: CharacterV2[];
  cat: CatalogV2;
  current: string | null;
  onOpen: (c: CharacterV2) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    const t = window.setTimeout(() => window.addEventListener("click", onClose, { once: true }), 0);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("click", onClose);
    };
  }, [onClose]);
  return (
    <div className="cc-pop" onClick={(e) => e.stopPropagation()}>
      <div className="cc-h" style={{ padding: "4px 8px 8px" }}>
        Мои персонажи · {list.length}
      </div>
      {list.length === 0 && <div className="cc-xs cc-mu" style={{ padding: 8 }}>Сохраните персонажа — он появится здесь.</div>}
      {list.map((c) => (
        <button key={c.id} className={"cc-pop-it" + (c.id === current ? " on" : "")} onClick={() => onOpen(c)}>
          <I n={KIND_ICON[c.kind] ?? "user"} s={14} />
          <span className="cc-f1 cc-ell">{c.name}</span>
          <span className="cc-xs cc-mu">{cat.species[c.species]?.name}</span>
        </button>
      ))}
    </div>
  );
}
