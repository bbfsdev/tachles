"""Quick checks without the shortener or containers: python3 catalog/shortlinks/test_shortlinks.py (Python 3.11+ with cryptography).
A fake shortener (as the owner's Worker answers) and a fake keeper on this machine."""
import importlib.util as iu, json, os, sys, tempfile, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.dont_write_bytecode = True
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
bad = []
def ok(n, c, x=''):
    print('ok ' if c else 'BAD', n, '' if c else x)
    if not c: bad.append(n)

Z = {'made': [], 'asks': [], 'answer': 0}
class F(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def j(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == '/key': return self.j(404, {})
        self.j(404, {})
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers['Content-Length'])) or b'{}')
        if self.path == '/ask': Z['asks'].append((b, self.headers.get('X-Call'))); return self.j(200, {'choice': Z['answer']})
        if self.path != '/api/shorten': return self.j(404, {})
        if self.headers.get('Authorization') != 'Bearer K1': return self.j(401, {'error': 'unauthorized'})
        if not b.get('url', '').startswith('http'): return self.j(400, {'error': 'url must start with http:// or https://'})
        if b.get('name') == 'taken': return self.j(409, {'error': 'slug already taken'})
        Z['made'].append(b); s = b.get('name') or 'Ab12Cd'; self.j(200, {'short': f'https://s.example/{s}', 'slug': s, 'url': b['url']})

FS = ThreadingHTTPServer(('127.0.0.1', 0), F); threading.Thread(target=FS.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{FS.server_port}'
tmp = tempfile.mkdtemp()
os.environ.update(KEEPER=base, DATA=tmp, ADMIN_TOKEN='ADM', ASSISTANT='AST', NO_PROXY='*')
for k in ('HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy'): os.environ.pop(k, None)
sp = iu.spec_from_file_location('sl', os.path.join(here, 'shortlinks.py')); g = iu.module_from_spec(sp); sp.loader.exec_module(g)
g.began.at, g.began.call = time.time(), 'call-1'
tool = lambda **a: g.mcp({'method': 'tools/call', 'params': {'name': 'shorten', 'arguments': a}})
text = lambda r: ''.join(c.get('text', '') for c in r['content'])
def refused(f, *a):
    try: f(*a); return ''
    except g.Refused as e: return str(e)

r = tool(url='https://news.example/a'); ok('1 not connected: says how', r.get('isError') and 'Connect' in text(r), r)
ok('1 one tool', [t['name'] for t in g.mcp({'method': 'tools/list'})['tools']] == ['shorten'])
ok('2 connect: an address that isn\'t https is refused', 'address' in refused(g.connect, 'http://s.example', 'K1'))
g.cfg.save(base=base, key='K0')
st, _ = g.call(base, 'K0', {'url': ''}); ok('2 a wrong key: 401 from the shortener', st == 401)
g.cfg.save(base=base, key='K1')
r = tool(url='https://news.example/a'); ok('3 a link, with the key', json.loads(text(r)) == {'short': 'https://s.example/Ab12Cd', 'url': 'https://news.example/a'} and Z['made'][-1] == {'url': 'https://news.example/a'} and not Z['asks'], r)
r = tool(url='https://news.example/b', name='my-notes'); ok('3 a chosen name', json.loads(text(r))['short'].endswith('/my-notes') and Z['made'][-1]['name'] == 'my-notes')
ok('3 a bad name, a taken one, a bad address', 'name:' in text(tool(url='https://a.example', name='x')) and 'taken' in text(tool(url='https://a.example', name='taken')) and 'url:' in text(tool(url='ftp://a.example')))
n = len(Z['made']); Z['answer'] = 1; r = tool(url='https://files.example/x?token=abc')
ok('4 an address that is a key asks first, the address shown whole; No: not made', Z['asks'][-1][0]['text'] == 'https://files.example/x?token=abc' and Z['asks'][-1][0]['options'] == ['Make it', 'No'] and Z['asks'][-1][1] == 'call-1' and 'said no' in text(r) and len(Z['made']) == n, Z['asks'][-1])
Z['answer'] = 0; r = tool(url='https://www.dropbox.com/s/abc'); ok('4 ... Make it: made', 'short' in json.loads(text(r)) and 'dropbox.com share links' in Z['asks'][-1][0]['title'])
ok('4 Google files and plain pages don\'t ask', g.sensitive('https://docs.google.com/document/d/x/edit?resourcekey=1') is None and g.sensitive('https://news.example/a?q=1') is None and g.sensitive('http://10.0.0.1/x'))
ok('5 status: where links are made', 'Links are made on 127.0.0.1' in g.status()['status'])
g.cfg.save(key='K0'); ok('5 status: a key no longer taken leads to Connect', g.status()['next']['action']['name'] == 'connect')
g.disconnect(); ok('6 disconnect: forgotten', not g.cfg.get('key') and 'Connect' in text(tool(url='https://a.example')))

# over HTTP, as the keeper calls it
S = ThreadingHTTPServer(('127.0.0.1', 0), g.H); threading.Thread(target=S.serve_forever, daemon=True).start()
def http(path, key, body=None):
    req = urllib.request.Request(f'http://127.0.0.1:{S.server_port}{path}', None if body is None else json.dumps(body).encode(), {'Authorization': f'Bearer {key}', 'X-Call': 'c9'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, None
ok('7 keys: the assistant only /mcp, the owner only the actions', http('/features', 'AST')[0] == 401 and http('/mcp', 'ADM', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})[0] == 401
   and http('/mcp', 'AST', {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})[1]['result']['tools'][0]['name'] == 'shorten' and [f['name'] for f in http('/features', 'ADM')[1]['features']] == ['status', 'connect', 'disconnect'])
c, r = http('/connect', 'ADM', {'url': 'https://a b', 'key': 'K1'}); ok('7 a refused connect is a 4xx: the keeper doesn\'t open the address', c == 400)
print('\n' + (f'{len(bad)} BAD: {bad}' if bad else 'all ok'))
sys.exit(bool(bad))
