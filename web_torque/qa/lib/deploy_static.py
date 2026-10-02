#!/usr/bin/env python3
"""Local stand-in for nginx, used ONLY by the `local` deploy target (standard library, no dependencies).

Does the two jobs the web server does in production:
  1. serves the built frontend (frontend/dist); unknown paths get index.html so React Router can handle them
  2. forwards /api/* to the API process, so the browser talks to ONE origin (no CORS involved)
Usage: deploy_static.py --dir <dist> --port 5183 --api http://127.0.0.1:8013
"""
import argparse, http.server, os, socketserver, sys, urllib.error, urllib.request

HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-authorization", "proxy-authenticate", "host", "content-length"}


def make_handler(root, api):
    class H(http.server.SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.0"                    # one request per connection: simple and enough for a smoke target

        def __init__(self, *a, **kw):
            super().__init__(*a, directory=root, **kw)

        def _proxy(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
            req = urllib.request.Request(api + self.path, data=body, method=self.command,
                                         headers={k: v for k, v in self.headers.items() if k.lower() not in HOP})
            try:
                resp = urllib.request.urlopen(req, timeout=30)
            except urllib.error.HTTPError as e:
                resp = e                                 # 4xx/5xx from the API are answers, pass them through
            except Exception as e:
                self.send_error(502, f"API unreachable: {type(e).__name__}"); return
            data = resp.read()
            self.send_response(resp.status if hasattr(resp, "status") else resp.code)
            for k, v in resp.headers.items():
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith("/api/"):
                return self._proxy()
            path = self.translate_path(self.path)
            if not os.path.isfile(path) and not os.path.splitext(self.path.split("?")[0])[1]:
                self.path = "/index.html"                # SPA fallback (nginx: try_files $uri /index.html)
            return super().do_GET()

        do_POST = do_PUT = do_PATCH = do_DELETE = lambda self: self._proxy() if self.path.startswith("/api/") else self.send_error(405)

        def log_message(self, fmt, *args):
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))
    return H


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True); ap.add_argument("--port", type=int, required=True); ap.add_argument("--api", required=True)
    a = ap.parse_args()
    print(f"serving {a.dir} on 127.0.0.1:{a.port}, /api → {a.api}", file=sys.stderr, flush=True)
    class Server(http.server.ThreadingHTTPServer):
        def server_bind(self):                           # skip HTTPServer's getfqdn() lookup: it can stall for 30s on macOS
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = self.server_address[:2]
    Server(("127.0.0.1", a.port), make_handler(a.dir, a.api.rstrip("/"))).serve_forever()
