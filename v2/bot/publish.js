// The publisher: puts one of the owner's pages (keeper/pages.py) at claude.ai, and ends. Only an AI's own session can do that, so
// it is one in a terminal nobody sees, as in app.js, with one task and nothing but the files of that page. Started by start.js.
const fs = require('fs');
const { randomUUID } = require('crypto');
const { ai, keeper, auth, cwd, terminal } = require('./session.js');

(async () => {
  const r = await fetch(`${keeper}/page`, { headers: auth });
  if (r.status === 204) process.exit(0);  // changed back meanwhile
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  const page = await r.json(), id = randomUUID(), file = ai.app.file(id, cwd), names = Object.keys(page.files);
  for (const f of fs.readdirSync(cwd)) fs.rmSync(`${cwd}/${f}`, { recursive: true });
  for (const n of names) fs.writeFileSync(`${cwd}/${n}`, page.files[n]);
  const stop = code => { fs.rmSync(file, { force: true }); process.exit(code); };
  ai.app.prepare();
  const program = terminal(ai.publish.args({ id, names, ...page }));
  program.on('exit', code => { console.log(`publisher ended: ${code}`); stop(1); });
  for (let i = 0; i < 90; i++) {
    await new Promise(ok => setTimeout(ok, 1000));
    const done = fs.existsSync(file) && ai.publish.done(fs.readFileSync(file, 'utf8'));
    if (!done) continue;
    const r = await fetch(`${keeper}/page`, { method: 'POST', headers: auth, body: JSON.stringify(done) });
    console.log(`page ${page.name}: ${names} ${done.version || (done.live ? `is ${done.live} there: all of it again` : 'failed')} (${i + 1} s)`);
    stop(r.ok ? 0 : 1);
  }
  console.log('publisher: nothing in 90 seconds');
  stop(1);
})().catch(e => { console.error(e); process.exit(1); });
