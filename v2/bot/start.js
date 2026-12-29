// Starts one bridge.js (its own AI process) per session: the main chat always, a project or a task when it has mail. They
// share this container, its files and the AI's sign-in; each gets only its own key.
const { fork } = require('child_process');
const fs = require('fs');

const { KEEPER_URL: keeper, BOT_KEY: key, ...env } = process.env;
const running = new Map(), MAX = env.MAX_SESSIONS || 6;  // about 300 MB each while running; those open in the app don't count, the keeper limits them, nor the publisher, gone in seconds
let failed = [];
const pause = ms => new Promise(ok => setTimeout(ok, ms));

function start(s) {
  console.log(`start ${s.address}`);
  const child = fork(`/app/${s.app ? 'app' : s.type === 'publisher' ? 'publish' : 'bridge'}.js`, [], { env: { ...env, KEEPER_URL: keeper, SESSION: JSON.stringify(s) } });
  running.set(s.address, { child, app: s.app || s.type === 'publisher' });
  child.on('error', e => { console.log(`${s.address}: ${e.message}`); running.delete(s.address); })
    .on('exit', async code => {
      console.log(`end ${s.address}: ${code}`);
      for (const p of fs.readdirSync('/proc').filter(Number)) {  // nothing it started runs on: its AI, a hung command
        try { if (fs.readFileSync(`/proc/${p}/environ`, 'utf8').includes(`MAIL_KEY=${s.key}`)) process.kill(p, 'SIGKILL'); } catch {}
      }
      if (code !== 0) { await pause(10e3); failed.push(s.address); }
      running.delete(s.address);
    });
}

(async () => {
  for (;;) {
    try {
      const told = failed.splice(0);
      const r = await fetch(`${keeper}/wake?running=${[...running.keys()]}&failed=${told}&sorter=1&publisher=1`, { headers: { Authorization: `Bearer ${key}` } })
        .catch(e => { failed.push(...told); throw e; });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const wanted = await r.json();
      for (const s of wanted) if (s.address === 'main' || s.app || s.type === 'publisher' || [...running.values()].filter(r => !r.app).length < MAX) start(s);
      if (wanted.some(s => !running.has(s.address))) {  // no place: the idle ones end early
        for (const { child } of running.values()) child.connected && child.send('full', () => {});  // it may just be ending
        await pause(5e3);
      }
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      await pause(5e3);
    }
  }
})();
