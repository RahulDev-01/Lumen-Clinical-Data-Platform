"""Loopback-only demo. No user-supplied SQL or record retrieval."""

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
import re
import sqlite3
from urllib.parse import parse_qsl, urlsplit
from build import HERE, Path, RESEARCH, UNITS


def count(db, params):
    keys = set(params)
    args = ()
    extra = {}
    if params == {"study": "metformin"}:
        sql = RESEARCH
    elif keys == {"diagnosis"} and re.fullmatch("[0-9]{1,18}", params["diagnosis"]):
        sql = "SELECT count(DISTINCT pid) FROM conditions WHERE code=?"
        args = (params["diagnosis"],)
    elif keys == {"drug"} and re.fullmatch("[a-zA-Z0-9 -]{1,64}", params["drug"]):
        sql = """SELECT count(DISTINCT pid) FROM medications
                 WHERE instr(' + '||drug||' + ', ' + '||?||' + ')>0"""
        args = (params["drug"].lower().strip(),)
    elif keys == {"lab", "op", "value"} and params["lab"] in UNITS:
        op = {"gt": ">", "lt": "<", "ge": ">=", "le": "<=", "eq": "="}[params["op"]]
        value = float(params["value"])
        if not math.isfinite(value):
            raise ValueError
        sql = f"SELECT count(DISTINCT pid) FROM observations WHERE code=? AND value {op} ?"
        args = (params["lab"], value)
        extra = {"unit": UNITS[params["lab"]]}
    else:
        raise ValueError
    n = db.execute(sql, args).fetchone()[0]
    return {"count": n, **extra} if n >= 10 else {"suppressed": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        status = 200
        kind = "application/json"
        try:
            if self.headers.get("Host") not in ("127.0.0.1:8000", "localhost:8000"):
                raise ValueError
            url = urlsplit(self.path)
            if url.path == "/":
                data = (HERE / "index.html").read_bytes()
                kind = "text/html"
            elif url.path == "/api/checks":
                from checks import verify

                data = json.dumps(verify()).encode()
            elif url.path == "/api/count":
                pairs = parse_qsl(
                    url.query,
                    keep_blank_values=True,
                    strict_parsing=True,
                    max_num_fields=3,
                )
                if len(dict(pairs)) != len(pairs):
                    raise ValueError
                with closing(sqlite3.connect(self.server.uri, uri=True)) as db:
                    data = json.dumps(count(db, dict(pairs))).encode()
            else:
                raise ValueError
        except (ValueError, KeyError):
            status, data = 400, b'{"error":"Invalid count request"}'
        except Exception:
            status, data = 500, b'{"error":"Check local build"}'
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--out", type=Path, default=Path(".private"))
    uri = (cli.parse_args().out / "research.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("SELECT shifted FROM metadata").fetchone()
    with HTTPServer(("127.0.0.1", 8000), Handler) as http:
        http.uri = uri
        print("Open http://127.0.0.1:8000", flush=True)
        http.serve_forever()
