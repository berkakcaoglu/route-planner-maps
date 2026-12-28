"""Geliştirmede haritaları bu bilgisayardan sunar. GitHub sürüm dosyaları gibi davranır: önce yönlendirir, sonra istenen aralığı verir.

    python3 -I serve.py <site klasörü> [kapı=8099] [saniyede bayt] [yüzde kaç istek düşsün]
"""
import os, random, re, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.abspath(sys.argv[1]); PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8099; SPEED = float(sys.argv[3]) if len(sys.argv) > 3 else 0; FAIL = float(sys.argv[4]) if len(sys.argv) > 4 else 0


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        path, _, signed = self.path.partition('?'); file = os.path.join(ROOT, os.path.basename(path))
        if not os.path.isfile(file): return self.plain(404)
        if not signed: self.send_response(302); self.send_header('Location', f'{path}?signed'); self.send_header('Content-Length', '0'); return self.end_headers()
        if random.random() * 100 < FAIL: return self.plain(503)
        size = os.path.getsize(file); a, b = 0, size - 1; m = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range') or '')
        if m: a, b = int(m[1]), min(b, int(m[2] or b))
        if a > b: return self.plain(416)
        self.send_response(206 if m else 200); self.send_header('Accept-Ranges', 'bytes'); self.send_header('Content-Length', str(b - a + 1)); self.send_header('ETag', f'"{int(os.path.getmtime(file))}"')
        if m: self.send_header('Content-Range', f'bytes {a}-{b}/{size}')
        self.end_headers()
        if self.command == 'HEAD': return
        with open(file, 'rb') as f:
            f.seek(a); left = b - a + 1
            while left > 0:
                data = f.read(min(left, 1 << 16)); left -= len(data)
                try: self.wfile.write(data)
                except OSError: return
                if SPEED: time.sleep(len(data) / SPEED)
    def plain(self, code): self.send_response(code); self.send_header('Content-Length', '0'); self.end_headers()
    def log_message(self, form, *args): print(self.headers.get('Range') or '', form % args, flush=True)


ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
