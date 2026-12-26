// Starts one bridge.js (its own AI process) per session: the main chat always, a project or a task when it has mail. They
// share this container, its files and the AI's sign-in; each gets only its own key.
const { fork } = require('child_process');

const { KEEPER_URL: keeper, BOT_KEY: key, ...env } = process.env;
const running = new Set(), MAX = 6;  // about 300 MB each while running
const pause = ms => new Promise(ok => setTimeout(ok, ms));

function start({ address, ...s }) {
  running.add(address);
  console.log(`start ${address}`);
  fork('/app/bridge.js', [], { env: { ...env, KEEPER_URL: keeper, SESSION: JSON.stringify({ address, ...s }) } })
    .on('exit', async code => {
      console.log(`end ${address}: ${code}`);
      if (code !== 0) await pause(10e3);  // one that keeps failing
      running.delete(address);
    });
}

(async () => {
  for (;;) {
    try {
      const r = await fetch(`${keeper}/wake?running=${[...running]}`, { headers: { Authorization: `Bearer ${key}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      for (const s of await r.json()) if (s.address === 'main' || running.size < MAX) start(s);
      if (running.size >= MAX) await pause(5e3);  // the others wait for a free place
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      await pause(5e3);
    }
  }
})();
