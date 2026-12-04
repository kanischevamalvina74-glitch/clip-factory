import type { Project } from "./types";

const LABEL: Record<string, string> = {
  generating: "Сценарий…",
  draft: "Черновик",
  queued: "В очереди",
  rendering: "Рендер",
  done: "Готово",
  error: "Ошибка",
};

export function StatusPill({
  status,
  progress,
  inline,
}: {
  status: Project["status"] | string;
  progress: number;
  inline?: boolean;
}) {
  const text = status === "rendering" ? `Рендер ${Math.round(progress * 100)}%` : LABEL[status] ?? status;
  return <span className={`pill pill-${status}` + (inline ? " inline" : "")}>{text}</span>;
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint && <span className="field-hint">{hint}</span>}
    </label>
  );
}
