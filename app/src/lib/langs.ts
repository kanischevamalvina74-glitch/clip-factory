/** Языки роликов и голосов. Язык голоса приходит из каталога ядра (`lang`), у русских голосов его может не быть. */
export const LANG_NAMES: Record<string, string> = {
  ru: "Русский",
  en: "Английский",
  es: "Испанский",
  de: "Немецкий",
  fr: "Французский",
  pt: "Португальский",
  it: "Итальянский",
  uk: "Украинский",
};

export const langName = (id: string) => LANG_NAMES[id] ?? id.toUpperCase();

export const voiceLang = (v: { lang?: string }) => v.lang || "ru";

/** Голоса языка ролика — первыми, остальные — отдельной группой. */
export function splitByLang<T extends { lang?: string }>(
  list: T[],
  lang: string,
): { own: T[]; other: T[] } {
  return {
    own: list.filter((v) => voiceLang(v) === lang),
    other: list.filter((v) => voiceLang(v) !== lang),
  };
}
