/** События от фонового процесса: по одной строке JSON на событие. */

export type Word = { text: string; filler: boolean };

export type UiEvent =
  | { type: "started"; id: number }
  | { type: "level"; id: number; level: number }
  | { type: "silent"; id: number; silent: boolean }
  | { type: "draft"; id: number; words: Word[] }
  | { type: "recognizing"; id: number }
  | { type: "done"; id: number; words: Word[] }
  | { type: "empty"; id: number }
  | { type: "copied"; id: number; message: string }
  | { type: "error"; id: number; message: string };

const isWord = (w: unknown): boolean =>
  typeof w === "object" && w !== null && typeof (w as Word).text === "string" && typeof (w as Word).filler === "boolean";

const FIELDS: Record<UiEvent["type"], (e: Record<string, unknown>) => boolean> = {
  started: () => true,
  level: (e) => typeof e.level === "number",
  silent: (e) => typeof e.silent === "boolean",
  draft: (e) => Array.isArray(e.words) && e.words.every(isWord),
  recognizing: () => true,
  done: (e) => Array.isArray(e.words) && e.words.every(isWord),
  empty: () => true,
  copied: (e) => typeof e.message === "string",
  error: (e) => typeof e.message === "string",
};

/** null для всего, что не похоже на событие: такие строки пропускаются. */
export function parseEvent(line: string): UiEvent | null {
  let e: unknown;
  try {
    e = JSON.parse(line);
  } catch {
    return null;
  }
  if (typeof e !== "object" || e === null) return null;
  const { type, id } = e as Record<string, unknown>;
  if (typeof type !== "string" || typeof id !== "number" || !Object.hasOwn(FIELDS, type)) return null;
  return FIELDS[type as UiEvent["type"]](e as Record<string, unknown>) ? (e as UiEvent) : null;
}
