"""Local preview server that behaves like the live site (Vercel cleanUrls).

    python3 preview.py          # then open http://localhost:8000

Serves /brands from brands.html, /es from es/index.html, and so on, so links,
language/region pages and styles work exactly as they do on sportendorse.com.
Opening the .html files directly (double-click / file://) does NOT work,
because the site's links and assets are root-based (/brands, /assets/...).
No installs needed - Python standard library only.
"""
import http.server, os, socketserver, sys, webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000


class CleanUrlHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def _redirect(self, to):
        self.send_response(308)
        self.send_header("Location", to)
        self.end_headers()

    def do_GET(self):
        path, _, query = self.path.partition("?")
        q = ("?" + query) if query else ""
        # mirror vercel.json: no trailing slash, no .html
        if len(path) > 1 and path.endswith("/"):
            return self._redirect(path.rstrip("/") + q)
        if path.endswith(".html"):
            clean = path[:-5]
            clean = "/" if clean == "/index" else clean.removesuffix("/index")
            return self._redirect(clean + q)
        local = os.path.join(ROOT, path.lstrip("/"))
        if not os.path.isfile(local):
            if os.path.isfile(local + ".html"):
                self.path = path + ".html" + q
            elif os.path.isfile(os.path.join(local, "index.html")):
                self.path = path.rstrip("/") + "/index.html" + q
        return super().do_GET()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", PORT), CleanUrlHandler) as httpd:
        url = f"http://localhost:{PORT}"
        print(f"Sport Endorse preview running at {url}  (Ctrl+C to stop)")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        httpd.serve_forever()
