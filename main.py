"""CLI entrypoint launching the threaded WSGI web server for the Timetable Scheduler."""

from __future__ import annotations

import argparse
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

from api import create_wsgi_app
from scripts.seed import seed_database
from services import AppContainer


class ThreadingWSGIServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietRequestHandler(WSGIRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[http] {self.address_string()} - {format % args}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Modular Timetable Scheduling Web App.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--seed", action="store_true", help="Seed sample data if database is empty")
    parser.add_argument("--db-url", default=None, help="Override database URL (e.g. sqlite:///data/dev.db)")
    args = parser.parse_args()

    container = AppContainer(database_url=args.db_url)
    if args.seed:
        info = seed_database(container)
        print(f"[seed] {info}")

    app = create_wsgi_app(container)
    server = make_server(
        args.host,
        args.port,
        app,
        server_class=ThreadingWSGIServer,
        handler_class=QuietRequestHandler,
    )
    print(f"[server] Listening on http://{args.host}:{args.port} (config v{container.config.config_version})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] Shutting down...")
    finally:
        server.server_close()
        container.close()


if __name__ == "__main__":
    main()
