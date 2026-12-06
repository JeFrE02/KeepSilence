/** Всё, что Окошку нужно от Hyprland: правила для окна и положение курсора. */
import { createHash } from "node:crypto";
import { createConnection } from "node:net";
import path from "node:path";

export const APP_ID = "keepsilence-overlay";

type Point = { x: number; y: number };
type Client = { class: string; pid: number; at: [number, number]; size: [number, number]; monitor: number };
type Monitor = { id: number; focused: boolean };

export type Hyprland = ReturnType<typeof connectHyprland>;

function rulesLua(width: number, height: number): string {
  const rule = `{
    match = { class = "^${APP_ID}$" },
    float = true,
    pin = true,
    size = { ${width}, ${height} },
    move = { "((monitor_w-window_w)*0.5)", "(monitor_h-window_h)" },
    no_initial_focus = true,
    no_focus = true,
    no_follow_mouse = true,
    focus_on_activate = false,
    suppress_event = "activate activatefocus fullscreen maximize",
    border_size = 0,
    rounding = 0,
    decorate = false,
    no_shadow = true,
    no_blur = true,
    no_dim = true,
    no_anim = true,
    opacity = "1.0 override 1.0 override 1.0 override",
  }`;
  // Перезагрузка конфига Hyprland создаёт новое состояние Lua, и ключ пропадает вместе с правилом.
  // Хеш в ключе: новая версия правил добавляется поверх старой и побеждает.
  const key = `keepsilence_${createHash("sha1").update(rule).digest("hex").slice(0, 12)}`;
  return `if not _G.${key} then _G.${key} = hl.window_rule(${rule.replace(/\s+/g, " ")}) end`;
}

export function connectHyprland(width: number, height: number) {
  const { XDG_RUNTIME_DIR, HYPRLAND_INSTANCE_SIGNATURE } = process.env;
  if (!XDG_RUNTIME_DIR || !HYPRLAND_INSTANCE_SIGNATURE) return null;
  const dir = path.join(XDG_RUNTIME_DIR, "hypr", HYPRLAND_INSTANCE_SIGNATURE);
  const lua = rulesLua(width, height);

  const request = (command: string): Promise<string> =>
    new Promise((resolve, reject) => {
      let reply = "";
      const socket = createConnection(path.join(dir, ".socket.sock"), () => socket.write(command));
      socket.setEncoding("utf8");
      socket.setTimeout(500, () => socket.destroy(new Error(`Hyprland не ответил на ${command.split(" ")[0]}`)));
      socket.on("data", (chunk) => (reply += chunk));
      socket.on("end", () => resolve(reply));
      socket.on("error", reject);
    });

  const json = async <T>(command: string): Promise<T> => JSON.parse(await request(`j/${command}`)) as T;

  const applyRules = async () => {
    const reply = await request(`/eval ${lua}`);
    if (reply.trim() !== "ok") throw new Error(`Hyprland не принял правила окна: ${reply.trim()}`);
  };

  return {
    applyRules,
    cursor: () => json<Point>("cursorpos"),
    /** Наше окно на экране или undefined, пока его нет. */
    async window(): Promise<Client | undefined> {
      const clients = await json<Client[]>("clients");
      return clients.find((c) => c.class === APP_ID && c.pid === process.pid);
    },
    async activeMonitor(): Promise<number | undefined> {
      return (await json<Monitor[]>("monitors")).find((m) => m.focused)?.id;
    },
    /** Смена темы перезагружает конфиг Hyprland, а с ним пропадают наши правила. */
    watchReload(onReload: () => void): () => void {
      let stopped = false;
      let buffer = "";
      let socket = createConnection(path.join(dir, ".socket2.sock"));
      const listen = () => {
        socket.setEncoding("utf8");
        socket.on("data", (chunk: string) => {
          const lines = (buffer + chunk).split("\n");
          buffer = lines.pop()!;
          if (lines.some((line) => line.startsWith("configreloaded>>"))) onReload();
        });
        socket.on("error", () => {});
        socket.on("close", () => {
          if (stopped) return;
          setTimeout(() => {
            socket = createConnection(path.join(dir, ".socket2.sock"));
            listen();
          }, 1000);
        });
      };
      listen();
      return () => {
        stopped = true;
        socket.destroy();
      };
    },
  };
}
