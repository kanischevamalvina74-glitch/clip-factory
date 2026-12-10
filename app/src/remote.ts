// Android-«пульт»: интерфейс на телефоне, ядро — на ПК (см. docs/android.md).
// Сборка пульта: `npm run build:remote` (режим remote, VITE_CF_REMOTE=1). В обычной сборке всё здесь
// выключено, и интерфейс ходит к локальному ядру 127.0.0.1:8790, как раньше.

export const IS_REMOTE: boolean = import.meta.env.VITE_CF_REMOTE === "1";

const KEY = "cf.remote.v1";

export interface RemotePairing {
  /** Адреса ПК (домашняя сеть, Tailscale) — пробуем по очереди. */
  hosts: string[];
  /** Адрес, который ответил последним. */
  host: string;
  port: number;
  token: string;
  deviceId: string;
  hostname: string;
  /** Для Wake-on-LAN: MAC сетевой карты ПК и широковещательный адрес его сети. */
  macs: string[];
  broadcasts: string[];
}

/** Что прочитали из QR/ссылки или ввели руками. */
export interface PairTarget {
  hosts: string[];
  port: number;
  code: string;
  macs: string[];
  broadcasts: string[];
  hostname: string;
}

export function loadPairing(storage: Storage = localStorage): RemotePairing | null {
  try {
    const p = JSON.parse(storage.getItem(KEY) ?? "null") as RemotePairing | null;
    return p && p.token && p.host && p.port ? p : null;
  } catch {
    return null;
  }
}

export function savePairing(p: RemotePairing | null, storage: Storage = localStorage): void {
  if (p) storage.setItem(KEY, JSON.stringify(p));
  else storage.removeItem(KEY);
}

const hostPort = (host: string, port: number) => (host.includes(":") ? `[${host}]:${port}` : `${host}:${port}`);

export const baseUrl = (host: string, port: number) => `http://${hostPort(host, port)}`;

/** Адрес ядра для пульта: токен — префиксом пути (`/r/<token>`), чтобы <img>/<video> тоже были с доступом. */
export function remoteCoreUrl(p: RemotePairing | null = IS_REMOTE ? loadPairing() : null): string | null {
  return p ? `${baseUrl(p.host, p.port)}/r/${p.token}` : null;
}

const split = (v: string | null) =>
  (v ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

/**
 * Разбор того, что вставили или открыли по QR:
 * - ссылка `clipfactory://pair?v=1&h=192.168.1.10,100.64.1.2&p=8791&c=ABCD2345&m=AA:BB:…&b=192.168.1.255&n=PC`;
 * - или адрес и код руками: «192.168.1.10:8791 ABCD-2345» (порт можно не писать — 8791).
 */
export function parsePairInput(text: string, code?: string): PairTarget | null {
  const t = text.trim();
  if (t.toLowerCase().startsWith("clipfactory://")) {
    let u: URL;
    try {
      u = new URL(t.replace(/^clipfactory:\/\//i, "http://x/"));
    } catch {
      return null;
    }
    const q = u.searchParams;
    const hosts = split(q.get("h"));
    const c = (q.get("c") ?? "").trim();
    if (!hosts.length || !c) return null;
    return {
      hosts,
      port: Number(q.get("p")) || 8791,
      code: c,
      macs: split(q.get("m")),
      broadcasts: split(q.get("b")),
      hostname: q.get("n") ?? "",
    };
  }
  const parts = t.split(/\s+/).filter(Boolean);
  const addr = parts[0] ?? "";
  const a = addr.replace(/^https?:\/\//, "").replace(/\/.*$/, "");
  // 192.168.1.10[:порт], имя-пк.local[:порт], [IPv6]:порт или голый IPv6
  const m =
    /^([A-Za-z0-9.-]+)(?::(\d{2,5}))?$/.exec(a) ??
    /^\[([0-9a-fA-F:.]+)\](?::(\d{2,5}))?$/.exec(a) ??
    /^([0-9a-fA-F]*:[0-9a-fA-F:.]+)()$/.exec(a);
  const c = (code ?? parts.slice(1).join("")).trim();
  if (!m || !c) return null;
  return { hosts: [m[1]], port: Number(m[2]) || 8791, code: c, macs: [], broadcasts: [], hostname: "" };
}

async function fetchTimeout(url: string, init: RequestInit = {}, ms = 4000): Promise<Response> {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms);
  try {
    return await fetch(url, { ...init, signal: ctl.signal });
  } finally {
    clearTimeout(t);
  }
}

export function deviceName(): string {
  const ua = navigator.userAgent;
  const m = /Android [\d.]+; ([^;)]+)/.exec(ua);
  return (m?.[1] ?? "Телефон").replace(/ Build\/.*$/, "").slice(0, 60);
}

/** Меняет одноразовый код на токен. Пробует адреса по очереди; сохраняет сопряжение. */
export async function pair(target: PairTarget, name = deviceName()): Promise<RemotePairing> {
  let lastErr = "Компьютер не отвечает. Телефон и ПК в одной сети? ПК не спит?";
  for (const host of target.hosts) {
    let r: Response;
    try {
      r = await fetchTimeout(`${baseUrl(host, target.port)}/api/remote/pair`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: target.code, name }),
      });
    } catch {
      continue; // этот адрес недоступен — следующий
    }
    const j = (await r.json().catch(() => ({}))) as { token?: string; device?: { id: string }; detail?: string };
    if (!r.ok || !j.token) {
      lastErr = j.detail ?? `Ошибка ${r.status}`;
      // неверный код — другие адреса того же ПК ответят так же
      if (r.status === 401 || r.status === 429 || r.status === 403) break;
      continue;
    }
    const p: RemotePairing = {
      hosts: target.hosts,
      host,
      port: target.port,
      token: j.token,
      deviceId: j.device?.id ?? "",
      hostname: target.hostname,
      macs: target.macs,
      broadcasts: target.broadcasts,
    };
    await refreshInfo(p).catch(() => undefined);
    savePairing(p);
    return p;
  }
  throw new Error(lastErr);
}

/** Обновить MAC/широковещательный адрес с ПК (пока он не спит) — для «Разбудить ПК». */
export async function refreshInfo(p: RemotePairing): Promise<RemotePairing> {
  const r = await fetchTimeout(`${remoteCoreUrl(p)}/api/remote/me`);
  if (!r.ok) throw new Error(String(r.status));
  const j = (await r.json()) as { macs?: string[]; broadcasts?: string[]; hostname?: string };
  if (j.macs?.length) p.macs = j.macs;
  if (j.broadcasts?.length) p.broadcasts = j.broadcasts;
  if (j.hostname) p.hostname = j.hostname;
  return p;
}

export type Reach = "ok" | "unpaired" | "offline";

/**
 * Проверка связи: какой адрес ПК отвечает и принят ли токен. Если ответил другой адрес
 * (дома — Wi-Fi, вне дома — Tailscale), запоминает его.
 */
export async function probe(p: RemotePairing): Promise<{ reach: Reach; pairing: RemotePairing }> {
  const hosts = [p.host, ...p.hosts.filter((h) => h !== p.host)];
  for (const host of hosts) {
    const cand = { ...p, host };
    try {
      const r = await fetchTimeout(`${remoteCoreUrl(cand)}/api/remote/me`, {}, 3000);
      if (r.status === 401 || r.status === 403) return { reach: "unpaired", pairing: p };
      if (r.ok) {
        const fresh = await refreshInfo(cand).catch(() => cand);
        if (fresh.host !== p.host || fresh.macs.join() !== p.macs.join()) savePairing(fresh);
        return { reach: "ok", pairing: fresh };
      }
    } catch {
      /* следующий адрес */
    }
  }
  return { reach: "offline", pairing: p };
}

type Invoke = (cmd: string, args?: Record<string, unknown>) => Promise<unknown>;

function invoke(): Invoke {
  const t = (window as unknown as { __TAURI__?: { core?: { invoke?: Invoke } } }).__TAURI__;
  const inv = t?.core?.invoke;
  if (!inv) throw new Error("Доступно только в приложении Clip Factory для Android");
  return inv;
}

async function call<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  try {
    return (await invoke()(cmd, args)) as T;
  } catch (e) {
    throw new Error(typeof e === "string" ? e : ((e as Error).message ?? String(e)));
  }
}

/** Wake-on-LAN с телефона, затем ждём ответа ядра (до timeoutMs). */
export async function wakeAndWait(
  p: RemotePairing,
  onTick?: (secs: number) => void,
  timeoutMs = 120_000,
): Promise<RemotePairing> {
  await call<number>("wake_pc", { macs: p.macs, broadcasts: p.broadcasts });
  const t0 = Date.now();
  let lastWake = t0;
  while (Date.now() - t0 < timeoutMs) {
    const res = await probe(p);
    if (res.reach === "ok") return res.pairing;
    if (res.reach === "unpaired") throw new Error("ПК проснулся, но этот телефон с ним больше не сопряжён");
    onTick?.(Math.round((Date.now() - t0) / 1000));
    if (Date.now() - lastWake > 20_000) {
      // пакет мог потеряться — шлём ещё раз
      lastWake = Date.now();
      await call<number>("wake_pc", { macs: p.macs, broadcasts: p.broadcasts }).catch(() => 0);
    }
    await new Promise((r) => setTimeout(r, 2000));
  }
  throw new Error(
    "ПК не ответил за 2 минуты. Он спит (а не выключен)? Wake-on-LAN включён в BIOS и в настройках сетевой карты? Телефон в той же Wi-Fi?",
  );
}

/** Скачать файл с ПК в «Загрузки» телефона. Возвращает путь. */
export const downloadToPhone = (url: string, fileName: string) => call<string>("download_file", { url, fileName });

/** Подписка на ссылки clipfactory://pair (QR, отсканированный камерой телефона). */
export function onPairLink(cb: (url: string) => void): () => void {
  const dl = (
    window as unknown as {
      __TAURI__?: {
        deepLink?: {
          getCurrent?: () => Promise<string[] | null>;
          onOpenUrl?: (f: (urls: string[]) => void) => Promise<() => void>;
        };
      };
    }
  ).__TAURI__?.deepLink;
  if (!dl) return () => undefined;
  let off: (() => void) | null = null;
  let done = false;
  const pick = (urls: string[] | null) => {
    const u = urls?.find((x) => x.toLowerCase().startsWith("clipfactory://pair"));
    if (u) cb(u);
  };
  void dl.getCurrent?.().then(pick).catch(() => undefined);
  void dl
    .onOpenUrl?.(pick)
    .then((f) => {
      if (done) f();
      else off = f;
    })
    .catch(() => undefined);
  return () => {
    done = true;
    off?.();
  };
}

/** Имя файла для ссылки «Скачать»: из атрибута download или из адреса. */
export function downloadName(a: HTMLAnchorElement): string {
  const attr = a.getAttribute("download");
  if (attr) return attr;
  try {
    const u = new URL(a.href);
    if (u.pathname.endsWith("/export.zip")) return "series.zip";
    if (u.pathname.endsWith("/cover.jpg")) return "cover.jpg";
    return u.pathname.split("/").filter(Boolean).pop() ?? "clip.mp4";
  } catch {
    return "clip.mp4";
  }
}
