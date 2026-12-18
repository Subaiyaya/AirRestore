"""Hugging Face Docker Space. Intentionally separate from the desktop path API."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import airrestore
from airrestore import pipeline, quick


cfg = pipeline.load_config()
lock = Lock()
model = None


def runner():
    global model
    if model is None:
        model = pipeline.make_runner(cfg)
    return model


class Trial(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/art/"):
            return quick.art(self, self.path)
        if self.path != "/":
            return self.send_error(404)
        html = Path(airrestore.__file__).with_name("web").joinpath("quick.html").read_bytes()
        html = html.replace(b'data-public="0"', b'data-public="1"')
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)

    def do_POST(self):
        if self.path != "/quick" or self.headers.get_content_type() != "application/octet-stream":
            return self.send_error(404)
        quick.handle(self, True, cfg, runner, lock)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 7860), Trial).serve_forever()

