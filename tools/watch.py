#!/usr/bin/env python3
"""No-AI watcher: new Slack, Gmail, Calendar and WhatsApp items since the last run. Plain rules route each one:
pass → event line on stdout (state/events), unsure → state/candidates (the hourly Haiku sweep decides), drop → nothing.
Read-only: GETs, Slack search/history, and only the wa tools list_chats/get_messages."""
import datetime as D, glob, json, os, re, sys, time, urllib.parse as P, urllib.request as R
from zoneinfo import ZoneInfo
E, H = os.environ, os.path.expanduser; TZ = ZoneInfo(E.get('TZ_NAME', 'UTC')); ST = E.get('WATCH_STATE', 'state/watch.json')
cur = json.load(open(ST)) if os.path.exists(ST) else {}; now = time.time(); since = cur.get('t', now - 3600); waseq = cur.get('wa', {})
DONE = E.get('WATCH_DONE', 'state/events.done'); seen = set(open(DONE).read().split('\n')) if os.path.exists(DONE) else set()
tasks = '\n'.join(t for t in map(lambda f: open(f).read(), glob.glob('tasks/*/*/task.md')) if '\nstatus: done' not in t)
known = (set(re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+', tasks.lower())) | set(E.get('MAIL_ALLOW', '').lower().split())) - {E['GMAIL'].lower()}
kw = re.compile(E.get('WATCH_KEYWORDS') or r'(?!)', re.I); cand = open(E.get('WATCH_CANDIDATES', 'state/candidates'), 'a')
env = lambda f: dict(l.strip().split('=', 1) for l in open(H(f)) if '=' in l)
def get(url, hd, data=None):   # waits out a rate limit (429) a few times, then gives up
    for i in range(6):
        try: return json.load(R.urlopen(R.Request(url, data, hd), timeout=30))
        except R.HTTPError as e:
            if e.code != 429 or i == 5: raise
            time.sleep(int(e.headers.get('Retry-After') or 30))
LAG = 0 if 'shadow' in DONE else 3600   # Slack search indexes late: look back, `seen` drops repeats (shadow keeps none)
out = []   # written only after a full pass, so a failed run repeats nothing
def ev(ok, link, ts, where, who, typ, gist):   # ok: True → event, None → candidate, False → drop
    if ok is False or link in seen or float(ts) <= since - (LAG if where.startswith('Slack') else 0): return
    seen.add(link); line = '\t'.join([link, D.datetime.fromtimestamp(float(ts), TZ).strftime('%m-%d %H:%M'), where, who, typ, ' '.join(gist.split())[:300]])
    out.append((ok, line))

# Slack (user token, read scopes; all of this Slack is dev scope): DMs, mentions, own posts, threads with the owner,
# WATCH_CHANNELS read in full, and every thread/channel linked from an open task
tok = {'Authorization': 'Bearer ' + env('~/.config/tachles/slack.env')['SLACK_USER_TOKEN']}
sl = lambda m, **p: get(f'https://slack.com/api/{m}?' + P.urlencode(p), tok)
me, users = sl('auth.test')['user_id'], {}
user = lambda u: users[u] if u in users else users.setdefault(u, sl('users.info', user=u).get('user', {}))
url = lambda ch, ts: f"https://{E['SLACK_WORKSPACE']}.slack.com/archives/{ch}/p{ts.replace('.', '')}"
day = D.date.fromtimestamp(since - 86400)
for q, typ in [('to:me', 'ask'), (f'<@{me}>', 'ask'), ('from:me', 'own-post'), ('is:thread with:me -from:me', 'thread-msg')] + \
              [(f'in:#{c} -from:me', 'thread-msg') for c in E.get('WATCH_CHANNELS', '').split()]:
    for m in sl('search.messages', query=f'{q} after:{day}', sort='timestamp', count=100)['messages']['matches']:
        c = m['channel']; ev(True, url(c['id'], m['ts']), m['ts'], 'Slack DM' if c.get('is_im') or c.get('is_mpim') else f"Slack #{c.get('name')}", m.get('username', ''), typ, m.get('text') or ' '.join(a.get('fallback') or a.get('text', '') for a in m.get('attachments', [])))
linked = {(ch, th or (p and p[:10] + '.' + p[10:])) for ch, p, th in re.findall(r'slack\.com/archives/(\w+)(?:/p(\d{16}))?(?:\?thread_ts=([\d.]+))?', tasks)}
for page in range(1, 101):   # one workspace-wide search, not one replies call per linked thread (hundreds per run → 429)
    r = sl('search.messages', query=f'after:{day}', sort='timestamp', count=100, page=page)['messages']
    for m in r['matches']:
        ch, u = m['channel']['id'], m.get('user'); th = re.search(r'thread_ts=([\d.]+)', m.get('permalink', ''))
        if ((ch, th[1] if th else m['ts']) in linked or (ch, '') in linked) and u and u != me and float(m['ts']) > since - LAG and not user(u).get('is_bot'):   # search has no bot_id
            ev(True, url(ch, m['ts']), m['ts'], 'Slack task thread', user(u).get('real_name', u), 'thread-msg', m.get('text', ''))
    if not r['matches'] or page >= r['paging']['pages'] or float(r['matches'][-1]['ts']) <= since - LAG: break

# Gmail + Calendar (approved Google creds; GETs only). Mail: org address, a known sender (any address in an open task,
# MAIL_ALLOW) or a task's thread → pass; other primary mail → candidate; promotions/social/forums are never fetched
c = json.load(open(H(f"~/.google_workspace_mcp/credentials/{E['GMAIL']}.json")))
g = {'Authorization': 'Bearer ' + get(c['token_uri'], {}, P.urlencode({k: c[k] for k in ('client_id', 'client_secret', 'refresh_token')} | {'grant_type': 'refresh_token'}).encode())['access_token']}
gg = lambda u, **p: get(u + '?' + P.urlencode(p, doseq=True), g); GM = 'https://gmail.googleapis.com/gmail/v1/users/me/messages'
for i in gg(GM, q=f'after:{int(since)} -from:me -from:notifications@github.com -category:promotions -category:social -category:forums', maxResults=100).get('messages', []):
    m = gg(f"{GM}/{i['id']}", format='metadata', metadataHeaders=['From', 'To', 'Cc', 'Subject'])
    h = {x['name']: x['value'] for x in m['payload']['headers']}; a = ' '.join(h.get(k, '') for k in ('From', 'To', 'Cc')).lower()
    ok = any('@' + d in a for d in E['ORG_DOMAINS'].split()) or m['threadId'] in tasks or any(k in a for k in known) or None
    ev(ok, f"https://mail.google.com/mail/u/0/#all/{i['id']}", int(m['internalDate']) / 1000, 'email', h.get('From', ''), 'ask', h.get('Subject', '') + ' — ' + m.get('snippet', ''))
soon = str(D.date.today() + D.timedelta(days=2))
for e in (e for cal in E.get('CALENDARS', 'primary').split() for e in gg(f'https://www.googleapis.com/calendar/v3/calendars/{P.quote(cal)}/events', updatedMin=D.datetime.fromtimestamp(since, D.timezone.utc).isoformat(),
            showDeleted='true', singleEvents='true', maxResults=100).get('items', [])):
    s, st = e.get('summary', ''), (e.get('start', {}).get('dateTime') or e.get('start', {}).get('date') or '9')
    ask = any(x.get('self') and x.get('responseStatus') == 'needsAction' for x in e.get('attendees', []))
    ok = not (s and s in E.get('CAL_SKIP', '')) and (ask or st[:10] <= soon)
    ev(ok, f"{e.get('htmlLink', e['id'])}&u={e['updated']}", D.datetime.fromisoformat(e['updated'].replace('Z', '+00:00')).timestamp(), 'calendar',
       e.get('organizer', {}).get('email', ''), 'meeting', f"{'invite' if ask else e.get('status')}: {s} at {st}")

# WhatsApp (wa MCP over HTTP, its own read-only access in wa.env; skipped until that file exists). Chat routing:
# WA_SKIP → drop; WA_DEV_ALLOW / WA_ACK_GROUPS / linked from an open task (wa:<chat>) / WATCH_KEYWORDS → pass; else → candidate
def whatsapp():
    w = env('~/.config/tachles/wa.env'); wh = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream', 'User-Agent': 'tachles-watch/1',
        'CF-Access-Client-Id': w['WA_CF_ID'], 'CF-Access-Client-Secret': w['WA_CF_SECRET']}; n = iter(range(1, 10**6))
    def rpc(method, params=None):
        r = R.urlopen(R.Request(w['WA_MCP_URL'], json.dumps({'jsonrpc': '2.0', 'id': next(n), 'method': method, 'params': params or {}}).encode(), wh), timeout=30)
        wh.setdefault('Mcp-Session-Id', r.headers.get('Mcp-Session-Id') or ''); b = r.read().decode()
        return json.loads(b if b.lstrip().startswith('{') else [l[5:] for l in b.splitlines() if l.startswith('data:')][-1])
    def wa(tool, **a):   # only these two read tools, never get_new_messages
        assert tool in ('list_chats', 'get_messages'); return json.loads(rpc('tools/call', {'name': tool, 'arguments': a})['result']['content'][0]['text'])
    rpc('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'tachles-watch', 'version': '1'}})
    lst = lambda k: [x.strip() for x in E.get(k, '').split(',') if x.strip()]
    for ch in wa('list_chats', limit=100)['chats']:
        if ch['last_ts'] <= since: break   # most recently active first
        name = ch['name'] or ch['chat_id']; base = False if name in lst('WA_SKIP') else True if name in lst('WA_DEV_ALLOW') + lst('WA_ACK_GROUPS') or f'wa:{name}' in tasks else None
        for m in wa('get_messages', chat_id=ch['chat_id'], limit=50)['messages']:
            if m['seq'] <= waseq.get(ch['chat_id'], 0): continue
            body = m.get('body') or m.get('transcript') or f"({m['type']} {m.get('duration') or ''} {m.get('filename') or ''})"
            ts = D.datetime.fromisoformat(m['time']).replace(tzinfo=TZ).timestamp()
            ev(base if base is not None else (True if kw.search(body) else None), f"wa:{name} {m['time']}", ts, ('WA group ' if ch['chat_id'].endswith('@g.us') else 'WA DM ') + name,
               'me' if m['from_me'] else m.get('sender_name') or '', 'own-post' if m['from_me'] else 'thread-msg' if ch['chat_id'].endswith('@g.us') else 'ask', body)
            waseq[ch['chat_id']] = m['seq']
since = cur.get('wat', since); wat = now   # WA has its own time cursor: an outage there must not stop or skip the rest
if os.path.exists(H('~/.config/tachles/wa.env')):
    try: whatsapp()
    except Exception as e: print(f'watch: WhatsApp skipped: {e}', file=sys.stderr); wat = since
for ok, line in out: print(line) if ok else cand.write(line + '\n')
if ST == 'state/watch.json': json.dump({'t': now, 'wa': waseq, 'wat': wat}, open(ST, 'w'))   # cursors move only after a full, successful pass
