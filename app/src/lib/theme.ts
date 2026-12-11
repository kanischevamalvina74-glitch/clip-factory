/** Тема оформления: «авто» — как в системе, иначе светлая или тёмная. Выбор хранится на этом устройстве. */
export type ThemeChoice = "auto" | "light" | "dark";
const KEY = "cf.theme";

export function getTheme(): ThemeChoice {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "auto";
  } catch {
    return "auto";
  }
}

export function applyTheme(t: ThemeChoice = getTheme()): void {
  const el = document.documentElement;
  if (t === "auto") el.removeAttribute("data-theme");
  else el.setAttribute("data-theme", t);
}

export function setTheme(t: ThemeChoice): void {
  try {
    if (t === "auto") window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, t);
  } catch {
    /* хранилище недоступно — применим только сейчас */
  }
  applyTheme(t);
}
