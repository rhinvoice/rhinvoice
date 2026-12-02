/**
 * The languages of the docs and where their pages live: English at /docs/, the others below
 * /docs/<code>/ with the same paths.
 */
export const LANGUAGES = ["de", "en", "fr", "it"] as const;
export type Language = (typeof LANGUAGES)[number];

/**
 * Sections that exist in German only: the guides on e-invoicing (Ratgeber) explain German,
 * Austrian and Swiss law, and an unchecked translation of legal text is a risk. They live at
 * /docs/de/<section>/ and have no twin in the other languages.
 */
export const GERMAN_ONLY = ["ratgeber"] as const;

/** Whether a docs path belongs to a section that exists in German only. */
export function isGermanOnly(pathname: string): boolean {
  return GERMAN_ONLY.some((section) => pathname.startsWith(`/docs/de/${section}/`));
}

/** The language of a Starlight route ("en" for anything unknown). */
export function languageOf(lang: string): Language {
  return (LANGUAGES as readonly string[]).includes(lang) ? (lang as Language) : "en";
}

/** The docs path prefix of a language: "/docs/" for English, "/docs/de/" for German. */
export function docsBase(lang: string): string {
  const language = languageOf(lang);
  return language === "en" ? "/docs/" : `/docs/${language}/`;
}

/** The same docs page in another language; the docs start page there if it has none. */
export function languagePath(pathname: string, from: string, to: string): string {
  if (isGermanOnly(pathname) && languageOf(to) !== "de") return docsBase(to);
  const rest = pathname.startsWith(docsBase(from)) ? pathname.slice(docsBase(from).length) : "";
  return `${docsBase(to)}${rest}`;
}

/** The landing page in the language of the docs page. */
export function websiteHref(lang: string): string {
  const language = languageOf(lang);
  return language === "en" ? "https://rhinvoice.com/" : `https://rhinvoice.com/${language}/`;
}
