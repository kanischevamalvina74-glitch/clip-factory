import { useEffect, useState } from "react";
import {
  KIND_ICON,
  PART_ICON,
  type CatalogV2,
  type CharacterV2,
  type PartState,
} from "../../charTypes";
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

/* ---------------- дерево частей ---------------- */
export function PartTree({
  cat,
  ch,
  parts,
  sel,
  onSel,
  onPart,
}: {
  cat: CatalogV2;
  ch: CharacterV2;
  parts: string[];
  sel: string;
  onSel: (p: string) => void;
  onPart: (pid: string, patch: Partial<PartState>) => void;
}) {
  const [q, setQ] = useState<string | null>(null);
  // у предметов сначала сам предмет, потом лицо и ручки
  const order = ch.kind === "object" ? ["thing", "head", "body", "clothes", "accessories"] : cat.groups.map((g) => g.id);
  const groups = [...cat.groups]
    .sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
    .map((g) => ({
      ...g,
      items: parts.filter(
        (p) =>
          cat.parts[p]?.group === g.id &&
          (!q || cat.parts[p].name.toLowerCase().includes(q.toLowerCase())),
      ),
    }))
    .filter((g) => g.items.length);
  return (
    <aside className="cc-left">
      <div className="cc-ph">
        {q === null ? (
          <span className="cc-b cc-f1">Части</span>
        ) : (
          <input
            autoFocus
            className="cc-search"
            placeholder="Найти часть"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQ(null)}
          />
        )}
        <button className="cc-icon" onClick={() => setQ(q === null ? "" : null)} title="Поиск по частям">
          <I n={q === null ? "search" : "x"} s={14} />
        </button>
      </div>
      <div className="cc-tree">
        {groups.map((g) => (
          <div key={g.id}>
            <div className="cc-g">{g.name}</div>
            {g.items.map((pid) => {
              const def = cat.parts[pid];
              const pt = ch.parts[pid];
              const on = !!pt?.on && pt.shape !== "none";
              const isOptOff = def.optional && !pt?.on;
              const swatch = g.id === "clothes" || g.id === "accessories";
              return (
                <div
                  key={pid}
                  role="button"
                  tabIndex={0}
                  className={"cc-it" + (sel === pid ? " on" : "") + (isOptOff ? " off" : "")}
                  onClick={() => onSel(pid)}
                  onKeyDown={(e) => e.key === "Enter" && onSel(pid)}
                >
                  <I n={PART_ICON[def.icon] ?? "dots"} s={15} />
                  <span className="cc-ell">{def.name}</span>
                  {def.badge && cat.badges[ch.kind] && <span className="cc-badge">{cat.badges[ch.kind]}</span>}
                  <span className="cc-t">
                    {isOptOff ? (
                      <button
                        className="cc-icon"
                        title="Добавить часть"
                        onClick={(e) => {
                          e.stopPropagation();
                          onPart(pid, { on: true });
                          onSel(pid);
                        }}
                      >
                        <I n="plus" s={13} />
                      </button>
                    ) : (
                      <>
                        {swatch && on && pt.color && <span className="cc-sw sm" style={{ background: pt.color }} />}
                        {!(swatch && on) && (
                          <button
                            className="cc-icon"
                            title={pt?.on ? "Скрыть" : "Показать"}
                            onClick={(e) => {
                              e.stopPropagation();
                              onPart(pid, { on: !pt?.on });
                            }}
                          >
                            <I n={pt?.on ? "eye" : "hide"} s={13} />
                          </button>
                        )}
                      </>
                    )}
                  </span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </aside>
  );
}
