/** Цвета Окошка из темы Omarchy. Дымка под текстом всегда тёмная, и на светлых темах тоже. */
import { readFileSync, watchFile, unwatchFile } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";

export type Palette = {
  shade: string; // дымка и текст на белой плашке
  glow: string; // тёплое свечение букв и плашки
  plate: string; // белая плашка
  core: string; // центр кольца и галочка
  text: string;
  dim: string;
  accent: string;
  warn: string;
  bad: string;
};

type Rgb = [number, number, number];

export const THEME_FILE =
  process.env.KEEPSILENCE_THEME_FILE ?? path.join(homedir(), ".local/state/omarchy/current/theme/colors.toml");

const WHITE: Rgb = [255, 255, 255];
// Тема ethereal: с неё рисовался образец, она же запасная.
const FALLBACK = {
  mode: "dark",
  foreground: "#ffcead",
  background: "#060B1E",
  dark_background: "#040816",
  muted: "#6d7db6",
  accent: "#7d82d9",
  red: "#ED5B5A",
  yellow: "#E9BB4F",
};

const rgb = (hex: string): Rgb => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as Rgb;
const hex = (c: Rgb) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
/** Доля `share` цвета a, остальное b. */
const mix = (a: Rgb, b: Rgb, share: number): Rgb => a.map((v, i) => v * share + b[i]! * (1 - share)) as Rgb;

function luminance(c: Rgb): number {
  const [r, g, b] = c.map((v) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  }) as Rgb;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const contrast = (a: Rgb, b: Rgb) => {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
};

/** Осветляет цвет, пока он не станет читаться на дымке. */
function readable(color: Rgb, shade: Rgb, minimum: number): Rgb {
  let result = color;
  for (let share = 0.9; contrast(result, shade) < minimum && share > 0; share -= 0.1) result = mix(color, WHITE, share);
  return result;
}

export function palette(toml: string): Palette {
  const found = Object.fromEntries(
    [...toml.matchAll(/^\s*(\w+)\s*=\s*"([^"]*)"/gm)].map((m) => [m[1]!, m[2]!]),
  ) as Record<string, string>;
  const pick = (key: keyof typeof FALLBACK) => {
    const value = found[key];
    return value && /^#[0-9a-f]{6}/i.test(value) ? value : FALLBACK[key];
  };
  const light = found.mode === "light";
  // На светлой теме тёмный и светлый цвета меняются местами.
  const shade = light ? mix(rgb(pick("foreground")), [0, 0, 0], 0.45) : rgb(pick("dark_background"));
  const paper = rgb(light ? pick("background") : pick("foreground"));
  const dim = light ? mix(paper, shade, 0.6) : rgb(pick("muted"));
  return {
    shade: hex(shade),
    glow: hex(paper),
    plate: hex(mix(paper, WHITE, 0.4)),
    core: hex(mix(paper, WHITE, 0.5)),
    text: hex(readable(mix(mix(paper, WHITE, 0.45), shade, 0.9), shade, 8)),
    dim: hex(readable(dim, shade, 4.2)),
    accent: hex(readable(rgb(pick("accent")), shade, 4.5)),
    warn: hex(readable(rgb(pick("yellow")), shade, 6)),
    bad: hex(readable(rgb(pick("red")), shade, 4.5)),
  };
}

/** Сразу отдаёт текущую палитру и повторяет это после каждой смены темы. */
export function watchTheme(onChange: (colors: Palette) => void): () => void {
  let last = "";
  const read = () => {
    let toml: string;
    try {
      toml = readFileSync(THEME_FILE, "utf8");
    } catch {
      toml = ""; // во время смены темы каталог на миг пропадает
      if (last) return;
    }
    const colors = palette(toml);
    const next = JSON.stringify(colors);
    if (next !== last) onChange(colors);
    last = next;
  };
  read();
  // Omarchy заменяет каталог темы целиком, поэтому следим за путём, а не за файлом.
  watchFile(THEME_FILE, { interval: 700 }, read);
  return () => unwatchFile(THEME_FILE, read);
}
