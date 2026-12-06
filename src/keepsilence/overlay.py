"""Сокет для Окошка: шлёт события Диктовки строками JSON всем подключённым."""

import json
import os
import queue
import socket
import threading
from pathlib import Path

BACKLOG = 256  # событий на одно Окошко; кто не успевает читать, теряет их


class OverlaySocket:
    """Окошко подключается в любой момент. Медленное или зависшее Окошко никого не задерживает."""

    def __init__(self, path: Path):
        self._path = path
        self._clients: list[queue.Queue[bytes]] = []
        self._lock = threading.Lock()
        path.unlink(missing_ok=True)
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(path))
        os.chmod(path, 0o600)
        self._server.listen()
        threading.Thread(target=self._accept, daemon=True).start()

    def send(self, event: dict) -> None:
        line = (json.dumps(event, ensure_ascii=False) + "\n").encode()
        with self._lock:
            for client in self._clients:
                try:
                    client.put_nowait(line)
                except queue.Full:
                    pass

    def close(self) -> None:
        self._server.close()
        self._path.unlink(missing_ok=True)

    def _accept(self) -> None:
        while True:
            try:
                connection, _ = self._server.accept()
            except OSError:
                return
            outbox: queue.Queue[bytes] = queue.Queue(BACKLOG)
            with self._lock:
                self._clients.append(outbox)
            threading.Thread(target=self._write, args=(connection, outbox), daemon=True).start()

    def _write(self, connection: socket.socket, outbox: queue.Queue) -> None:
        with connection:
            try:
                while True:
                    connection.sendall(outbox.get())
            except OSError:
                pass
            finally:
                with self._lock:
                    self._clients.remove(outbox)
