import argparse
import heapq
import json
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


class SingleTonRquest(type):
    _instances = {}  # noqa

    def __call__(cls, path: Path, *args, **kwds) -> None:
        if path not in cls._instances:
            cls._instances[path] = super().__call__(path, *args, **kwds)
        return cls._instances[path]


class Request(metaclass=SingleTonRquest):
    def __init__(self, path) -> None:
        with path.open(encoding="utf-8") as source:
            self.records = [json.loads(line) for line in source]


type JSON = list[JSON] | dict[str, JSON] | str


@lru_cache(maxsize=128, typed=True)
def search(path, query) -> JSON:
    # old
    # with path.open(encoding="utf-8") as source:
    #     records = [json.loads(line) for line in source]
    # matches = []
    # for record in records:
    #     if query.lower() in record["title"].lower():
    #         matches.append(record)
    # matches.sort(key=lambda record: (-record["score"], record["id"]))
    # return {"total": len(matches), "items": matches[:10]}
    records = Request(path)
    heap = []
    query = query.lower()
    total = 0

    for record in records.records:
        if query in record["title"].lower():
            total += 1

            key = (record["score"], -record["id"])

            if len(heap) < 10:
                heapq.heappush(heap, (key, record))
            elif key > heap[0][0]:
                heapq.heapreplace(heap, (key, record))

    items = [record for key, record in sorted(heap, key=lambda x: x[0], reverse=True)]

    return {"total": total, "items": items}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    timeout = 5

    def reply(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/search":
            self.reply(404, {"error": "not found"})
            return
        params = parse_qs(url.query, keep_blank_values=True)
        queries = params.get("q", [])
        if set(params) != {"q"} or len(queries) != 1 or not 1 <= len(queries[0]) <= 64:
            self.reply(400, {"error": "expected one q, 1..64 characters"})
            return
        try:
            result = search(self.server.data_path, queries[0])
        except (OSError, ValueError, KeyError, TypeError):
            self.reply(500, {"error": "cannot read catalog"})
            return
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description="Single-threaded catalog search")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--data", type=Path, default=Path("data/catalog.jsonl"))
    args = parser.parse_args()
    if not args.data.is_file():
        parser.error(f"catalog does not exist: {args.data}")
    with HTTPServer((args.host, args.port), Handler) as server:
        server.data_path = args.data
        print(f"listening on http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
