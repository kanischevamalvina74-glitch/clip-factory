// Запросы редактора персонажей v2 (каталог, «Случайно», миниатюры форм, референс).
import { CORE_URL } from "./api";
import type { CatalogV2, CharacterV2, CharView, KindId } from "./charTypes";
import type { PhotoResult } from "./types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(CORE_URL + path, {
      ...init,
      headers: init?.body instanceof FormData ? init?.headers : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Ядро не запущено: запустите core (python -m clipfactory)");
  }
  if (!r.ok) {
    let msg = `${r.status}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* пусто */
    }
    throw new Error(msg);
  }
  return (await r.json()) as T;
}

const json = (b: unknown) => JSON.stringify(b);

/** Слои v1 не отправляем: сервер соберёт их из частей (иначе для человека слои v1 главнее частей). */
const LEGACY = ["head", "eyes", "mouth", "hair", "body", "clothes", "accessories"];
export function wire(c: CharacterV2): Record<string, unknown> {
  const o: Record<string, unknown> = { ...c };
  for (const k of LEGACY) delete o[k];
  return o;
}

export const charApi = {
  catalog: () => req<CatalogV2>("/api/character/v2"),
  list: () => req<CharacterV2[]>("/api/characters"),
  create: (c: CharacterV2) => req<CharacterV2>("/api/characters", { method: "POST", body: json(wire(c)) }),
  save: (c: CharacterV2) => req<CharacterV2>(`/api/characters/${c.id}`, { method: "PUT", body: json(wire(c)) }),
  remove: (id: string) => req<{ ok: boolean }>(`/api/characters/${id}`, { method: "DELETE" }),
  view: (character: CharacterV2) =>
    req<CharView>("/api/character/view", { method: "POST", body: json({ character: wire(character) }) }),
  random: (kind: KindId, species: string | null, keep?: CharacterV2) =>
    req<CharacterV2>("/api/character/random", {
      method: "POST",
      body: json({ kind, species, keep: keep ? wire(keep) : undefined }),
    }),
  byDefault: (kind: KindId, species: string, style: string) =>
    req<CharacterV2>(
      `/api/character/default?${new URLSearchParams({ kind, species, style })}`,
      { method: "POST" },
    ),
  presets: (character: CharacterV2, part: string) =>
    req<{ part: string; thumbs: Record<string, string> }>("/api/character/presets", {
      method: "POST",
      body: json({ character: wire(character), part }),
    }),
  referenceUrl: (id: string) => `${CORE_URL}/api/characters/${id}/reference.png`,
  fromPhoto: (f: File, style: string) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<PhotoResult>(`/api/character/from-photo?${new URLSearchParams({ style })}`, {
      method: "POST",
      body: fd,
    });
  },
};
