/** Всё приложение целиком, без экрана: поддельный фоновый процесс шлёт события, читаем видимое. */
import { copyFileSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { _electron } from "playwright-core";
import { FakeBackend } from "../fake/backend.ts";

const overlay = path.join(import.meta.dirname, "..");
const executablePath = createRequire(import.meta.url)("electron") as unknown as string;

export const ETHEREAL = `mode = "dark"
accent = "#7d82d9"
muted = "#6d7db6"
background = "#060B1E"
dark_background = "#040816"
foreground = "#ffcead"
red = "#ED5B5A"
yellow = "#E9BB4F"
`;

export async function startOverlay(env: Record<string, string> = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), "ks-overlay-"));
  const theme = path.join(dir, "colors.toml");
  writeFileSync(theme, ETHEREAL);
  const socket = path.join(dir, "ui.sock");
  let backend = await FakeBackend.listen(socket);

  const clean: Record<string, string> = {
    ...(process.env as Record<string, string>),
    KEEPSILENCE_UI_SOCKET: socket,
    KEEPSILENCE_THEME_FILE: theme,
    KEEPSILENCE_UNMANAGED: "1",
    ...env,
  };
  delete clean.HYPRLAND_INSTANCE_SIGNATURE; // тесты не трогают настоящий экран
  const app = await _electron.launch({
    executablePath,
    args: [overlay, "--ozone-platform=headless", `--user-data-dir=${path.join(dir, "user")}`],
    env: clean,
  });
  const page = await app.firstWindow();
  // Без экрана у окна нет настоящего размера: задаём тот, что на Hyprland.
  await page.setViewportSize({ width: 620, height: 200 });
  await backend.client();

  const windowUp = () => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]!.isVisible());

  /** Что человек видит прямо сейчас. */
  const look = () =>
    page.evaluate(() => {
      const $ = (s: string) => document.querySelector<HTMLElement>(s)!;
      const view = $("#view").getBoundingClientRect();
      const inView = [...document.querySelectorAll<HTMLElement>("#roll .word")].filter((word) => {
        const box = word.getBoundingClientRect();
        const style = getComputedStyle(word);
        return box.width > 1 && style.visibility === "visible" && !word.classList.contains("gone") &&
          box.top >= view.top - 1 && box.bottom <= view.bottom + 1;
      });
      const chip = getComputedStyle($("#chip"));
      return {
        phase: $("#overlay").dataset.phase!,
        opacity: Number(getComputedStyle($("#overlay")).opacity),
        text: inView.map((word) => word.textContent!.trim()).join(" "),
        message: $("#message").hidden ? "" : $("#message").textContent!,
        messageColor: getComputedStyle($("#message")).color,
        chars: Number($("#chars").textContent),
        chip: $("#chip").textContent!,
        chipFill: chip.backgroundColor,
        chipGlows: chip.boxShadow !== "none",
        textHeight: Math.round(view.height),
        redWords: [...document.querySelectorAll("#roll .filler.marked:not(.gone) i")].map((i) => i.textContent!),
      };
    });

  type Look = Awaited<ReturnType<typeof look>>;

  /** Ждёт, пока видимое станет таким, и возвращает его. */
  async function until(what: string, ok: (seen: Look) => boolean, ms = 3000): Promise<Look> {
    const end = Date.now() + ms;
    for (;;) {
      const seen = await look();
      if (ok(seen)) return seen;
      if (Date.now() > end) throw new Error(`не дождались: ${what}\n${JSON.stringify(seen, null, 2)}`);
      await sleep(30);
    }
  }

  async function untilWindow(up: boolean, ms = 3000) {
    const end = Date.now() + ms;
    while ((await windowUp()) !== up) {
      if (Date.now() > end) throw new Error(`окно так и не ${up ? "появилось" : "скрылось"}`);
      await sleep(30);
    }
  }

  return {
    app,
    page,
    theme,
    look,
    until,
    windowUp,
    untilWindow,
    get backend() {
      return backend;
    },
    async restartBackend(downMs: number) {
      await backend.close();
      await sleep(downMs);
      backend = await FakeBackend.listen(socket);
      await backend.client();
    },
    setTheme: (toml: string) => writeFileSync(theme, toml),
    copyTheme: (from: string) => copyFileSync(from, theme),
    async close() {
      await app.close();
      await backend.close();
      rmSync(dir, { recursive: true, force: true });
    },
  };
}
