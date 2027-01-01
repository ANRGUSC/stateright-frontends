"""Local read-only server for the backend-neutral run journal."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HTML = Path(__file__).with_name("index.html")
MAX_BATCH = 1024 * 1024
MAX_LINE = 16 * 1024 * 1024


def read_events(path, offset):
    if offset < 0:
        raise ValueError("Offset must be nonnegative")
    if not path.exists():
        return {"events": [], "offset": 0, "reset": bool(offset), "more": False}
    events = []
    with path.open("rb") as f:
        size = path.stat().st_size
        reset = offset > size
        if reset:
            offset = 0
        f.seek(offset)
        start = offset
        while f.tell() - start < MAX_BATCH:
            before = f.tell()
            line = f.readline(MAX_LINE + 1)
            if len(line) > MAX_LINE:
                raise ValueError("Journal event exceeds 16 MiB")
            if not line or not line.endswith(b"\n"):
                f.seek(before)
                break
            try:
                event = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError(f"Malformed journal event at byte {before}") from exc
            events.append(event)
        return {"events": events, "offset": f.tell(), "reset": reset, "more": f.tell() < size and bool(events)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("log", type=Path)
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlsplit(self.path)
            if u.path == "/":
                self.reply(HTML.read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/events":
                try:
                    offset = int(parse_qs(u.query).get("offset", ["0"])[0])
                    data = read_events(args.log, offset)
                except (ValueError, OSError) as exc:
                    data = {"error": str(exc)}
                self.reply(json.dumps(data).encode(), "application/json")
            else:
                self.send_error(404)

        def reply(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    # Never expose private run data on a network interface by default.
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Run inspector: http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
