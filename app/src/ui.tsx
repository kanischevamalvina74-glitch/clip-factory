import { useEffect, useRef, useState } from "react";
import { Icon } from "./icons";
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
// ---------- меню «⋯», подтверждение, перегенерация ----------
export interface MenuItem {
  label: string;
  icon: string;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  sep?: boolean;
}

export function MoreMenu({
  items,
  label = "Действия",
  defaultOpen = false,
  align = "right",
}: {
  items: MenuItem[];
  label?: string;
  defaultOpen?: boolean;
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(defaultOpen);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <div className="menu-wrap" ref={ref}>
      <button
        className={"icon-btn menu-trigger" + (open ? " open" : "")}
        title={label}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(e) => {
          e.stopPropagation();
          setOpen(!open);
        }}
      >
        <Icon name="more" />
      </button>
      {open && (
        <div className={"menu menu-" + align} role="menu">
          {items.map((it) => (
            <div key={it.label}>
              {it.sep && <div className="menu-sep" />}
              <button
                role="menuitem"
                className={"menu-item" + (it.danger ? " danger" : "")}
                disabled={it.disabled}
                onClick={(e) => {
                  e.stopPropagation();
                  setOpen(false);
                  it.onSelect();
                }}
              >
                <Icon name={it.icon} />
                {it.label}
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Modal({
  title,
  onClose,
  children,
  foot,
  wide,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  foot: React.ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={"modal" + (wide ? " modal-wide" : "")} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          {title}
          <button className="icon-btn" onClick={onClose} aria-label="Закрыть">
            <Icon name="close" />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        <div className="modal-foot">{foot}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  title,
  text,
  confirm,
  onConfirm,
  onClose,
}: {
  title: string;
  text: React.ReactNode;
  confirm: string;
  onConfirm: () => Promise<void> | void;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    try {
      await onConfirm();
      onClose();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal
      title={title}
      onClose={onClose}
      foot={
        <>
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Отмена
          </button>
          <button className="btn danger" onClick={() => void go()} disabled={busy} autoFocus>
            <Icon name="trash" />
            {busy ? "Удаляю…" : confirm}
          </button>
        </>
      }
    >
      <p className="muted">{text}</p>
      {err && <div className="form-error">{err}</div>}
    </Modal>
  );
}

export function RegenerateDialog({
  title,
  onRun,
  onClose,
}: {
  title: string;
  onRun: (hint: string) => Promise<void>;
  onClose: () => void;
}) {
  const [hint, setHint] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function go() {
    setBusy(true);
    setErr(null);
    try {
      await onRun(hint.trim());
      onClose();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal
      title="Перегенерировать сценарий"
      onClose={onClose}
      foot={
        <>
          <button className="btn ghost" onClick={onClose} disabled={busy}>
            Отмена
          </button>
          <button className="btn primary" onClick={() => void go()} disabled={busy}>
            <Icon name="regenerate" />
            {busy ? "Запускаю…" : "Перегенерировать"}
          </button>
        </>
      }
    >
      <p className="muted">
        ИИ заново напишет сценарий для «{title}» на ту же тему и с теми же настройками. Старый сценарий и готовое видео
        этого ролика будут заменены.
      </p>
      <Field label="Пожелание (необязательно)" hint="Например: «короче», «больше юмора», «другой хук»">
        <input
          value={hint}
          maxLength={300}
          autoFocus
          placeholder="Что изменить"
          onChange={(e) => setHint(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && !busy && void go()}
        />
      </Field>
      {err && <div className="form-error">{err}</div>}
    </Modal>
  );
}
