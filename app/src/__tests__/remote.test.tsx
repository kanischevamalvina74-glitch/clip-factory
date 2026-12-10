import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  downloadName,
  loadPairing,
  pair,
  parsePairInput,
  probe,
  remoteCoreUrl,
  savePairing,
  wakeAndWait,
  type RemotePairing,
} from "../remote";
import { PairScreen, RemoteAccessSection } from "../remoteUi";

type W = { __TAURI__?: unknown };

afterEach(() => {
  cleanup();
  localStorage.clear();
  delete (window as unknown as W).__TAURI__;
});

const LINK =
  "clipfactory://pair?v=1&h=192.168.1.10,100.101.1.2&p=8791&c=ABCD2345&m=AA:BB:CC:DD:EE:FF&b=192.168.1.255&n=home-pc";

const P: RemotePairing = {
  hosts: ["192.168.1.10", "100.101.1.2"],
  host: "192.168.1.10",
  port: 8791,
  token: "cfr_tok",
  deviceId: "d1",
  hostname: "home-pc",
  macs: ["AA:BB:CC:DD:EE:FF"],
  broadcasts: ["192.168.1.255"],
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("разбор сопряжения", () => {
  it("ссылка из QR", () => {
    expect(parsePairInput(LINK)).toEqual({
      hosts: ["192.168.1.10", "100.101.1.2"],
      port: 8791,
      code: "ABCD2345",
      macs: ["AA:BB:CC:DD:EE:FF"],
      broadcasts: ["192.168.1.255"],
      hostname: "home-pc",
    });
  });

  it("адрес и код руками, порт по умолчанию", () => {
    expect(parsePairInput("192.168.1.10", "ABCD-2345")).toMatchObject({ hosts: ["192.168.1.10"], port: 8791, code: "ABCD-2345" });
    expect(parsePairInput("http://10.0.0.5:9000/ abcd2345")).toMatchObject({ hosts: ["10.0.0.5"], port: 9000, code: "abcd2345" });
    expect(parsePairInput("192.168.1.10")).toBeNull();
    expect(parsePairInput("clipfactory://pair?v=1&p=8791")).toBeNull();
  });

  it("адрес ядра с токеном в пути", () => {
    expect(remoteCoreUrl(P)).toBe("http://192.168.1.10:8791/r/cfr_tok");
    expect(remoteCoreUrl(null)).toBeNull();
    savePairing(P);
    expect(loadPairing()).toEqual(P);
    savePairing(null);
    expect(loadPairing()).toBeNull();
  });

  it("имя файла для скачивания", () => {
    const a = document.createElement("a");
    a.href = "http://h:8791/r/t/api/projects/p1/video?v=1";
    a.setAttribute("download", "Ролик.mp4");
    expect(downloadName(a)).toBe("Ролик.mp4");
    a.removeAttribute("download");
    a.href = "http://h:8791/r/t/api/series/s1/export.zip";
    expect(downloadName(a)).toBe("series.zip");
  });
});

describe("сопряжение по сети", () => {
  it("первый адрес недоступен — берёт второй и сохраняет токен", async () => {
    const f = vi.fn(async (url: string, _init?: RequestInit) => {
      void _init;
      if (url.startsWith("http://192.168.1.10")) throw new TypeError("network");
      if (url.endsWith("/api/remote/pair")) return json({ token: "cfr_new", device: { id: "dev" } });
      if (url.endsWith("/api/remote/me")) return json({ macs: ["11:22:33:44:55:66"], broadcasts: ["10.0.0.255"], hostname: "pc" });
      return json({}, 404);
    });
    vi.stubGlobal("fetch", f);
    const p = await pair(parsePairInput(LINK)!, "Pixel");
    expect(p.host).toBe("100.101.1.2");
    expect(p.token).toBe("cfr_new");
    expect(p.macs).toEqual(["11:22:33:44:55:66"]);
    expect(loadPairing()?.token).toBe("cfr_new");
    const body = JSON.parse(f.mock.calls.find((c) => String(c[0]).endsWith("/pair"))![1]!.body as string);
    expect(body).toEqual({ code: "ABCD2345", name: "Pixel" });
  });

  it("неверный код — понятная ошибка, другие адреса не пробует", async () => {
    const f = vi.fn(async () => json({ detail: "Код неверный или устарел" }, 401));
    vi.stubGlobal("fetch", f);
    await expect(pair(parsePairInput(LINK)!)).rejects.toThrow("Код неверный");
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("проверка связи: офлайн, отозван, на связи", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("x"))));
    expect((await probe(P)).reach).toBe("offline");
    vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "x" }, 401)));
    expect((await probe(P)).reach).toBe("unpaired");
    vi.stubGlobal("fetch", vi.fn(async () => json({ macs: P.macs, broadcasts: P.broadcasts })));
    expect((await probe(P)).reach).toBe("ok");
  });

  it("«Разбудить ПК»: пакет через Rust, потом ждёт ответа ядра", async () => {
    const invoke = vi.fn(async () => 6);
    (window as unknown as W).__TAURI__ = { core: { invoke } };
    let n = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => (n++ < 2 ? Promise.reject(new TypeError("спит")) : json({ macs: P.macs }))),
    );
    vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 50 });
    try {
      const res = await wakeAndWait(P, undefined, 60_000);
      expect(res.host).toBe("192.168.1.10");
    } finally {
      vi.useRealTimers();
    }
    expect(invoke).toHaveBeenCalledWith("wake_pc", { macs: P.macs, broadcasts: P.broadcasts });
  });
});

describe("экраны", () => {
  it("экран сопряжения: ошибка на пустой код", async () => {
    render(<PairScreen onPaired={() => undefined} />);
    fireEvent.change(screen.getByPlaceholderText("192.168.1.10:8791"), { target: { value: "192.168.1.10" } });
    fireEvent.click(screen.getByText("Подключить"));
    expect(await screen.findByText(/Вставьте ссылку из QR/)).toBeTruthy();
  });

  it("раздел на ПК: включение и код с QR", async () => {
    const status = {
      enabled: false,
      bind: "0.0.0.0",
      port: 8791,
      running: false,
      error: null,
      disabled_reason: null,
      network: { hostname: "pc", addresses: [{ interface: "eth0", address: "192.168.1.10", mac: "AA:BB:CC:DD:EE:FF", tailscale: false, private: true }], macs: [], broadcasts: [] },
      devices: [] as unknown[],
    };
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/api/remote") && init?.method === "PUT") {
        Object.assign(status, { enabled: true, running: true });
        return json(status);
      }
      if (url.endsWith("/api/remote")) return json(status);
      if (url.endsWith("/api/remote/pairing"))
        return json({ code: "ABCD-2345", expires_in: 300, payload: LINK, qr_svg: "<svg></svg>", hosts: ["192.168.1.10"], port: 8791 });
      return json({}, 404);
    });
    vi.stubGlobal("fetch", f);
    render(<RemoteAccessSection />);
    fireEvent.click(await screen.findByText("Разрешить подключение с телефона"));
    fireEvent.click(await screen.findByText("Подключить телефон"));
    expect(await screen.findByText("ABCD-2345")).toBeTruthy();
    expect(screen.getByLabelText("QR-код для телефона").innerHTML).toContain("<svg");
    await waitFor(() => expect(screen.getByText(/Ядро слушает сеть/)).toBeTruthy());
  });
});
