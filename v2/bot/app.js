// The other way to run a session, while the owner has it open in the AI's own app (for Claude: claude.ai): a regular session
// in a terminal nobody sees. What is new is typed into it, also what they write in Telegram; what they write in the app, and
// every answer, goes to Telegram too.
const fs = require('fs');
const { randomUUID } = require('crypto');
const { env, address, name, ai, keeper, auth, key, cwd, sessionFile, mailbox, about, services, recipes, terminal } = require('./session.js');

const pause = ms => new Promise(ok => setTimeout(ok, ms));
const headers = { ...auth, 'X-App': '1' };
let busy = false, link = '', typed = '', turn = 0, answer = [], ended = false;
let sending = Promise.resolve();  // to Telegram, in order

async function tell(what) {  // -> is it still to be open here?
  const r = await fetch(`${keeper}/app`, { method: 'POST', headers, body: JSON.stringify(what) }).catch(e => console.log(`keeper: ${e.message}`));
  if (r?.status === 401) leave();
}

async function leave() {
  for (let i = 0; busy && i < 60; i++) await pause(1000);  // hidden, closed or back in Telegram: it may say its last words
  process.exit(0);
}

const start = () => { busy = true; ended = false; turn++; };
function end() {  // its answer; only then the next words
  const body = answer.join('\n\n').trim(), its = turn;
  [answer, ended] = [[], false];
  sending = sending.then(() => fetch(`${keeper}/reply`, { method: 'POST', headers, body })).then(r => r.ok || console.log(`keeper: reply HTTP ${r.status}`), e => console.log(`keeper: ${e.message}`))
    .then(() => { if (turn === its) busy = false; });
}

(async () => {
  const id = fs.existsSync(sessionFile) ? fs.readFileSync(sessionFile, 'utf8').trim() : randomUUID(), file = ai.app.file(id, cwd);
  const old = fs.existsSync(file), known = [await services() || [], recipes()];
  let read = old ? fs.statSync(file).size : 0;
  ai.app.prepare();
  const args = ai.app.args({ id, old, name, servers: [mailbox, ...known[0]], about: about('The owner has you open in the app too: they read all you write here, and your answers also go to your chat in Telegram, if there is one; what they write there comes here as their words. A tool that needs their OK asks in Telegram: before you call one, write a line that it waits for their tap there.') });
  const program = terminal(args);
  program.on('exit', code => { console.log(`app session ended: ${code}`); process.exit(link ? 0 : 1); });
  fs.writeFileSync(sessionFile, id);

  setInterval(() => {  // what it writes down: the owner's words, the end of a turn, its link
    if (!fs.existsSync(file)) return;
    const fd = fs.openSync(file), more = Buffer.alloc(fs.fstatSync(fd).size - read);
    fs.readSync(fd, more, 0, more.length, read);
    fs.closeSync(fd);
    const whole = more.lastIndexOf(10) + 1;  // lines
    read += whole;
    if (ended && !whole) end();  // nothing came after it
    for (const l of more.subarray(0, whole).toString().split('\n').filter(Boolean)) {
      const m = ai.app.line(JSON.parse(l));
      if (m.link && m.link !== link) tell({ link: link = m.link });
      if (m.said) {
        if (ended) end();
        start();
        if (m.owner && m.said.trim() !== typed.trim()) sending = sending.then(() => tell({ spoke: m.said.slice(0, 20000) }));
      }
      if (m.text) answer.push(m.text);
      if (m.asks) sending = sending.then(() => tell({ asks: true }));
      if (m.end) ended = true;
      if (typeof m.output === 'string' && typed.startsWith('/')) {
        answer.push(m.output);
        ended = true;
      }
    }
  }, 500);

  for (let i = 0; !link; i++) {
    if (i > 90) { console.log('no link in 90 seconds'); process.exit(1); }
    await pause(1000);
  }
  console.log(`app ${address} ${link}`);
  for (let first = '?fresh', n = 1; ; n++) {
    if (busy) {  // a question may wait there for the owner for hours: that isn't being stuck
      await pause(1000);
      if (n % 10 === 0) await tell({ link });
      continue;
    }
    try {
      const r = await fetch(`${keeper}/next${first}`, { headers });
      if (r.status === 401) process.exit(0);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      first = '';
      if (r.status === 204) {
        await tell({ link });  // again: it may have been closed and opened in between
        const now = n % 6 === 0 && await services();  // a service turned on or off, a recipe changed: the same conversation again, with them
        if (now && JSON.stringify([now, recipes()]) !== JSON.stringify(known)) process.exit(0);
        continue;
      }
      typed = (await r.text()).replace(/[\x00-\x09\x0b-\x1f\x7f]/g, ' ');  // no keys, only text
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      first = '?fresh';
      await pause(5000);
      continue;
    }
    start();
    const before = read;
    program.stdin.write(`\x1b[200~${typed}\x1b[201~`);  // as one paste
    await pause(500);
    program.stdin.write('\r');
    for (let i = 0; read === before; i++) {  // it didn't arrive, e.g. a question on the screen took it
      if (i > 60) process.exit(1);
      if (i === 15 && typed.startsWith('/')) {  // a /command that shows a list to choose from
        program.stdin.write('\x1b');
        answer.push(`${typed} needs its screen: write it in claude.ai, or with what to choose.`);
        end();
        break;
      }
      await pause(1000);
    }
  }
})().catch(e => { console.error(e); process.exit(1); });
