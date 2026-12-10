// Экран сопряжения и полоска связи на телефоне (Android-«пульт»), раздел «Доступ с телефона» на ПК.
import { useCallback, useEffect, useRef, useState } from "react";
import { CORE_URL } from "./api";
import {
  downloadName,
  downloadToPhone,
  IS_REMOTE,
  loadPairing,
  onPairLink,
  pair,
  parsePairInput,
  probe,
  savePairing,
  wakeAndWait,
  type Reach,
  type RemotePairing,
} from "./remote";
import { Field } from "./ui";
import "./remote.css";

// ---------- телефон ----------

/** На телефоне: без сопряжения — экран сопряжения; с ним — полоска связи сверху и обычный интерфейс. */
export function RemoteGate({ children }: { children: React.ReactNode }) {
  const [pairing, setPairing] = useState<RemotePairing | null>(() => (IS_REMOTE ? loadPairing() : null));
  useEffect(() => {
    if (IS_REMOTE) document.body.classList.add("cf-remote");
  }, []);
  if (!IS_REMOTE) return <>{children}</>;
  if (!pairing) return <PairScreen onPaired={() => window.location.reload()} />;
  return (
    <div className="remote-wrap">
      <RemoteBar pairing={pairing} onForget={() => setPairing(null)} />
      <DownloadInterceptor />
      <div className="remote-body">{children}</div>
    </div>
  );
}

export function PairScreen({ onPaired }: { onPaired: (p: RemotePairing) => void }) {
  const [text, setText] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = useCallback(
    async (input: string, c?: string) => {
      const target = parsePairInput(input, c);
      if (!target) {
        setError("Вставьте ссылку из QR (clipfactory://pair…) или адрес ПК и код с экрана компьютера");
        return;
      }
      setBusy(true);
      setError("");
      try {
        onPaired(await pair(target));
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [onPaired],
  );

  // QR, отсканированный камерой телефона, открывает приложение ссылкой clipfactory://pair?…
  useEffect(
    () =>
      onPairLink((url) => {
        setText(url);
        void run(url);
      }),
    [run],
  );

  const isLink = text.trim().toLowerCase().startsWith("clipfactory://");
  return (
    <div className="remote-pair">
      <h1>Пульт Clip Factory</h1>
      <p className="muted">
        Ролики делает ваш компьютер, телефон только управляет. На ПК откройте «Настройки» → «Доступ с телефона», включите
        его и нажмите «Подключить телефон».
      </p>
      <ol className="muted small remote-steps">
        <li>Отсканируйте QR камерой телефона — приложение откроется само.</li>
        <li>Или вставьте сюда ссылку из QR, или введите адрес ПК и код.</li>
      </ol>
      <Field label="Ссылка из QR или адрес ПК" hint="Например, 192.168.1.10:8791">
        <input
          value={text}
          autoCapitalize="off"
          autoCorrect="off"
          inputMode="url"
          placeholder="192.168.1.10:8791"
          onChange={(e) => setText(e.target.value)}
        />
      </Field>
      {!isLink && (
        <Field label="Код с экрана ПК" hint="8 символов, действует 5 минут">
          <input
            value={code}
            autoCapitalize="characters"
            autoCorrect="off"
            placeholder="ABCD-2345"
            maxLength={12}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
          />
        </Field>
      )}
      <button className="btn primary full" disabled={busy || !text.trim()} onClick={() => void run(text, isLink ? undefined : code)}>
        {busy ? "Подключаюсь…" : "Подключить"}
      </button>
      {error && <div className="form-error">{error}</div>}
      <p className="faint small">
        Телефон и ПК должны быть в одной Wi-Fi-сети. Вне дома — через Tailscale (см. инструкцию).
      </p>
    </div>
  );
}

function RemoteBar({ pairing, onForget }: { pairing: RemotePairing; onForget: () => void }) {
  const [p, setP] = useState(pairing);
  const [reach, setReach] = useState<Reach | "checking">("checking");
  const [waking, setWaking] = useState<number | null>(null);
  const [msg, setMsg] = useState("");
  const [menu, setMenu] = useState(false);

  const check = useCallback(async () => {
    const r = await probe(p);
    setReach(r.reach);
    if (r.pairing.host !== p.host) {
      // ответил другой адрес (Wi-Fi ↔ Tailscale): адрес ядра зашит в интерфейс при запуске — перезагружаем
      window.location.reload();
      return;
    }
    setP(r.pairing);
  }, [p]);

  useEffect(() => {
    void check();
    const t = window.setInterval(() => {
      if (waking === null) void check();
    }, 15000);
    return () => window.clearInterval(t);
  }, [check, waking]);

  async function wake() {
    setMsg("");
    setWaking(0);
    try {
      const fresh = await wakeAndWait(p, (s) => setWaking(s));
      setP(fresh);
      setReach("ok");
      window.location.reload(); // интерфейс заново спросит ядро
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setWaking(null);
    }
  }

  function forget() {
    // токен на ПК отзываем, если ПК на связи; иначе его можно удалить в настройках на ПК
    void fetch(`${CORE_URL}/api/remote/me`, { method: "DELETE" }).catch(() => undefined);
    savePairing(null);
    onForget();
    window.location.reload();
  }

  const label =
    reach === "ok"
      ? `ПК на связи${p.hostname ? ` · ${p.hostname}` : ""}`
      : reach === "unpaired"
        ? "ПК не узнаёт телефон — подключите заново"
        : reach === "offline"
          ? "ПК спит или недоступен"
          : "Проверяю связь…";
  return (
    <div className="remote-bar">
      <span className={"status-dot" + (reach === "ok" ? "" : " off")} />
      <span className="remote-bar-label">{waking !== null ? `Бужу ПК… ${waking} с` : label}</span>
      {reach !== "ok" && reach !== "unpaired" && (
        <button className="btn primary small" disabled={waking !== null || !p.macs.length} onClick={() => void wake()}>
          Разбудить ПК
        </button>
      )}
      {reach === "unpaired" && (
        <button className="btn primary small" onClick={forget}>
          Подключить
        </button>
      )}
      <button className="btn ghost small" onClick={() => setMenu((m) => !m)} aria-label="Ещё">
        ⋯
      </button>
      {menu && (
        <div className="remote-menu">
          <button className="btn ghost small" onClick={() => void check()}>
            Проверить связь
          </button>
          <button className="btn ghost small" onClick={forget}>
            Отключить телефон
          </button>
        </div>
      )}
      {(msg || (!p.macs.length && reach === "offline")) && (
        <div className="remote-bar-msg">
          {msg || "Нет MAC-адреса ПК: включите ПК и подключите телефон заново — тогда кнопка «Разбудить» заработает."}
        </div>
      )}
    </div>
  );
}

/** «Скачать» на телефоне: ссылки на ядро сохраняются в «Загрузки» через Rust, а не открываются в WebView. */
function DownloadInterceptor() {
  const [note, setNote] = useState("");
  const timer = useRef<number | null>(null);
  useEffect(() => {
    function onClick(e: MouseEvent) {
      const a = (e.target as HTMLElement | null)?.closest?.("a");
      if (!a || !a.href.startsWith(CORE_URL)) return;
      const isDownload =
        a.hasAttribute("download") || /\/export\.zip|[?&]download=true|\/video(\?|$)|\/download\//.test(a.href);
      if (!isDownload) return;
      e.preventDefault();
      const name = downloadName(a);
      setNote(`Скачиваю «${name}»…`);
      downloadToPhone(a.href, name)
        .then((path) => setNote(`Сохранено: ${path}`))
        .catch((err: Error) => setNote(err.message))
        .finally(() => {
          if (timer.current) window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => setNote(""), 8000);
        });
    }
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);
  return note ? <div className="remote-toast">{note}</div> : null;
}

// ---------- ПК: «Доступ с телефона» ----------

interface RemoteDevice {
  id: string;
  name: string;
  created_at: number;
  last_seen: number;
  last_ip?: string;
}

interface RemoteStatus {
  enabled: boolean;
  bind: string;
  port: number;
  running: boolean;
  error: string | null;
  disabled_reason: string | null;
  network: {
    hostname: string;
    addresses: { interface: string; address: string; mac: string | null; tailscale: boolean; private: boolean }[];
    macs: string[];
    broadcasts: string[];
  };
  devices: RemoteDevice[];
}

interface PairCode {
  code: string;
  expires_in: number;
  payload: string;
  qr_svg: string | null;
  hosts: string[];
  port: number;
}

async function rreq<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(CORE_URL + path, { ...init, headers: { "Content-Type": "application/json" } });
  const j = (await r.json().catch(() => ({}))) as { detail?: string };
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : String(r.status));
  return j as T;
}

export const remoteApi = {
  status: () => rreq<RemoteStatus>("/api/remote"),
  set: (patch: Partial<Pick<RemoteStatus, "enabled" | "bind" | "port">>) =>
    rreq<RemoteStatus>("/api/remote", { method: "PUT", body: JSON.stringify(patch) }),
  newCode: () => rreq<PairCode>("/api/remote/pairing", { method: "POST" }),
  cancelCode: () => rreq<{ ok: boolean }>("/api/remote/pairing", { method: "DELETE" }),
  revoke: (id: string) => rreq<{ ok: boolean }>(`/api/remote/devices/${encodeURIComponent(id)}`, { method: "DELETE" }),
};

const when = (ts: number) => (ts ? new Date(ts * 1000).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" }) : "—");

/** Раздел настроек на ПК. На телефоне не показывается (там управлять доступом нельзя). */
export function RemoteAccessSection() {
  const [st, setSt] = useState<RemoteStatus | null>(null);
  const [code, setCode] = useState<PairCode | null>(null);
  const [left, setLeft] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [port, setPort] = useState("");
  const [bind, setBind] = useState("");

  const load = useCallback(() => {
    remoteApi
      .status()
      .then((s) => {
        setSt(s);
        setPort(String(s.port));
        setBind(s.bind);
      })
      .catch((e: Error) => setError(e.message === "404" ? "" : e.message));
  }, []);
  useEffect(load, [load]);

  useEffect(() => {
    if (!code) return;
    const until = Date.now() + code.expires_in * 1000;
    const t = window.setInterval(() => {
      const s = Math.max(0, Math.round((until - Date.now()) / 1000));
      setLeft(s);
      if (s === 0) setCode(null);
      if (s % 5 === 0) load(); // телефон подключился — появится в списке
    }, 1000);
    setLeft(code.expires_in);
    return () => window.clearInterval(t);
  }, [code, load]);

  if (IS_REMOTE || !st) return null;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      load();
    }
  }

  const devCount = st.devices.length;
  return (
    <>
      <h3>Доступ с телефона</h3>
      <div className="muted small">
        Телефон с приложением «Пульт Clip Factory» управляет этим компьютером: создаёт и рендерит ролики, скачивает
        готовые. Вся работа (рендер, голоса, кадры, MuseTalk) идёт здесь, на ПК.
      </div>
      {st.disabled_reason ? (
        <div className="faint small">{st.disabled_reason}</div>
      ) : (
        <label className="row gap">
          <input
            type="checkbox"
            checked={st.enabled}
            disabled={busy}
            onChange={(e) => void act(() => remoteApi.set({ enabled: e.target.checked }))}
          />
          <span>Разрешить подключение с телефона</span>
        </label>
      )}
      {st.enabled && (
        <>
          <div className={st.running ? "ok-msg" : "form-error"}>
            {st.running
              ? `Ядро слушает сеть: ${st.bind}:${st.port}. Без токена телефона доступа нет.`
              : (st.error ?? "Сервер для телефона не запущен")}
          </div>
          <div className="muted small">
            Адреса ПК:{" "}
            {st.network.addresses.length
              ? st.network.addresses
                  .map((a) => `${a.address}${a.tailscale ? " (Tailscale)" : ""}${a.mac ? ` · MAC ${a.mac}` : ""}`)
                  .join("; ")
              : "не найдены"}
          </div>
          <div className="row gap">
            <button className="btn primary" disabled={busy || !st.running} onClick={() => void act(async () => setCode(await remoteApi.newCode()))}>
              Подключить телефон
            </button>
            {code && (
              <button className="btn ghost" onClick={() => void act(async () => (await remoteApi.cancelCode(), setCode(null)))}>
                Отменить код
              </button>
            )}
          </div>
          {code && (
            <div className="remote-code">
              {code.qr_svg && (
                <div className="remote-qr" aria-label="QR-код для телефона" dangerouslySetInnerHTML={{ __html: code.qr_svg }} />
              )}
              <div className="stack">
                <div className="muted small">Отсканируйте камерой телефона или введите в приложении:</div>
                <div>
                  Адрес: <b>{code.hosts[0] ?? "?"}:{code.port}</b>
                </div>
                <div>
                  Код: <b className="remote-code-text">{code.code}</b>
                </div>
                <div className="faint small">Код одноразовый, действует ещё {left} с</div>
              </div>
            </div>
          )}
          <h4>Телефоны ({devCount})</h4>
          {devCount === 0 && <div className="faint small">Пока ни одного.</div>}
          {st.devices.map((d) => (
            <div key={d.id} className="row gap remote-device">
              <span className="grow">
                <b>{d.name}</b>
                <span className="faint small">
                  {" "}
                  · подключён {when(d.created_at)} · был в сети {when(d.last_seen)}
                  {d.last_ip ? ` · ${d.last_ip}` : ""}
                </span>
              </span>
              <button className="btn ghost small" disabled={busy} onClick={() => void act(() => remoteApi.revoke(d.id))}>
                Отключить
              </button>
            </div>
          ))}
          <details className="small">
            <summary>Сеть и порт</summary>
            <div className="row gap">
              <Field label="Адрес" hint="0.0.0.0 — все сети ПК; или один адрес, например 192.168.1.10">
                <input value={bind} onChange={(e) => setBind(e.target.value)} />
              </Field>
              <Field label="Порт">
                <input value={port} inputMode="numeric" onChange={(e) => setPort(e.target.value.replace(/\D/g, ""))} />
              </Field>
            </div>
            <button className="btn ghost small" disabled={busy} onClick={() => void act(() => remoteApi.set({ bind, port: Number(port) }))}>
              Применить
            </button>
          </details>
          <details className="small">
            <summary>Как будить ПК с телефона (Wake-on-LAN)</summary>
            <ul className="muted">
              <li>ПК должен <b>спать</b> («Сон»), а не быть выключен: из выключения по сети просыпаются не все ПК.</li>
              <li>
                BIOS/UEFI: включите «Wake on LAN» / «Power On By PCI-E» / «Resume by LAN»; ErP/«Deep Sleep» — выключить.
              </li>
              <li>
                Windows: Диспетчер устройств → сетевая карта → «Управление электропитанием»: «Разрешить этому устройству
                выводить компьютер из ждущего режима» и «Только с помощью магического пакета»; на вкладке
                «Дополнительно» — «Wake on Magic Packet» = Вкл.
              </li>
              <li>Linux: sudo ethtool -s &lt;карта&gt; wol g (и сохранить через NetworkManager: 802-3-ethernet.wake-on-lan magic).</li>
              <li>ПК лучше подключить кабелем: по Wi-Fi пробуждение работает редко.</li>
              <li>Будить можно только из той же сети (дома). Через Tailscale ролики делать можно, будить — нет.</li>
              <li>Окно Clip Factory не закрывайте: при закрытии ядро останавливается. Свернуть и уйти в сон — можно.</li>
              <li>Брандмауэр Windows спросит про clipfactory-core — разрешите для «Частных сетей».</li>
            </ul>
          </details>
        </>
      )}
      {error && <div className="form-error">{error}</div>}
    </>
  );
}
