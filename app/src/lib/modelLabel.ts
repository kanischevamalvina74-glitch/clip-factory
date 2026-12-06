import type { Settings } from "../types";

/** Короткий бейдж провайдера LLM: «Ollama · локально» либо «API». */
export function modelBadge(s: Settings | null): string {
  if (!s) return "—";
  return s.llm.provider === "ollama" ? "Ollama · локально" : "API";
}

/** Имя модели из настроек — для подписи в шапке. */
export function modelName(s: Settings | null): string {
  if (!s) return "";
  return s.llm.provider === "ollama" ? s.llm.ollama_model : s.llm.api_model;
}
