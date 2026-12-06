/** Окно Окошка: когда показывать, где курсор, откуда события и цвета. */
import { app, BrowserWindow, ipcMain } from "electron";
import { existsSync } from "node:fs";
import path from "node:path";
import type { PanelRect } from "../bridge.js";
import { APP_ID, connectHyprland } from "./hyprland.js";
import { followBackend } from "./link.js";
import { watchTheme, type Palette } from "./theme.js";

const WIDTH = 620;
const HEIGHT = 200;
const CURSOR_MS = 100;

const root = path.join(import.meta.dirname, "..", "..");
const socketPath =
  process.env.KEEPSILENCE_UI_SOCKET ?? path.join(process.env.XDG_RUNTIME_DIR ?? "/tmp", "keepsilence-ui.sock");

app.setName(APP_ID);
app.setDesktopName(`${APP_ID}.desktop`);

const hypr = connectHyprland(WIDTH, HEIGHT);
// Без правил Hyprland окно забрало бы фокус, и текст напечатался бы не туда.
// Показывать окно без них можно только по явной просьбе: так запускаются тесты.
const unmanaged = process.env.KEEPSILENCE_UNMANAGED === "1";

function createWindow(): BrowserWindow {
  return new BrowserWindow({
    width: WIDTH,
    height: HEIGHT,
    title: "KeepSilence",
    show: false,
    frame: false,
    transparent: true,
    backgroundColor: "#00000000",
    hasShadow: false,
    roundedCorners: false,
    resizable: false,
    maximizable: false,
    fullscreenable: false,
    focusable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    webPreferences: {
      preload: path.join(root, "dist", "preload.cjs"),
      backgroundThrottling: false, // скрытое окно должно вовремя получать события и таймеры
    },
  });
}

async function run() {
  const window = createWindow();
  // На Wayland Electron сам клики не пропускает (проверено), это делает правило no_focus в Hyprland.
  window.setIgnoreMouseEvents(true);
  const page = window.webContents;
  const send = (channel: string, payload?: unknown) => {
    if (!page.isDestroyed()) page.send(channel, payload);
  };

  let wanted = false;
  let panel: PanelRect = { x: 0, y: 0, width: 0, height: 0 };
  let hovered = false;
  let origin: [number, number] | undefined;
  let cursorTimer: NodeJS.Timeout | undefined;
  let polling = 0; // номер действующего цикла опроса

  const setHovered = (value: boolean) => {
    if (value !== hovered) send("hover", (hovered = value));
  };

  // Клики идут насквозь, поэтому движений мыши окно не получает: спрашиваем курсор у Hyprland.
  const pollCursor = async (cycle: number) => {
    try {
      origin ??= (await hypr!.window())?.at;
      if (origin && cycle === polling) {
        const cursor = await hypr!.cursor();
        const x = cursor.x - origin[0] - panel.x;
        const y = cursor.y - origin[1] - panel.y;
        setHovered(x >= 0 && y >= 0 && x < panel.width && y < panel.height);
      }
    } catch (error) {
      console.error(String(error));
    }
    if (cycle === polling) cursorTimer = setTimeout(pollCursor, CURSOR_MS, cycle);
  };
  const stopPolling = () => {
    polling++;
    clearTimeout(cursorTimer);
  };

  let queue = Promise.resolve();

  const unmap = () => {
    // Hyprland сообщает окну, что оно развёрнуто. Chromium это запоминает, при следующем показе
    // просит развернуть снова и не дожидается нужного ответа: окно не появляется.
    if (window.isMaximized()) window.unmaximize();
    window.hide();
  };

  const show = async () => {
    if (hypr) {
      await hypr.applyRules();
      // Окно остаётся на мониторе, где открылось. Новая Диктовка переносит его на активный.
      if (window.isVisible()) {
        const own = await hypr.window();
        if (own && own.monitor !== (await hypr.activeMonitor())) unmap();
      }
    } else if (!unmanaged) {
      throw new Error("Hyprland не найден: Окошко не показывается, чтобы не забрать фокус");
    }
    if (!wanted) return;
    if (!window.isVisible()) window.showInactive();
    send("shown");
    stopPolling();
    origin = undefined;
    if (hypr) void pollCursor(polling);
  };

  const hide = async () => {
    stopPolling();
    setHovered(false);
    unmap();
  };

  ipcMain.on("visible", (_event, visible: boolean) => {
    wanted = visible;
    queue = queue.then(visible ? show : hide).catch((error) => console.error(String(error)));
  });
  ipcMain.on("panel", (_event, rect: PanelRect) => (panel = rect));
  page.on("render-process-gone", () => app.exit(1)); // сервис запустит заново
  // Обработчики выше должны стоять до загрузки: страница сразу сообщает, где её видимая часть.
  await window.loadFile(path.join(root, "static", "index.html"));

  const stopTheme = watchTheme((colors: Palette) => send("theme", colors));
  const stopReload = hypr?.watchReload(() => void hypr.applyRules().catch((error) => console.error(String(error))));
  const stopBackend = followBackend(
    socketPath,
    (event) => send("event", event),
    () => send("lost"),
  );
  app.on("will-quit", () => {
    stopTheme();
    stopReload?.();
    stopBackend();
  });

  // Правила ставятся заранее, чтобы первое появление не ждало и ошибка была видна в журнале сразу.
  await hypr?.applyRules();
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("window-all-closed", () => app.quit());
  app
    .whenReady()
    .then(run)
    .catch((error) => {
      console.error(error);
      if (!existsSync(path.join(root, "dist", "preload.cjs"))) console.error("Сначала соберите: npm run build");
      app.exit(1);
    });
}
