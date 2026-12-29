// The other way to run a session, while the owner has it open in the AI's own app (for Claude: claude.ai): a regular session
// in a terminal nobody sees. What is new is typed into it; the owner's words and answers are in the app, Telegram gets none.
const { spawn } = require('child_process');
const fs = require('fs');
const { randomUUID } = require('crypto');
const { env, address, name, ai, keeper, auth, key, cwd, sessionFile, mailbox, about, services, recipes } = require('./session.js');

const pause = ms => new Promise(ok => setTimeout(ok, ms));
const quote = s => `'${s.replaceAll("'", `'\\''`)}'`;
const headers = { ...auth, 'X-App': '1' };
let busy = false, link = '', typed = '';

async function tell(what) {  // -> is it still to be open here?
  const r = await fetch(`${keeper}/app`, { method: 'POST', headers, body: JSON.stringify(what) }).catch(e => console.log(`keeper: ${e.message}`));
  if (r?.status !== 401) return;
  for (let i = 0; busy && i < 60; i++) await pause(1000);  // hidden or closed: it may say its last words
  process.exit(0);
}

(async () => {
  const id = fs.existsSync(sessionFile) ? fs.readFileSync(sessionFile, 'utf8').trim() : randomUUID(), file = ai.app.file(id, cwd);
  const old = fs.existsSync(file), known = [await services() || [], recipes()];
  let read = old ? fs.statSync(file).size : 0;
  ai.app.prepare();
  const args = ai.app.args({ id, old, name, servers: [mailbox, ...known[0]], about: about('The owner opened you in the app and reads all you write here, not in Telegram.') });
  const terminal = spawn('script', ['-qfec', `stty cols 150 rows 45; exec ${[ai.app.command, ...args].map(quote).join(' ')}`, '/dev/null'],
    { cwd, stdio: ['pipe', env.APP_SHOW ? 'inherit' : 'ignore', 'inherit'], env: { ...ai.app.env(env), TERM: 'xterm-256color', MAIL_KEY: key, WORK: cwd } });
  terminal.on('exit', code => { console.log(`app session ended: ${code}`); process.exit(link ? 0 : 1); });
  fs.writeFileSync(sessionFile, id);

  setInterval(() => {  // what it writes down: the owner's words, the end of a turn, its link
    if (!fs.existsSync(file)) return;
    const fd = fs.openSync(file), more = Buffer.alloc(fs.fstatSync(fd).size - read);
    fs.readSync(fd, more, 0, more.length, read);
    fs.closeSync(fd);
    const end = more.lastIndexOf(10) + 1;  // whole lines only
    read += end;
    for (const l of more.subarray(0, end).toString().split('\n').filter(Boolean)) {
      const m = ai.app.line(JSON.parse(l));
      if (m.link && m.link !== link) tell({ link: link = m.link });
      if (m.said) {
        busy = true;
        if (m.owner && m.said.trim() !== typed.trim()) tell({ spoke: true });
      }
      if (m.end) busy = false;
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
    busy = true;
    const before = read;
    terminal.stdin.write(`\x1b[200~${typed}\x1b[201~`);  // as one paste
    await pause(500);
    terminal.stdin.write('\r');
    for (let i = 0; read === before; i++) {  // it didn't arrive, e.g. a question on the screen took it
      if (i > 60) process.exit(1);
      await pause(1000);
    }
  }
})().catch(e => { console.error(e); process.exit(1); });
