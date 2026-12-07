import { useId } from "react";
import type { GenStyle } from "../../charTypes";

/**
 * Миниатюра стиля для галереи: условный бюст в цветах стиля и его приём (растр, штрих, пиксели…).
 * Рисуется на месте из swatch/motif каталога ядра — без картинок из сети и чужих примеров.
 */
export function StyleThumb({ s, size = 64 }: { s: GenStyle; size?: number }) {
  const uid = useId().replace(/:/g, "");
  const [bg, mid, fg] = s.swatch;
  const m = s.motif;
  const gray = m === "ink";
  const head =
    m === "chibi" ? { cx: 32, cy: 30, r: 17 } : { cx: 32, cy: 33, r: 12 };
  const outline = ["ink", "halftone", "cel", "clay", "sketch", "neon"].includes(
    m,
  );
  const stroke = m === "neon" ? mid : m === "clay" ? "#00000055" : "#111";
  const sw = m === "clay" ? 3 : m === "neon" ? 2 : outline ? 1.4 : 0;
  return (
    <svg
      className="cc-sthumb"
      width={size}
      height={size * 1.25}
      viewBox="0 0 64 80"
      role="img"
      aria-label={`Пример стиля «${s.name}»`}
    >
      <defs>
        <linearGradient id={`g${uid}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={gray ? "#f5f5f5" : bg} />
          <stop offset="1" stopColor={gray ? "#bdbdbd" : mid} />
        </linearGradient>
        <pattern
          id={`d${uid}`}
          width="4"
          height="4"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="2" cy="2" r="0.9" fill="#00000040" />
        </pattern>
        <pattern
          id={`h${uid}`}
          width="3"
          height="3"
          patternUnits="userSpaceOnUse"
          patternTransform="rotate(45)"
        >
          <line
            x1="0"
            y1="0"
            x2="0"
            y2="3"
            stroke="#00000055"
            strokeWidth="0.7"
          />
        </pattern>
        <filter id={`b${uid}`}>
          <feGaussianBlur stdDeviation="2.2" />
        </filter>
      </defs>
      <rect width="64" height="80" fill={`url(#g${uid})`} />
      {m === "watercolor" && (
        <g filter={`url(#b${uid})`} opacity="0.7">
          <circle cx="18" cy="22" r="12" fill={mid} />
          <circle cx="46" cy="58" r="14" fill={bg} />
        </g>
      )}
      {m === "pixel" ? (
        <g fill={fg} shapeRendering="crispEdges">
          <rect x="24" y="20" width="16" height="4" />
          <rect x="20" y="24" width="24" height="16" />
          <rect x="24" y="40" width="16" height="4" />
          <rect x="12" y="52" width="40" height="28" />
          <rect x="16" y="48" width="32" height="4" />
          <rect x="26" y="30" width="4" height="4" fill={bg} />
          <rect x="34" y="30" width="4" height="4" fill={bg} />
        </g>
      ) : m === "poly" ? (
        <g stroke={bg} strokeWidth="0.6">
          <polygon points="32,19 44,27 41,43 23,43 20,27" fill={fg} />
          <polygon points="32,19 44,27 32,33" fill={mid} opacity="0.55" />
          <polygon points="23,43 32,33 41,43" fill={bg} opacity="0.3" />
          <polygon points="10,80 18,54 32,50 46,54 54,80" fill={fg} />
          <polygon points="32,50 46,54 54,80 32,80" fill={mid} opacity="0.45" />
        </g>
      ) : (
        <g stroke={sw ? stroke : "none"} strokeWidth={sw}>
          <path
            d="M10 80 C10 60 20 52 32 52 C44 52 54 60 54 80 Z"
            fill={gray ? "#e0e0e0" : fg}
          />
          <circle {...head} fill={gray ? "#fafafa" : fg} />
          {m === "toy" && (
            <ellipse
              cx="32"
              cy="79"
              rx="24"
              ry="3"
              fill="#00000030"
              stroke="none"
            />
          )}
        </g>
      )}
      {m === "cel" && <path d="M32 21 A12 12 0 0 1 32 45 Z" fill="#00000026" />}
      {(m === "photo" || m === "render" || m === "toy") && (
        <ellipse
          cx={head.cx - 4}
          cy={head.cy - 5}
          rx="4"
          ry="2.6"
          fill="#ffffff"
          opacity="0.55"
        />
      )}
      {(m === "toon" || m === "chibi") && (
        <g>
          <circle cx={head.cx - 4.5} cy={head.cy} r="3" fill="#fff" />
          <circle cx={head.cx + 4.5} cy={head.cy} r="3" fill="#fff" />
          <circle cx={head.cx - 4} cy={head.cy + 0.6} r="1.5" fill="#222" />
          <circle cx={head.cx + 5} cy={head.cy + 0.6} r="1.5" fill="#222" />
        </g>
      )}
      {m === "halftone" && (
        <rect width="64" height="80" fill={`url(#d${uid})`} />
      )}
      {m === "grain" && (
        <rect width="64" height="80" fill={`url(#d${uid})`} opacity="0.4" />
      )}
      {(m === "sketch" || m === "ink") && (
        <rect x="10" y="52" width="44" height="28" fill={`url(#h${uid})`} />
      )}
      {m === "paint" && (
        <g stroke={mid} strokeWidth="3" strokeLinecap="round" opacity="0.45">
          <path d="M6 12 l14 -4 M40 70 l16 -5 M44 14 l12 4" />
        </g>
      )}
      {m === "neon" && (
        <rect
          x="1"
          y="1"
          width="62"
          height="78"
          fill="none"
          stroke={fg}
          strokeWidth="1"
          opacity="0.8"
        />
      )}
    </svg>
  );
}
