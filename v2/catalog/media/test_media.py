"""Quick checks without the keeper: in its image, which has ffmpeg (catalog/media/test_media.py):
docker build -t media-test catalog/media && docker run --rm -v "$PWD/catalog/media:/t:ro" -w /t --entrypoint python media-test -I test_media.py"""
import importlib.util as iu, json, os, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.abspath(__file__))
bad = []
def ok(n, c, x=''):
    print('ok ' if c else 'BAD', n, '' if c else x)
    if not c: bad.append(n)

tmp = tempfile.mkdtemp(); src = f'{tmp}/talk.m4a'
subprocess.run(['ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=75', '-c:a', 'aac', src], check=True)
K = {'kept': [], 'calls': []}
class F(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body=b'', kind='text/plain'):
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        K['calls'].append((self.path, self.headers.get('X-Call'), self.headers.get('Authorization')))
        if self.path == '/file/12': return self.send(200, open(src, 'rb').read(), 'application/octet-stream; name=Weekly%20talk.m4a')
        if self.path == '/file/13': return self.send(200, b'not audio at all', 'application/octet-stream; name=x.txt')
        self.send(404)
    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length'])); K['kept'].append((self.path, len(body), body[:12])); self.send(200, str(40 + len(K['kept'])).encode())
S = ThreadingHTTPServer(('127.0.0.1', 0), F); threading.Thread(target=S.serve_forever, daemon=True).start()
os.environ.update(KEEPER=f'http://127.0.0.1:{S.server_port}', DATA=tmp, ADMIN_TOKEN='ADM', ASSISTANT='AST')
sp = iu.spec_from_file_location('m', os.path.join(here, 'media.py')); g = iu.module_from_spec(sp); sp.loader.exec_module(g); g.sweep()
g.began.call = 'c1'
tool = lambda **a: g.mcp({'method': 'tools/call', 'params': {'name': 'cut', 'arguments': a}})
text = lambda r: ''.join(c.get('text', '') for c in r['content'])

ok('1 one tool', [t['name'] for t in g.mcp({'method': 'tools/list'})['tools']] == ['cut'])
r = tool(file=12); ok('2 no pieces: its length', text(r) == 'Weekly talk.m4a: 1:15 long.' and K['calls'][-1][1:] == ('c1', 'Bearer ADM'), r)
r = tool(file=12, pieces=[{'start': '0:05', 'end': '0:20', 'name': 'intro part'}, {'start': '1:00', 'end': '9:00'}])
t = text(r)
ok('3 two pieces as file numbers, the last one up to the end', '1. 0:05–0:20: file 41' in t and '2. 1:00–1:15: file 42' in t and not r.get('isError'), t)
ok('3 named, kept for the call, mp3', K['kept'][0][0].endswith('name=Weekly_talk-01-intro_part.mp3') and K['kept'][1][0].endswith('Weekly_talk-02.mp3') and K['kept'][0][2][:3] in (b'ID3', b'\xff\xfb\x90') , K['kept'])
ok('3 nothing left on the disk', os.listdir(g.TMP) == [])
r = tool(file=12, pieces=[{'start': '0:10', 'end': '0:12'}], format='wav'); ok('4 wav', 'file 43' in text(r) and K['kept'][-1][2][:4] == b'RIFF', r)
for n, a, want in (('5 end before start', dict(file=12, pieces=[{'start': '0:20', 'end': '0:10'}]), 'before its end'),
                   ('5 after the end', dict(file=12, pieces=[{'start': '2:00', 'end': '3:00'}]), 'after the end'),
                   ('5 not a timecode', dict(file=12, pieces=[{'start': '1m', 'end': '2m'}]), 'Not a timecode'),
                   ('5 a bad format', dict(file=12, format='exe'), 'format:'),
                   ('5 not audio', dict(file=13), "can't read"),
                   ('5 a file the call doesn\'t name', dict(file=99), 'No such file')):
    r = tool(**a); ok(n, r.get('isError') and want in text(r), r)
g.began.call = None; r = tool(file=12); ok('6 only with a call', 'only with a call' in text(r), r)
ok('6 nothing left after errors', os.listdir(g.TMP) == [])
print('\n' + (f'{len(bad)} BAD: {bad}' if bad else 'all ok'))
sys.exit(bool(bad))
