// Bridge: the AI over ACP (JSON-RPC on stdio), the owner's messages through the keeper. No keys here.
const { spawn } = require('child_process');
const fs = require('fs');

const keeper = process.env.KEEPER_URL;
const sessionFile = '/home/bot/acp.session';
const cwd = '/home/bot/work';
fs.mkdirSync(cwd, { recursive: true });

const agent = spawn('claude-agent-acp', [], { stdio: ['pipe', 'pipe', 'inherit'] });
agent.on('exit', code => { console.log(`agent exited: ${code}`); process.exit(1); });

let nextId = 1, reply = '', idle = 0, restart = false, tools = [], stuck = null, answered = true;
// The bot's limits, given to each session too: an organization's own settings replace the image's managed-settings.json.
// Its own settings files don't count: the bot can write those, and an allow rule or a hook in one would widen its limits.
// No plan mode: leaving it would end auto mode.
const _meta = { claudeCode: { options: { disallowedTools: ['WebFetch', 'EnterPlanMode', 'ExitPlanMode'], settingSources: [], allowDangerouslySkipPermissions: false } } };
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
const setMode = (sessionId, modeId) => call('session/set_mode', { sessionId, modeId });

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
    if (u.sessionUpdate === 'current_mode_update' && u.currentModeId === 'acceptEdits') setMode(m.params.sessionId, 'default').catch(() => process.exit(1));  // the adapter's stand-in on a model without auto mode: it would edit files unasked
  } else if (m.method === 'session/request_permission') {
    ask(m).catch(e => console.log(`ask: ${e.message}`));
  } else if (m.id !== undefined) {
    send({ id: m.id, error: { code: -32601, message: `${m.method} not supported` } });
  }
}

async function ask(m) {  // Allow/Deny on the phone via the keeper bot; no answer = deny
  const { toolCall, sessionId } = m.params || {};
  const options = (m.params?.options || []).filter(o => o.kind !== 'allow_always');  // each OK is for once: no tap widens the limits
  const name = toolCall?.name || '';
  // No OK needed: web search, the catalog (turning an entry on still asks), a service's tools (the keeper limits them)
  const free = name === 'WebSearch' || (name === 'Bash' && /^catalog( [\w-]+)?$/.test(toolCall.rawInput?.command))
    || tools.some(s => name.startsWith(`mcp__${s.name}__`));
  const once = free && options.find(o => o.kind === 'allow_once');
  if (once) return send({ id: m.id, result: { outcome: { outcome: 'selected', optionId: once.optionId } } });
  if (stuck && answered) watch(sessionId);  // a question (4 minutes at most) isn't being stuck, unless the last one got no answer
  const short = { allow_once: 'Yes', reject_once: 'No' };  // Claude's own names are too long for a button
  const { choice } = await fetch(`${keeper}/ask`, { method: 'POST', body: JSON.stringify({ title: toolCall?.title || 'a tool', options: options.map(o => short[o.kind] || o.name) }) })
    .then(r => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))
    .catch(e => (console.log(`ask: ${e.message}`), {}));
  answered = choice != null;
  const o = options[choice] ?? options.find(o => o.kind?.startsWith('reject'));
  send({ id: m.id, result: { outcome: o ? { outcome: 'selected', optionId: o.optionId } : { outcome: 'cancelled' } } });
}

function watch(sessionId) {  // stuck for 15 minutes: cancel, and if that doesn't help, restart
  clearTimeout(stuck);
  stuck = setTimeout(() => {
    send({ method: 'session/cancel', params: { sessionId } });
    stuck = setTimeout(() => process.exit(1), 60e3);
  }, 15 * 60e3);
}

async function session(caps, mcpServers) {
  if (caps.loadSession && fs.existsSync(sessionFile)) {
    const sessionId = fs.readFileSync(sessionFile, 'utf8').trim();
    try { await call('session/load', { sessionId, cwd, mcpServers, _meta }); return sessionId; }
    catch (e) { console.log(`session/load failed, new session: ${e.message}`); }
  }
  const { sessionId } = await call('session/new', { cwd, mcpServers, _meta });
  fs.writeFileSync(sessionFile, sessionId);
  return sessionId;
}

(async () => {
  const init = await call('initialize', { protocolVersion: 1, clientCapabilities: { fs: { readTextFile: false, writeTextFile: false }, terminal: false } });
  tools = await services() || [];
  const sessionId = await session(init.agentCapabilities || {}, tools);
  const auto = () => setMode(sessionId, 'auto').catch(e => {  // the settings default alone doesn't apply over ACP; refused: e.g. turned off by the owner's organization
    console.log(`auto mode: ${e.message}; other tools ask the owner`);
    return setMode(sessionId, 'default');  // not the mode it was last in: that may edit files unasked
  });
  await auto();
  console.log(`session ${sessionId}`);
  const refresh = async (exitOnFail = true) => {  // a service turned on or off: its tools, in the same conversation
    const now = await services();  // null: the keeper didn't answer, keep the tools
    if (!now || JSON.stringify(now) === JSON.stringify(tools)) return;
    const late = new Promise((_, fail) => setTimeout(() => fail(new Error('no answer in 2 minutes')), 120e3).unref());
    try { await Promise.race([call('session/load', { sessionId, cwd, mcpServers: now, _meta }), late]); await auto(); tools = now; }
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
    answered = true;
    watch(sessionId);
    await refresh(false);  // a service turned on a moment ago is already usable for this message
    reply = '';
    try { await call('session/prompt', { sessionId, prompt: [{ type: 'text', text }] }); }
    catch (e) { reply += `\n[error: ${e.message}]`; }
    clearTimeout(stuck);
    stuck = null;
    await fetch(`${keeper}/reply`, { method: 'POST', body: reply.trim() || '(no reply)' })
      .then(r => r.ok || console.log(`keeper: reply HTTP ${r.status}`), e => console.log(`keeper: ${e.message}`));
    if (restart) process.exit(0);  // a reload failed with a message in hand: a fresh start loads the tools cleanly
    if (text.startsWith('/model')) await auto();  // another model may have auto mode, or not
  }
})().catch(e => { console.error(e); process.exit(1); });
