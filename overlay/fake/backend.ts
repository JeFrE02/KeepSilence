/** Поддельный фоновый процесс: слушает сокет Окошка и шлёт ему события. */
import { chmodSync, rmSync } from "node:fs";
import { createServer, type Server, type Socket } from "node:net";
import path from "node:path";
import type { UiEvent } from "../src/protocol.ts";

export const defaultSocketPath = () =>
  process.env.KEEPSILENCE_UI_SOCKET ?? path.join(process.env.XDG_RUNTIME_DIR ?? "/tmp", "keepsilence-ui.sock");

export class FakeBackend {
  readonly #server: Server;
  readonly #clients = new Set<Socket>();
  #waiting: (() => void)[] = [];
  readonly path: string;

  private constructor(socketPath: string) {
    this.path = socketPath;
    this.#server = createServer((client) => {
      this.#clients.add(client);
      client.on("error", () => {});
      client.on("close", () => this.#clients.delete(client));
      this.#waiting.splice(0).forEach((resolve) => resolve());
    });
  }

  static async listen(socketPath = defaultSocketPath()): Promise<FakeBackend> {
    rmSync(socketPath, { force: true });
    const backend = new FakeBackend(socketPath);
    await new Promise<void>((resolve, reject) => {
      backend.#server.once("error", reject);
      backend.#server.listen(socketPath, resolve);
    });
    chmodSync(socketPath, 0o600);
    return backend;
  }

  /** Ждёт, пока Окошко подключится. */
  client(): Promise<void> {
    if (this.#clients.size) return Promise.resolve();
    return new Promise((resolve) => this.#waiting.push(resolve));
  }

  send(event: UiEvent): void {
    this.raw(JSON.stringify(event) + "\n");
  }

  raw(data: string): void {
    for (const client of this.#clients) client.write(data);
  }

  async close(): Promise<void> {
    for (const client of this.#clients) client.destroy();
    await new Promise((resolve) => this.#server.close(resolve));
    rmSync(this.path, { force: true });
  }
}
