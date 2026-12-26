// Bridge: the AI over ACP (JSON-RPC on stdio), the owner's messages through the keeper. No keys here.
const { spawn } = require('child_process');
const fs = require('fs');

const keeper = process.env.KEEPER_URL;
const sessionFile = '/home/bot/acp.session';
const cwd = '/home/bot/work';
fs.mkdirSync(cwd, { recursive: true });

const agent = spawn('claude-agent-acp', [], { stdio: ['pipe', 'pipe', 'inherit'] });
agent.on('exit', code => { console.log(`agent exited: ${code}`); process.exit(1); });

let nextId = 1, reply = '', idle = 0, restart = false, tools = [];
// The services the owner turned on that have tools (catalog "mcp"), reached through the keeper, which adds the token
const services = () => fetch(`${keeper}/catalog`).then(r => r.json()).catch(() => null).then(c => c && Object.entries(c)
  .filter(([, e]) => e.on && e.mcp).map(([name]) => ({ type: 'http', name, url: `${keeper}/mcp/${name}`, headers: [] })));
const pending = new Map();
const send = msg => agent.stdin.write(JSON.stringify({ jsonrpc: '2.0', ...msg }) + '\n');
const call = (method, params) => new Promise((ok, fail) => {
  const id = nextId++;
  pending.set(id, { ok, fail });
  send({ id, method, params });
});

require('readline').createInterface({ input: agent.stdout }).on('line', l => {
  let m;
  try { m = JSON.parse(l); } catch { return console.log(`agent: ${l}`); }
  try { handle(m); } catch (e) {
    console.log(`handle: ${e.message}`);
    if (m.method && m.id !== undefined) send({ id: m.id, error: { code: -32603, message: e.message } });
  }
});

function handle(m) {
  if (!m.method) {  // a response to our call
    const p = pending.get(m.id);
    if (!p) return;
    pending.delete(m.id);
    return m.error ? p.fail(new Error(m.error.message)) : p.ok(m.result);
  }
  if (m.method === 'session/update') {
    const u = m.params.update;
    if (u.sessionUpdate === 'agent_message_chunk' && u.content.type === 'text') reply += u.content.text;
  } else if (m.method === 'session/request_permission') {
    ask(m).catch(e => console.log(`ask: ${e.message}`));
  } else if (m.id !== undefined) {
    send({ id: m.id, error: { code: -32601, message: `${m.method} not supported` } });
  }
}

async function ask(m) {  // Allow/Deny on the phone via the keeper bot; no answer = deny
  const { options = [], toolCall } = m.params || {};
  const name = toolCall?._meta?.claudeCode?.toolName || '';  // a service's tool needs no OK: the keeper limits it (the managed
  if (tools.some(s => name.startsWith(`mcp__${s.name}__`))) {  // settings ignore any allow rule from here)
    const o = options.find(o => o.kind === 'allow_once');
    if (o) return send({ id: m.id, result: { outcome: { outcome: 'selected', optionId: o.optionId } } });
  }
  const short = { allow_once: 'Yes', allow_always: 'Yes, always', reject_once: 'No', reject_always: 'No, never' };  // Claude's own names are too long for a button
  const { choice } = await fetch(`${keeper}/ask`, { method: 'POST', body: JSON.stringify({ title: toolCall?.title || 'a tool', options: options.map(o => short[o.kind] || o.name) }) })
    .then(r => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))
    .catch(e => (console.log(`ask: ${e.message}`), {}));
  const o = options[choice] ?? options.find(o => o.kind?.startsWith('reject'));
  send({ id: m.id, result: { outcome: o ? { outcome: 'selected', optionId: o.optionId } : { outcome: 'cancelled' } } });
}

async function session(caps, mcpServers) {
  if (caps.loadSession && fs.existsSync(sessionFile)) {
    const sessionId = fs.readFileSync(sessionFile, 'utf8').trim();
    try { await call('session/load', { sessionId, cwd, mcpServers }); return sessionId; }
    catch (e) { console.log(`session/load failed, new session: ${e.message}`); }
  }
  const { sessionId } = await call('session/new', { cwd, mcpServers });
  fs.writeFileSync(sessionFile, sessionId);
  return sessionId;
}

(async () => {
  const init = await call('initialize', { protocolVersion: 1, clientCapabilities: { fs: { readTextFile: false, writeTextFile: false }, terminal: false } });
  tools = await services() || [];
  const sessionId = await session(init.agentCapabilities || {}, tools);
  const auto = () => call('session/set_mode', { sessionId, modeId: 'auto' })  // the settings default alone doesn't apply over ACP
    .catch(e => console.log(`auto mode: ${e.message}; other tools ask the owner`));  // e.g. turned off for the account
  await auto();
  console.log(`session ${sessionId}`);
  const refresh = async (exitOnFail = true) => {  // a service turned on or off: its tools, in the same conversation
    const now = await services();  // null: the keeper didn't answer, keep the tools
    if (!now || JSON.stringify(now) === JSON.stringify(tools)) return;
    const late = new Promise((_, fail) => setTimeout(() => fail(new Error('no answer in 2 minutes')), 120e3).unref());
    try { await Promise.race([call('session/load', { sessionId, cwd, mcpServers: now }), late]); await auto(); tools = now; }
    catch (e) { console.log(`reload: ${e.message}`); if (exitOnFail) process.exit(0); restart = true; }  // a fresh start loads them; never with a message in hand
  };
  for (;;) {
    let text;
    try {
      const r = await fetch(`${keeper}/next`);
      if (r.status === 204) {  // idle: check once a minute
        if (++idle % 6 === 0) await refresh();
        continue;
      }
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      text = await r.text();
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      await new Promise(ok => setTimeout(ok, 5000));
      continue;
    }
    const stuck = setTimeout(() => {  // stuck: cancel, and if that doesn't help, restart
      send({ method: 'session/cancel', params: { sessionId } });
      setTimeout(() => process.exit(1), 60e3).unref();
    }, 15 * 60e3);
    await refresh(false);  // a service turned on a moment ago is already usable for this message
    reply = '';
    try { await call('session/prompt', { sessionId, prompt: [{ type: 'text', text }] }); }
    catch (e) { reply += `\n[error: ${e.message}]`; }
    clearTimeout(stuck);
    await fetch(`${keeper}/reply`, { method: 'POST', body: reply.trim() || '(no reply)' })
      .then(r => r.ok || console.log(`keeper: reply HTTP ${r.status}`), e => console.log(`keeper: ${e.message}`));
    if (restart) process.exit(0);  // a reload failed with a message in hand: a fresh start loads the tools cleanly
  }
})().catch(e => { console.error(e); process.exit(1); });
