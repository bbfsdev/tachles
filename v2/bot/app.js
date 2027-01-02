// The other way to run a session, while the owner has it open in the AI's own app (for Claude: claude.ai): a regular session
// in a terminal nobody sees. What is new is typed into it, also what they write in Telegram; what they write in the app, and
// every answer, goes to Telegram too.
const fs = require('fs');
const { randomUUID } = require('crypto');
const { env, address, name, ai, keeper, auth, key, cwd, sessionFile, mailbox, about, services, recipes, terminal } = require('./session.js');

const pause = ms => new Promise(ok => setTimeout(ok, ms));
const headers = { ...auth, 'X-App': '1' };
let busy = false, link = '', typed = '', command = false, turn = 0, answer = [], ended = false, read = 0;
let sending = Promise.resolve();  // to Telegram, in order

async function post(path, body) {  // the keeper may just be starting again: what is for the owner isn't lost
  for (let i = 0; i < 5; i++) {
    try { return await fetch(keeper + path, { method: 'POST', headers, body }); }
    catch (e) { console.log(`keeper: ${e.message}`); await pause(3000); }
  }
}

async function tell(what) {  // -> is it still to be open here?
  if ((await post('/app', JSON.stringify(what)))?.status !== 401) return true;
  leave();
}

async function leave() {
  for (let i = 0, was; busy && i < 60; i = read === was ? i + 1 : 0) {  // hidden, closed or only in Telegram: it may finish, unless nothing moves
    was = read;
    await pause(1000);
  }
  process.exit(0);
}

const start = () => { busy = true; ended = false; turn++; };
const told = what => { sending = sending.then(() => tell(what)); };
function heard(words, owner) {  // typed here, or the owner's from there
  if (words.trim() === typed) typed = '';
  else told(owner ? { spoke: words.slice(0, 20000) } : { began: true });
}
function end() {  // its answer; only then the next words
  const body = answer.join('\n\n').trim(), its = turn;
  [answer, ended, command] = [[], false, false];
  sending = sending.then(() => post('/reply', body)).then(() => { if (turn === its) busy = false; });
}

(async () => {
  const id = fs.existsSync(sessionFile) ? fs.readFileSync(sessionFile, 'utf8').trim() : randomUUID(), file = ai.app.file(id, cwd);
  const old = fs.existsSync(file), known = [await services() || [], recipes()];
  read = old ? fs.statSync(file).size : 0;
  ai.app.prepare();
  const args = ai.app.args({ id, old, name, servers: [mailbox, ...known[0]], about: about('The owner has you open in the app too: they read all you write here, and your answers also go to your chat in Telegram, if there is one; what they write there comes here as their words. A tool that needs their OK asks in Telegram: before you call one, write a line that it waits for their tap there.') });
  const program = terminal(args);
  program.on('exit', code => { console.log(`app session ended: ${code}`); process.exit(link && code === 0 ? 0 : 1); });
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
        heard(m.said, m.owner);
      }
      if (m.works && !busy) {  // e.g. a recipe called there by its name
        start();
        told({ began: true });
      }
      if (m.more) heard(m.more, true);
      if (m.text) answer.push(m.text);
      if (m.end) ended = true;
      if (typeof m.output === 'string' && command) {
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
  const quiet = async () => {  // a question may wait there for the owner for hours: that isn't being stuck
    for (let n = 1, was = read, still = 0, told_ = false; busy; n++) {
      await pause(1000);
      still = read === was ? still + 1 : 0;
      was = read;
      if (still >= 120 && !told_) told_ = await tell({ link, waiting: true });  // Telegram is told once: a question waits here, or a long step
      if (n % 10 === 0) await tell({ link });
    }
  };
  for (let first = '?fresh', n = 1; ; n++) {
    await quiet();
    let next;
    try {
      const r = await fetch(`${keeper}/next${first}`, { headers });
      if (r.status === 401) return leave();
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      first = '';
      if (r.status === 204) {
        await tell({ link });  // again: it may have been closed and opened in between
        const now = n % 6 === 0 && !busy && await services();  // a service turned on or off, a recipe changed: the same conversation again, with them
        if (now && !busy && JSON.stringify([now, recipes()]) !== JSON.stringify(known)) process.exit(0);
        continue;
      }
      next = (await r.text()).replace(/[\x00-\x09\x0b-\x1f\x7f]/g, ' ').trim();  // no keys, only text
      if (!/^\[(mailbox|timer|keeper)\]|^\//.test(next)) next = `[telegram] ${next}`;  // the owner's words from Telegram: there they read a question as words
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      first = '?fresh';
      await pause(5000);
      continue;
    }
    await quiet();  // the owner may have written there meanwhile
    typed = next;
    start();
    if (/^\/(clear|resume|exit|quit)\b/.test(typed)) {  // it would be another conversation, or none
      answer.push(`${typed} doesn't work while this is open in claude.ai.`);
      end();
      continue;
    }
    command = typed.startsWith('/');
    const before = read, most = /^\/compact\b/.test(typed) ? 300 : 60;
    program.stdin.write(`\x1b[200~${typed}\x1b[201~`);  // as one paste
    await pause(500);
    program.stdin.write('\r');
    for (let i = 0; read === before; i++) {  // it didn't arrive, e.g. a question on the screen took it
      if (i > most) process.exit(1);
      if (i === 3 && /^\/model \S/.test(typed)) program.stdin.write('\r');  // sure?
      if (i === 15 && command && most === 60) {  // a /command that shows a list to choose from: closed, it may say so
        answer.push(`${typed} needs its screen: write it in claude.ai, or with what to choose.`);
        program.stdin.write('\x1b');
      }
      if (i === 18 && command && most === 60) {
        end();
        break;
      }
      await pause(1000);
    }
  }
})().catch(e => { console.error(e); process.exit(1); });
