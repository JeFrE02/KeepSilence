/** Соединение с фоновым процессом: подключается, когда может, и переподключается после обрыва. */
import { createConnection, type Socket } from "node:net";
import { parseEvent, type UiEvent } from "../protocol.js";

const RETRY_MS = 500;
const MAX_LINE = 4 * 1024 * 1024;

export function followBackend(
  socketPath: string,
  onEvent: (event: UiEvent) => void,
  onLost: () => void,
): () => void {
  let socket: Socket;
  let timer: NodeJS.Timeout | undefined;
  let stopped = false;

  const open = () => {
    let buffer = "";
    let connected = false;
    socket = createConnection(socketPath);
    socket.setEncoding("utf8");
    socket.on("connect", () => {
      connected = true;
      console.error(`Подключено к фоновому процессу: ${socketPath}`);
    });
    socket.on("data", (chunk: string) => {
      buffer += chunk;
      const lines = buffer.split("\n");
      buffer = lines.pop()!;
      for (const line of lines) {
        const event = parseEvent(line);
        if (event) onEvent(event);
      }
      if (buffer.length > MAX_LINE) socket.destroy();
    });
    socket.on("error", () => {}); // за ошибкой всегда следует close
    socket.on("close", () => {
      if (stopped) return;
      if (connected) {
        console.error("Соединение с фоновым процессом оборвалось, переподключаюсь");
        onLost();
      }
      timer = setTimeout(open, RETRY_MS);
    });
  };

  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    socket.destroy();
  };
}
