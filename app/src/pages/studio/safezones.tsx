import type { PlatformId, PlatformZone, Sticker } from "../../editorApi";
import { Seg, Toggle } from "./shared";

const BW = 1080;
const BH = 1920;

/** Примерная рамка стикера в долях кадра — та же формула, что в ядре (safezones.sticker_box). */
export function stickerBox(
  text: string,
  x: number,
  y: number,
): [number, number, number, number] {
  const bw = (text.length * 64 * 0.62 + 48) / BW;
  const bh = 96 / BH;
  return [x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2];
}

function safeRect(z: PlatformZone): [number, number, number, number] {
  return [z.left / BW, z.top / BH, 1 - z.right / BW, 1 - z.bottom / BH];
}

export function stickerInside(z: PlatformZone, s: Sticker): boolean {
  const [x0, y0, x1, y1] = safeRect(z);
  const b = stickerBox(s.text, s.x, s.y);
  const e = 1 / BW;
  return b[0] >= x0 - e && b[2] <= x1 + e && b[1] >= y0 - e && b[3] <= y1 + e;
}

export function moveInside(z: PlatformZone, s: Sticker): Sticker {
  const [x0, y0, x1, y1] = safeRect(z);
  const b = stickerBox(s.text, s.x, s.y);
  const hw = (b[2] - b[0]) / 2;
  const hh = (b[3] - b[1]) / 2;
  const x =
    2 * hw > x1 - x0
      ? (x0 + x1) / 2
      : Math.max(x0 + hw, Math.min(x1 - hw, s.x));
  const y = Math.max(y0 + hh, Math.min(y1 - hh, s.y));
  return { ...s, x: Math.round(x * 1e4) / 1e4, y: Math.round(y * 1e4) / 1e4 };
}

/** Полупрозрачные полосы интерфейса площадки поверх кадра в плеере (в ролик не попадают). */
export function SafeOverlay({ zone }: { zone: PlatformZone }) {
  const band = {
    position: "absolute" as const,
    background: "rgba(229, 83, 75, 0.28)",
    pointerEvents: "none" as const,
  };
  const top = (zone.top / BH) * 100;
  const bottom = (zone.bottom / BH) * 100;
  return (
    <div
      aria-label={`Интерфейс ${zone.label}`}
      style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
    >
      <div style={{ ...band, left: 0, right: 0, top: 0, height: `${top}%` }} />
      <div
        style={{ ...band, left: 0, right: 0, bottom: 0, height: `${bottom}%` }}
      />
      <div
        style={{
          ...band,
          left: 0,
          top: `${top}%`,
          bottom: `${bottom}%`,
          width: `${(zone.left / BW) * 100}%`,
        }}
      />
      <div
        style={{
          ...band,
          right: 0,
          top: `${top}%`,
          bottom: `${bottom}%`,
          width: `${(zone.right / BW) * 100}%`,
        }}
      />
      <span
        style={{
          position: "absolute",
          left: 6,
          bottom: 4,
          fontSize: 10,
          color: "#fff",
          textShadow: "0 1px 2px #000",
        }}
      >
        Интерфейс {zone.label}
      </span>
    </div>
  );
}

export function PlatformPanel({
  zones,
  value,
  show,
  stickers,
  captionsBottom,
  onChange,
  onShow,
  onStickers,
}: {
  zones: PlatformZone[];
  value: PlatformId | null;
  show: boolean;
  stickers: Sticker[];
  captionsBottom: boolean;
  onChange: (p: PlatformId | null) => void;
  onShow: (v: boolean) => void;
  onStickers: (s: Sticker[]) => void;
}) {
  const zone = zones.find((z) => z.id === value) ?? null;
  const bad = zone ? stickers.filter((s) => !stickerInside(zone, s)) : [];
  const fixAll = () =>
    zone &&
    onStickers(
      stickers.map((s) => (stickerInside(zone, s) ? s : moveInside(zone, s))),
    );
  return (
    <div className="st-col st-g8">
      <div className="st-row">
        <span className="st-b st-f1">Площадка</span>
        <span className="st-xs st-mu">безопасные зоны</span>
      </div>
      <Seg
        value={value ?? "none"}
        options={[
          ["none", "Нет"],
          ...zones.map(
            (z) =>
              [
                z.id,
                z.id === "all"
                  ? "Все"
                  : z.label.replace("Instagram ", "").replace("YouTube ", ""),
              ] as [string, string],
          ),
        ]}
        onChange={(v) => onChange(v === "none" ? null : (v as PlatformId))}
      />
      {zone && (
        <>
          <span className="st-xs st-mu">
            {zone.note} Субтитры и логотип встают внутрь зоны сами.
          </span>
          <label className="st-row st-g8">
            <span className="st-sm st-f1">Показать интерфейс в плеере</span>
            <Toggle label="Показать интерфейс" on={show} onChange={onShow} />
          </label>
          {captionsBottom && (
            <span className="st-xs">
              • Субтитры «снизу» подняты над нижней панелью.
            </span>
          )}
          {bad.length > 0 ? (
            <div className="st-card st-col st-g4">
              {bad.map((s) => (
                <span key={s.id} className="st-xs">
                  • Стикер «{s.text}» заходит под интерфейс.
                </span>
              ))}
              <div className="st-row">
                <button className="st-btn s" onClick={fixAll}>
                  Сдвинуть внутрь
                </button>
              </div>
            </div>
          ) : (
            <span className="st-xs st-mu">Стикеры — внутри зоны.</span>
          )}
        </>
      )}
    </div>
  );
}
