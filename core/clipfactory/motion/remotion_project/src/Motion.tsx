// Те же шаблоны, что у HyperFrames (templates.py), на React: кинетические титры,
// титры с плашкой, заголовок-хук, концовка с призывом и дисклеймером, шторка/вспышка.
import React from "react";
import {
  AbsoluteFill,
  Easing,
  Sequence,
  continueRender,
  delayRender,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

type Word = { text: string; start: number; end: number; key: boolean };
type Group = { start: number; end: number; words: Word[]; size?: number };
export type Plan = {
  version: number;
  width: number;
  height: number;
  fps: number;
  duration: number;
  font: string;
  brand: { accent: string; text: string; background: string; dark: string };
  safe: { top: number; bottom: number; left: number; right: number };
  captions: null | {
    style: "kinetic" | "highlight";
    y: number;
    size: number;
    color: string;
    highlight: string;
    outline: number;
    groups: Group[];
  };
  hook: null | { text: string; start: number; end: number; size?: number };
  endcard: null | { cta: string; sub: string; disclaimer: string; start: number; end: number };
  transitions: null | { kind: "swipe" | "flash"; items: { at: number }[] };
};
export type MotionProps = { plan: Plan };

const FONT = "CF Montserrat";
let fontHandle: number | null = null;
if (typeof document !== "undefined" && typeof FontFace !== "undefined") {
  fontHandle = delayRender("шрифт Montserrat");
  const face = new FontFace(FONT, `url(${staticFile("Montserrat-Variable.ttf")})`, { weight: "100 900" });
  face
    .load()
    .then((f) => {
      document.fonts.add(f);
      continueRender(fontHandle as number);
    })
    .catch(() => continueRender(fontHandle as number));
}

const stroke = (px: number): React.CSSProperties => ({
  WebkitTextStroke: `${px}px #000`,
  paintOrder: "stroke fill",
  textShadow: "0 8px 18px rgba(0,0,0,.45)",
});

const sec = (frame: number, fps: number) => frame / fps;

/** Плашка заголовка: цвет фона бренда с непрозрачностью 0,94 (закрывает заголовок сцены под ней). */
function plate(hex: string): string {
  const h = /^#?([0-9a-f]{6})$/i.exec(hex)?.[1] ?? "1B1C1E";
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},0.94)`;
}

function Seq({ start, end, children }: { start: number; end: number; children: React.ReactNode }) {
  const { fps } = useVideoConfig();
  const from = Math.round(start * fps);
  const dur = Math.max(1, Math.round(end * fps) - from);
  return (
    <Sequence from={from} durationInFrames={dur} layout="none">
      {children}
    </Sequence>
  );
}

function KineticWord({ w, g, plan }: { w: Word; g: Group; plan: Plan }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const caps = plan.captions!;
  const local = frame - Math.round((w.start - g.start) * fps);
  const size = g.size ?? caps.size;
  const s = spring({ frame: local, fps, config: { damping: 11, stiffness: 180, mass: 0.6 } });
  const visible = local >= 0;
  return (
    <span
      style={{
        display: "inline-block",
        fontWeight: 900,
        fontSize: w.key ? size * 1.06 : size,
        whiteSpace: "nowrap",
        color: w.key ? caps.highlight : caps.color,
        opacity: visible ? interpolate(local, [0, 4], [0, 1], { extrapolateRight: "clamp" }) : 0,
        transform: `translateY(${(1 - s) * 34}px) scale(${0.55 + 0.45 * s})`,
        padding: "0 10px",
        ...stroke(caps.outline),
      }}
    >
      {w.text}
    </span>
  );
}

function HighlightWord({ w, g, plan }: { w: Word; g: Group; plan: Plan }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const caps = plan.captions!;
  const t = sec(frame, fps) + g.start;
  const on = t >= w.start && t < w.end;
  return (
    <span
      style={{
        display: "inline-block",
        fontWeight: 900,
        fontSize: g.size ?? caps.size,
        whiteSpace: "nowrap",
        borderRadius: 18,
        padding: "0 10px",
        background: on ? plan.brand.accent : "transparent",
        color: on ? "#fff" : w.key ? caps.highlight : caps.color,
        ...(on ? { textShadow: "0 8px 18px rgba(0,0,0,.45)" } : stroke(caps.outline)),
      }}
    >
      {w.text}
    </span>
  );
}

function Caption({ g, plan }: { g: Group; plan: Plan }) {
  const frame = useCurrentFrame();
  const caps = plan.captions!;
  const fade = caps.style === "highlight" ? interpolate(frame, [0, 5], [0, 1], { extrapolateRight: "clamp" }) : 1;
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        top: caps.y,
        transform: "translateY(-50%)",
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "center",
        gap: "0 26px",
        padding: `0 ${plan.safe.right + 30}px 0 ${plan.safe.left + 30}px`,
        fontFamily: FONT,
        lineHeight: 1.12,
        opacity: fade,
      }}
    >
      {g.words.map((w, i) =>
        caps.style === "kinetic" ? <KineticWord key={i} w={w} g={g} plan={plan} /> : <HighlightWord key={i} w={w} g={g} plan={plan} />,
      )}
    </div>
  );
}

function Hook({ plan }: { plan: Plan }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const hk = plan.hook!;
  const dur = (hk.end - hk.start) * fps;
  const out = interpolate(frame, [dur - 8, dur], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const bar = interpolate(frame, [10, 25], [0, 62], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
  const words = hk.text.split(/\s+/).filter(Boolean).slice(0, 12);
  return (
    <div style={{ position: "absolute", left: 60, width: 960, top: Math.max(120, plan.safe.top - 20), minHeight: 640, boxSizing: "border-box", opacity: out, fontFamily: FONT, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", padding: "44px 0 40px", borderRadius: 40, background: plate(plan.brand.background), boxShadow: "0 20px 60px rgba(0,0,0,.35)" }}>
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "center", gap: "0 22px", padding: "0 50px" }}>
        {words.map((w, i) => {
          const s = spring({ frame: frame - i * 2, fps, config: { damping: 14, stiffness: 160 } });
          return (
            <span key={i} style={{ display: "inline-block", fontWeight: 900, fontSize: hk.size ?? 104, whiteSpace: "nowrap", lineHeight: 1.05, color: "#fff", opacity: s, transform: `translateY(${(1 - s) * 80}px) rotate(${(1 - s) * 4}deg)`, ...stroke(5) }}>
              {w}
            </span>
          );
        })}
      </div>
      <div style={{ height: 16, borderRadius: 8, background: plan.brand.accent, marginTop: 22, width: `${bar}%` }} />
    </div>
  );
}

function EndCard({ plan }: { plan: Plan }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ec = plan.endcard!;
  const cy = (plan.safe.top + (plan.height - plan.safe.bottom)) / 2;
  const pop = spring({ frame, fps, config: { damping: 10, stiffness: 170 } });
  const pulse = frame > 18 ? 1 + 0.06 * Math.sin(((frame - 18) / fps) * Math.PI * (2 / 1.2)) ** 2 : 1;
  const fadeIn = (d: number) => interpolate(frame, [d, d + 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ fontFamily: FONT }}>
      <AbsoluteFill style={{ background: "linear-gradient(180deg,rgba(0,0,0,.6),rgba(0,0,0,.9))", opacity: fadeIn(0) }} />
      <div style={{ position: "absolute", left: 0, right: 0, top: cy, transform: "translateY(-50%)", display: "flex", flexDirection: "column", alignItems: "center", gap: 34, padding: "0 90px" }}>
        <div style={{ fontWeight: 900, fontSize: 86, lineHeight: 1.05, color: "#fff", background: plan.brand.accent, borderRadius: 999, padding: "34px 64px", textAlign: "center", boxShadow: "0 18px 50px rgba(0,0,0,.45)", opacity: Math.min(1, pop * 1.4), transform: `scale(${(0.55 + 0.45 * pop) * pulse})` }}>
          {ec.cta}
        </div>
        {ec.sub ? <div style={{ fontWeight: 700, fontSize: 50, color: "#fff", textAlign: "center", opacity: fadeIn(10) }}>{ec.sub}</div> : null}
      </div>
      {ec.disclaimer ? (
        <div style={{ position: "absolute", left: 0, right: 0, top: plan.height - plan.safe.bottom - 70, textAlign: "center", fontWeight: 600, fontSize: 34, color: "rgba(255,255,255,.92)", letterSpacing: 0.5, opacity: fadeIn(15) }}>
          {ec.disclaimer}
        </div>
      ) : null}
    </AbsoluteFill>
  );
}

function Transition({ kind, plan }: { kind: "swipe" | "flash"; plan: Plan }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (kind === "flash") {
    const o = interpolate(frame, [0, 0.13 * fps, 0.36 * fps], [0, 0.85, 0], { extrapolateRight: "clamp" });
    return <AbsoluteFill style={{ background: "#fff", opacity: o }} />;
  }
  const x = interpolate(frame, [0, 0.5 * fps], [-160, 260], { extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic) });
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <div style={{ position: "absolute", top: "-10%", left: 0, width: "70%", height: "120%", background: plan.brand.accent, transform: `translateX(${x}%) skewX(-14deg)` }} />
    </AbsoluteFill>
  );
}

export const Motion: React.FC<MotionProps> = ({ plan }) => {
  return (
    <AbsoluteFill style={{ backgroundColor: "transparent" }}>
      {plan.captions?.groups.map((g, i) => (
        <Seq key={`c${i}`} start={g.start} end={g.end}>
          <Caption g={g} plan={plan} />
        </Seq>
      ))}
      {plan.hook ? (
        <Seq start={plan.hook.start} end={plan.hook.end}>
          <Hook plan={plan} />
        </Seq>
      ) : null}
      {plan.transitions?.items.map((it, i) => (
        <Seq key={`t${i}`} start={Math.max(0, it.at - (plan.transitions!.kind === "swipe" ? 0.25 : 0.12))} end={it.at + 0.25}>
          <Transition kind={plan.transitions!.kind} plan={plan} />
        </Seq>
      ))}
      {plan.endcard ? (
        <Seq start={plan.endcard.start} end={plan.endcard.end}>
          <EndCard plan={plan} />
        </Seq>
      ) : null}
    </AbsoluteFill>
  );
};
