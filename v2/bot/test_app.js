// Offline test of app.js: a keeper and an AI's program that are only stand-ins. Run: node bot/test_app.js
const fs = require('fs'), os = require('os'), http = require('http'), { spawn } = require('child_process');
if (process.argv[2] === 'ai') {  // the program: what is typed is a line in its transcript; then what the test says
  const file = process.argv[3], put = o => fs.appendFileSync(file, JSON.stringify(o) + '\n');
  process.stdin.setRawMode?.(true);
  put({ link: 'https://claude.ai/code/session_1' });
  let got = '';
  process.stdin.on('data', d => {
    got += d;
    const m = got.match(/\x1b\[200~([^]*?)\x1b\[201~\r/);
    if (got.endsWith('\x1b')) { got = ''; return put({ output: 'closed' }); }
    if (!m) return;
    got = '';
    if (m[1] === '/list') return;  // waits on its screen
    if (m[1] === '/fast') return put({ output: 'fast now' });
    if (m[1].endsWith('crash')) process.exit(3);
    put({ said: m[1] });
    setTimeout(() => { put({ end: true }); put({ text: `answer to ${m[1]}`, end: true }); }, 300);  // the end is said before the last words
  });
  fs.watchFile(`${file}.there`, { interval: 50 }, () => { for (const l of fs.readFileSync(`${file}.there`, 'utf8').split('\n').filter(Boolean)) put(JSON.parse(l)); });
  return;
}
const dir = fs.mkdtempSync(`${os.tmpdir()}/app-`), file = `${dir}/t.jsonl`;
for (const f of ['app.js', 'session.js']) fs.copyFileSync(`${__dirname}/${f}`, `${dir}/${f}`);
fs.writeFileSync(`${dir}/fake.js`, `const c = require('${__dirname}/claude.js').app;
module.exports = { recipes: '/none', app: { ...c, command: process.execPath, prepare() {}, env: e => e, file: () => '${file}', args: () => ['${__filename}', 'ai', '${file}'], line: m => m } };`);
fs.writeFileSync(`${dir}/session.js`, fs.readFileSync(`${dir}/session.js`, 'utf8').replaceAll('/home/bot', dir));
const pause = ms => new Promise(ok => setTimeout(ok, ms));
let words = [], log = [], polls = [], open = true, down = false, bad = 0;
const server = http.createServer((q, r) => {
  let body = '';
  q.on('data', d => body += d).on('end', () => {
    if (down) return q.socket.destroy();
    if (q.url === '/catalog') return r.end('{}');
    if (q.url.startsWith('/next')) return open ? polls.push(r) : r.writeHead(401).end();
    if (q.url === '/reply') log.push(`reply ${body}`);
    if (q.url === '/app' && JSON.parse(body).spoke) log.push(`spoke ${JSON.parse(body).spoke}`);
    if (q.url === '/app' && JSON.parse(body).began) log.push('began');
    r.writeHead(q.url === '/app' && !open ? 401 : 200).end();
  });
});
const there = (...ms) => fs.writeFileSync(`${file}.there`, ms.map(m => JSON.stringify(m)).join('\n'));  // written in claude.ai
const until = async (f, s = 12) => { for (let i = 0; i < s * 20; i++) { if (f()) return true; await pause(50); } return false; };
const say = async t => { await until(() => polls.length); polls.pop().end(t); };
const check = (name, ok) => { bad += !ok; console.log(ok ? 'PASS' : 'FAIL', name, ok ? '' : JSON.stringify(log)); log = []; };
const logged = (...want) => until(() => log.length >= want.length).then(() => pause(700)).then(() => JSON.stringify(log) === JSON.stringify(want));
(async () => {
  await new Promise(ok => server.listen(0, '127.0.0.1', ok));
  const run = () => spawn(process.execPath, [`${dir}/app.js`], { stdio: 'ignore', env: { ...process.env, NO_PROXY: '127.0.0.1', KEEPER_URL: `http://127.0.0.1:${server.address().port}`, SESSION: JSON.stringify({ address: 'main', type: 'main', ai: 'fake', key: 'k', name: 'main' }) } });
  fs.writeFileSync(`${file}.there`, '');
  let app = run(), code = null;
  app.on('exit', c => { code = c; });
  await say('one');
  check('from Telegram: its answer goes there, whole, once, no echo', await logged('reply answer to [telegram] one'));
  await until(() => polls.length);
  there({ said: 'mine', owner: true }, { more: 'and this' });
  await pause(900);
  polls.pop().end('two');  // it came while that turn runs
  await pause(900);
  const early = fs.readFileSync(file, 'utf8').includes('"two"');
  there({ text: 'yours', end: true });
  check('from claude.ai: shown before its answer; what comes meanwhile is typed only after it', await logged('spoke mine', 'spoke and this', 'reply yours', 'reply answer to [telegram] two') && !early);
  await until(() => polls.length);
  there({ said: 'two', owner: true }, { text: 'again', end: true });
  check('the same words as the last from Telegram: still shown', await logged('spoke two', 'reply again'));
  await until(() => polls.length);
  there({ works: true });
  await pause(900);
  polls.pop().end('three');
  await pause(900);
  const mixed = fs.readFileSync(file, 'utf8').includes('"three"');
  there({ more: 'three' }, { text: 'done there', end: true });
  check('a turn that began in another way: nothing is typed into it', await logged('began', 'spoke three', 'reply done there', 'reply answer to [telegram] three') && !mixed);
  await say('/fast');
  check("a /command's answer", await logged('reply fast now'));
  await say('/clear');
  check('/clear is refused', await logged("reply /clear doesn't work while this is open in claude.ai."));
  await until(() => polls.length);
  there({ said: 'late', owner: true });
  await pause(900);
  down = true;
  there({ text: 'kept', end: true });
  await pause(1500);
  down = false;
  check('the keeper was away: the answer comes after all', await until(() => log.includes('reply kept'), 8) && log.length === 2);
  await say('/list');
  const listed = await until(() => log.length, 25);
  check('a /command that waits on its screen: closed, said once', listed && await logged('reply /list needs its screen: write it in claude.ai, or with what to choose.\n\nclosed'));
  await until(() => polls.length);
  there({ said: 'last', owner: true });
  await pause(900);
  open = false;
  polls.splice(0).forEach(r => r.writeHead(401).end());
  await pause(600);
  there({ text: 'goodbye', end: true });
  check('no longer open there: its last words first, then it ends well', await until(() => code !== null, 20) && code === 0 && log.join() === 'spoke last,reply goodbye');
  open = true; code = null; app = run();
  app.on('exit', c => { code = c; });
  await say('crash');
  check('its program crashed: that is a failure', await until(() => code !== null, 5) && code === 1);
  fs.rmSync(dir, { recursive: true });
  console.log(bad ? 'FAILED' : 'all passed');
  process.exit(bad ? 1 : 0);
})();
