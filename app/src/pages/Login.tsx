import { useState } from "react";
import { api } from "../api";
import type { AuthUser } from "../types";
import { Field } from "../ui";

/** Вход и регистрация в веб-версии (ядро запущено с CLIPFACTORY_AUTH=1). */
export function LoginPage({
  signup,
  onDone,
}: {
  signup: boolean;
  onDone: (u: AuthUser) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const reg = mode === "register";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = reg
        ? await api.register(email, password, name)
        : await api.login(email, password);
      onDone(r.user);
    } catch (e2) {
      setErr((e2 as Error).message);
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <form
        className="login-card"
        onSubmit={(e) => void submit(e)}
        aria-label={reg ? "Регистрация" : "Вход"}
      >
        <h2>Clip Factory</h2>
        <p className="muted small">
          {reg
            ? "Создайте аккаунт — серии и ролики будут видны только вам."
            : "Войдите, чтобы открыть свои серии."}
        </p>
        {reg && (
          <Field label="Имя">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="name"
            />
          </Field>
        )}
        <Field label="Email">
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
          />
        </Field>
        <Field label="Пароль" hint={reg ? "Не короче 8 символов" : undefined}>
          <input
            type="password"
            required
            minLength={reg ? 8 : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={reg ? "new-password" : "current-password"}
          />
        </Field>
        {err && <div className="form-error">{err}</div>}
        <button className="btn primary" type="submit" disabled={busy}>
          {busy ? "Подождите…" : reg ? "Создать аккаунт" : "Войти"}
        </button>
        {(signup || reg) && (
          <button
            type="button"
            className="btn ghost"
            onClick={() => {
              setMode(reg ? "login" : "register");
              setErr(null);
            }}
          >
            {reg
              ? "Уже есть аккаунт — войти"
              : "Нет аккаунта — зарегистрироваться"}
          </button>
        )}
      </form>
    </div>
  );
}
