/**
 * Поддельное ядро для экранных тестов: GET отдают записанные ответы настоящего ядра
 * (fixtures/core.json, см. core/scripts/ui_fixtures.py), изменения — через on(). Все запросы пишутся в calls,
 * запросы без ответа — в missing (тест может проверить, что экран не просит неизвестного).
 */
import { vi } from "vitest";
import fixtures from "./fixtures/core.json";

export type Call = {
  method: string;
  path: string;
  query: string;
  body: unknown;
};
type Handler = (c: Call) => unknown;

export const FIX = fixtures as Record<string, unknown>;

export function fix<T>(key: string): T {
  if (!(key in FIX)) throw new Error(`нет фикстуры ${key}`);
  return structuredClone(FIX[key]) as T;
}

export class FakeCore {
  calls: Call[] = [];
  missing: string[] = [];
  down = false;
  private handlers = new Map<string, Handler>();

  /** Ответ на «METHOD /api/path» (путь без адреса ядра и без query). Функция получает запрос. */
  on(key: string, reply: Handler): this;
  on(key: string, reply: object): this;
  on(key: string, reply: unknown): this {
    const h: Handler =
      typeof reply === "function"
        ? (reply as Handler)
        : reply instanceof Response
          ? () => reply.clone()
          : () => structuredClone(reply);
    this.handlers.set(key, h);
    return this;
  }

  sent(key: string): Call[] {
    return this.calls.filter((c) => `${c.method} ${c.path}` === key);
  }

  install(): this {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        if (this.down) throw new TypeError("Failed to fetch");
        const url = new URL(String(input), "http://core");
        const method = (init?.method ?? "GET").toUpperCase();
        let body: unknown = init?.body;
        if (typeof body === "string") {
          try {
            body = JSON.parse(body);
          } catch {
            /* не JSON */
          }
        }
        const call = { method, path: url.pathname, query: url.search, body };
        this.calls.push(call);
        const key = `${method} ${url.pathname}`;
        const h = this.handlers.get(key);
        let data: unknown;
        if (h) data = h(call);
        else if (method === "GET" && key in FIX)
          data = structuredClone(FIX[key]);
        else {
          this.missing.push(key);
          return new Response(
            JSON.stringify({ detail: `нет ответа для ${key}` }),
            { status: 404 },
          );
        }
        if (data instanceof Response) return data;
        return new Response(JSON.stringify(data), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }),
    );
    return this;
  }
}

/** Ошибка ядра с текстом detail, как отвечает FastAPI. */
export const fail = (status: number, detail: string) =>
  new Response(JSON.stringify({ detail }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
