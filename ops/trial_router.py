"""موجّه النسخ التجريبية: يوصل رابط كل نسخة (client1.example.com) بمنفذها المحلي.

يعمل بالمكتبة القياسية فقط على 127.0.0.1:8390، ويقرأ trial.json لكل نسخة
فتظهر النسخة الجديدة فوراً دون إعادة تشغيل. نفق Cloudflare يوجّه كل النطاق الفرعي إليه.
"""
import http.client
import json
import os
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.environ.get('TRIALS_ROOT', '/opt/trials/attendance')
PORT = int(os.environ.get('TRIAL_ROUTER_PORT', '8390'))
HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te',
       'trailers', 'transfer-encoding', 'upgrade', 'content-length'}
_cache = {'at': 0.0, 'map': {}}


def routes():
    """اسم النسخة ← منفذها، ويُحدَّث كل ثلاث ثوانٍ."""
    if time.time() - _cache['at'] < 3:
        return _cache['map']
    found = {}
    try:
        for name in os.listdir(ROOT):
            try:
                with open(os.path.join(ROOT, name, 'trial.json'), encoding='utf-8') as f:
                    meta = json.load(f)
                found[name.lower()] = int(meta['port'])
            except (OSError, ValueError, KeyError):
                continue
    except OSError:
        pass
    _cache.update(at=time.time(), map=found)
    return found


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def _page(self, code, text):
        body = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                '<body style="font-family:sans-serif;text-align:center;padding:12vh 16px">'
                f'<h2>{text}</h2></body>').encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _proxy(self):
        host = (self.headers.get('Host') or '').split(':')[0].lower()
        port = routes().get(host.split('.')[0])
        if not port:
            return self._page(404, 'هذه النسخة التجريبية غير موجودة أو انتهت.')
        length = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        headers['X-Forwarded-Proto'] = 'https'
        headers['X-Forwarded-For'] = self.headers.get('CF-Connecting-IP') or self.client_address[0]
        try:
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=60)
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
        except OSError:
            return self._page(502, 'النسخة التجريبية لا تستجيب الآن، حاول بعد قليل.')
        self.send_response(resp.status)
        for k, v in resp.getheaders():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)
        conn.close()

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _proxy


if __name__ == '__main__':
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
