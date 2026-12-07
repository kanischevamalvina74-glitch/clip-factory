import { useMemo, useRef } from "react";
import type { Box, CatalogV2, CharacterV2, CharView } from "../../charTypes";

/** Рамка всего персонажа по рамкам частей (с запасом), иначе — весь холст. */
export function fitBox(art: CharView | null): Box {
  const bs = art ? Object.values(art.part_boxes) : [];
  if (!art || !bs.length) return art ? (art.view as Box) : [0, 0, 512, 1024];
  const x0 = Math.min(...bs.map((b) => b[0]));
  const y0 = Math.min(...bs.map((b) => b[1]));
  const x1 = Math.max(...bs.map((b) => b[0] + b[2]));
  const y1 = Math.max(...bs.map((b) => b[1] + b[3]));
  const pad = Math.max(x1 - x0, y1 - y0) * 0.06;
  return [x0 - pad, y0 - pad, x1 - x0 + pad * 2, y1 - y0 + pad * 2 + 24];
}

/** SVG персонажа с viewBox по рамке: браузер сам вписывает его по центру сцены (без зума и поворота). */
export function fittedSvg(svg: string, box: Box): string {
  const vb = `viewBox="${box.map((v) => v.toFixed(1)).join(" ")}"`;
  return svg
    .replace(/viewBox="[^"]*"/, vb)
    .replace(/\swidth="[^"]*"/, ' width="100%"')
    .replace(/\sheight="[^"]*"/, ' height="100%"');
}

/** Часть под точкой клика: самая маленькая рамка, в которую попали (координаты холста). */
export function hitPart(
  art: CharView,
  x: number,
  y: number,
  visible: string[],
): string | null {
  let best: string | null = null;
  let area = Infinity;
  for (const p of visible) {
    const b = art.part_boxes[p];
    if (!b) continue;
    if (
      x >= b[0] &&
      x <= b[0] + b[2] &&
      y >= b[1] &&
      y <= b[1] + b[3] &&
      b[2] * b[3] < area
    ) {
      best = p;
      area = b[2] * b[3];
    }
  }
  return best;
}

export function Preview({
  art,
  cat,
  ch,
  parts,
  onPick,
}: {
  art: CharView | null;
  cat: CatalogV2;
  ch: CharacterV2;
  parts: string[];
  onPick: (pid: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const box = useMemo(() => fitBox(art), [art]);
  const html = useMemo(() => (art ? fittedSvg(art.svg, box) : ""), [art, box]);
  const visible = parts.filter((p) => ch.parts[p]?.on && art?.part_boxes[p]);

  function click(e: React.MouseEvent) {
    const el = ref.current;
    if (!el || !art) return;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const k = Math.min(r.width / box[2], r.height / box[3]);
    const ox = (r.width - box[2] * k) / 2;
    const oy = (r.height - box[3] * k) / 2;
    const x = box[0] + (e.clientX - r.left - ox) / k;
    const y = box[1] + (e.clientY - r.top - oy) / k;
    const p = hitPart(art, x, y, visible);
    if (p) onPick(p);
  }

  return (
    <div className="ce-stage-in">
      <div className="ce-floor" aria-hidden="true" />
      {art ? (
        <div
          ref={ref}
          className="ce-art"
          role="img"
          aria-label={`Персонаж «${ch.name}» — ${cat.species[ch.species]?.name ?? ""}`}
          title="Нажмите на часть, чтобы открыть её настройки"
          onClick={click}
          dangerouslySetInnerHTML={{ __html: html }}
        />
      ) : (
        <div className="ce-art-wait">Рисую…</div>
      )}
    </div>
  );
}
