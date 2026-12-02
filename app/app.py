#!/usr/bin/env python3
"""LolzAndCode — минимальный веб-сервис для запуска под systemd.

Только стандартная библиотека. Отдаёт:
  GET /         -> static/index.html
  GET /health   -> 200 "ok" (для проверок и мониторинга)
Всё остальное -> 404.

Настройка через переменные окружения:
  HOST  (по умолчанию 127.0.0.1)
  PORT  (по умолчанию 8080)
"""

import logging
import os
import signal
import sys
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8080"))
INDEX = Path(__file__).resolve().parent / "static" / "index.html"

# Логи в stdout: под systemd их соберёт journald (journalctl -u lolzandcode)
logging.basicConfig(
    stream=sys.stdout,
    level=logging.INFO,
    format="%(levelname)s %(message)s",
)
log = logging.getLogger("lolzandcode")


class Handler(BaseHTTPRequestHandler):
    server_version = "LolzAndCode/1.0"
    sys_version = ""  # не светим версию Python в заголовке Server

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                body = INDEX.read_bytes()
            except OSError:
                log.exception("cannot read %s", INDEX)
                self._send(HTTPStatus.INTERNAL_SERVER_ERROR, b"index.html missing\n",
                           "text/plain; charset=utf-8")
                return
            self._send(HTTPStatus.OK, body, "text/html; charset=utf-8")
        elif path == "/health":
            self._send(HTTPStatus.OK, b"ok\n", "text/plain; charset=utf-8")
        else:
            self._send(HTTPStatus.NOT_FOUND, b"404: signal lost\n",
                       "text/plain; charset=utf-8")

    do_HEAD = do_GET

    def log_message(self, fmt, *args):
        # Стандартный хендлер пишет в stderr со своей датой; journald дату ставит сам
        log.info("%s %s", self.address_string(), fmt % args)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True

    def stop(signum, _frame):
        log.info("got %s, shutting down", signal.Signals(signum).name)
        # shutdown() блокируется до выхода из serve_forever(),
        # поэтому вызываем его из отдельного потока, а не из обработчика сигнала
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)  # systemctl stop
    signal.signal(signal.SIGINT, stop)   # Ctrl+C при ручном запуске

    log.info("listening on http://%s:%d", HOST, PORT)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        log.info("stopped")


if __name__ == "__main__":
    main()
