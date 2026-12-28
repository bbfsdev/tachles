// Bridge: one session (the main chat, a project or a task): the AI over ACP (JSON-RPC on stdio), its messages through the
// keeper. No keys here but the session's own. Started by start.js.
const { spawn } = require('child_process');
const { createHash } = require('crypto');
const fs = require('fs');
const path = require('path');

const { SESSION, ...env } = process.env;
const { address, type, parent, ai: aiName, key } = JSON.parse(SESSION);
const ai = require(`./${aiName}.js`);
const keeper = env.KEEPER_URL, main = address === 'main';
const auth = { Authorization: `Bearer ${key}` };
const home = main ? '/home/bot' : `/home/bot/sessions/${address.replace('/', '.')}`;
const sessionFile = `${home}/acp.session`;
const cwd = `${home}/work`;
const IDLE = (env.IDLE_MINUTES || 10) * 6;  // polls of 10 s: a project or a task then ends, and starts again when it has mail
fs.mkdirSync(cwd, { recursive: true });

const agent = spawn(ai.command, [], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...env, MAIL_KEY: key, WORK: cwd } });  // mailfile's
agent.on('exit', code => { console.log(`agent exited: ${code}`); process.exit(1); });

let nextId = 1, reply = '', idle = 0, restart = false, tools = [], stuck = null, answered = true, lost = false, full = false;
process.on('message', () => { full = true; });  // start.js: others wait for this place
const mailbox = { type: 'http', name: 'mailbox', url: `${keeper}/mcp/mailbox`, headers: [{ name: 'Authorization', value: auth.Authorization }] };
// What a project or a task is told; what they all share is in the image (CLAUDE.md)
const about = `You are not the main chat: you are the session of the ${type} ${address}, under ${parent}. Work on what your messages ask, and answer them with the mailbox's send tool (with re), usually to ${parent}. The owner sees what you write here only if they opened a topic for you in Telegram. There a line without [mailbox], [timer] or [keeper] in front is the owner speaking to you: just answer it. After a [mailbox] line, end with one short line for them: what came, what you did.` + (type === 'project' ? ' You keep the overview of this project (what blocks what, what is next, what waits on the owner) and send work to its tasks; you do no task work yourself.' : '');
// X-Recipes: an open conversation is loaded again only when something here changed
const params = mcpServers => ({ cwd, mcpServers: [...mcpServers, { ...mailbox, headers: [...mailbox.headers, { name: 'X-Recipes', value: createHash('sha256').update(recipes()).digest('hex') }] }], _meta: ai._meta, ...(main ? {} : { systemPrompt: { mode: 'append', content: [{ type: 'text', text: about }] } }) });
// The services the owner turned on that have tools (catalog "mcp"), reached through the keeper, which adds the token
const services = () => fetch(`${keeper}/catalog`).then(r => r.json()).catch(() => null).then(c => c && Object.entries(c)
  .filter(([, e]) => e.on && e.mcp).map(([name]) => ({ type: 'http', name, url: `${keeper}/mcp/${name}`, headers: mailbox.headers })));
// The owner's recipes as they are now: the AI reads them only when it starts or loads a conversation
const recipes = () => {
  try { return fs.readdirSync(ai.recipes).map(n => n + fs.statSync(`${ai.recipes}/${n}/SKILL.md`).mtimeMs).join(); }
  catch { return ''; }  // just being written: loaded at the next look
};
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
    if (u.sessionUpdate === 'current_mode_update' && u.currentModeId === ai.tooLoose) setMode(m.params.sessionId, ai.modes.ask).catch(() => process.exit(1));
  } else if (m.method === 'session/request_permission') {
    ask(m).catch(e => console.log(`ask: ${e.message}`));
  } else if (m.id !== undefined) {
    send({ id: m.id, error: { code: -32601, message: `${m.method} not supported` } });
  }
}

async function ask(m) {  // Allow/Deny on the phone via the keeper bot; no answer = deny
  const { toolCall, sessionId } = m.params || {};
  const options = (m.params?.options || []).filter(o => o.kind !== 'allow_always');  // each OK is for once: no tap widens the limits
  const t = ai.tool(toolCall || {});
  // No OK needed: web search, the catalog (turning an entry on still asks), files for a message, a service's tools (the
  // keeper limits them), the mailbox, the owner's recipes, its own note
  const free = t.search || /^(catalog( [\w-]+)?|mailfile (put [\w./-]+|get \d+))$/.test(t.command)
    || t.skill && /^[a-z0-9-]+$/.test(t.skill) && fs.existsSync(`${ai.recipes}/${t.skill}`)
    || t.service && [mailbox, ...tools].some(s => s.name === t.service) || t.writes && path.resolve(cwd, t.writes) === `${cwd}/note.md` && !fs.lstatSync(`${cwd}/note.md`, { throwIfNoEntry: false })?.isSymbolicLink();
  const once = free && options.find(o => o.kind === 'allow_once');
  if (once) return send({ id: m.id, result: { outcome: { outcome: 'selected', optionId: once.optionId } } });
  if (stuck && answered) watch(sessionId);  // a question (4 minutes at most) isn't being stuck, unless the last one got no answer
  const short = { allow_once: 'Yes', reject_once: 'No' };  // Claude's own names are too long for a button
  const { choice } = await fetch(`${keeper}/ask`, { method: 'POST', headers: auth, body: JSON.stringify({ title: toolCall?.title || 'a tool', options: options.map(o => short[o.kind] || o.name) }) })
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
    try { await call('session/load', { sessionId, ...params(mcpServers) }); return sessionId; }
    catch (e) { console.log(`session/load failed, new session: ${e.message}`); }
  }
  const { sessionId } = await call('session/new', params(mcpServers));
  fs.writeFileSync(sessionFile, sessionId);
  lost = fs.existsSync(`${cwd}/note.md`);
  return sessionId;
}

async function sort(slow) {  // one look at what is new, in a conversation of its own; then it ends (keeper/events.py)
  const r = await fetch(`${keeper}/next`, { headers: auth });
  if (r.status !== 200) return;
  const text = await r.text();
  const { sessionId } = await call('session/new', { cwd, mcpServers: [], _meta: ai.sorter, systemPrompt: { mode: 'override', content: [{ type: 'text', text: 'You sort what is new for the owner of an assistant. You have no tools. Answer only with the JSON list you are asked for.' }] } });
  clearTimeout(slow);
  watch(sessionId);
  const end = await call('session/prompt', { sessionId, prompt: [{ type: 'text', text }] });
  if (end?.stopReason !== 'end_turn') throw new Error(`sorter: ${end?.stopReason}`);
  const done = await fetch(`${keeper}/reply`, { method: 'POST', headers: auth, body: reply });
  if (!done.ok) throw new Error(`keeper: reply HTTP ${done.status}`);
}

(async () => {
  const slow = setTimeout(() => process.exit(1), 5 * 60e3);  // its AI hangs while starting
  const init = await call('initialize', { protocolVersion: 1, clientCapabilities: { fs: { readTextFile: false, writeTextFile: false }, terminal: false } });
  if (type === 'sorter') {
    await sort(slow);
    process.exit(0);
  }
  tools = await services() || [];
  let known = recipes();
  const sessionId = await session(init.agentCapabilities || {}, tools);
  const auto = () => setMode(sessionId, ai.modes.unasked).catch(e => {  // the settings default alone doesn't apply over ACP; refused: e.g. turned off by the owner's organization
    console.log(`auto mode: ${e.message}; other tools ask the owner`);
    return setMode(sessionId, ai.modes.ask);  // not the mode it was last in: that may edit files unasked
  });
  await auto();
  clearTimeout(slow);
  console.log(`session ${address} ${sessionId}`);
  let first = '?fresh';
  const refresh = async (exitOnFail = true) => {  // a service turned on or off, a recipe changed: in the same conversation
    const now = await services(), found = recipes();  // null: the keeper didn't answer, keep the tools
    if (!now || JSON.stringify(now) === JSON.stringify(tools) && found === known) return;
    const late = new Promise((_, fail) => setTimeout(() => fail(new Error('no answer in 2 minutes')), 120e3).unref());
    try { await Promise.race([call('session/load', { sessionId, ...params(now) }), late]); await auto(); tools = now; known = found; }
    catch (e) { console.log(`reload: ${e.message}`); if (exitOnFail) process.exit(0); restart = true; }  // a fresh start loads them; never with a message in hand
  };
  for (;;) {
    let text;
    try {
      const r = await fetch(`${keeper}/next${first}`, { headers: auth });
      if (r.ok) first = '';
      if (r.status === 204) {  // idle: check once a minute
        if (!main && (full || idle + 1 >= IDLE)) process.exit(0);
        if (++idle % 6 === 0) await refresh();
        continue;
      }
      if (r.status === 401) process.exit(0);  // closed
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      text = await r.text();
    } catch (e) {
      console.log(`keeper: ${e.message}`);
      first = '?fresh';  // its answer may be lost: be told again
      await new Promise(ok => setTimeout(ok, 5000));
      continue;
    }
    answered = true;
    idle = 0;
    watch(sessionId);
    await refresh(false);  // a service turned on a moment ago is already usable for this message
    reply = '';
    const mail = /^\[(mailbox|timer)\]/.test(text);
    if (lost && !text.startsWith('/')) {
      text = `(Your earlier conversation is gone: read note.md in your work folder first.)\n\n${text}`;
      lost = false;
    }
    let end;
    try { end = await call('session/prompt', { sessionId, prompt: [{ type: 'text', text }] }); }
    catch (e) { reply += `\n[error: ${e.message}]`; }
    clearTimeout(stuck);
    stuck = null;
    const failed = end?.stopReason !== 'end_turn';
    if (!main && failed) {  // failed: started once more; the second time its parent is told
      console.log(`turn failed: ${end?.stopReason || reply.trim().slice(-300)}`);
      process.exit(1);
    }
    await fetch(`${keeper}/reply${failed ? '?failed' : ''}`, { method: 'POST', headers: auth, body: reply.trim() || (mail ? '' : '(no reply)') })
      .then(r => r.ok || console.log(`keeper: reply HTTP ${r.status}`), e => { first = '?fresh'; console.log(`keeper: ${e.message}`); });  // it died in the middle: be told of this turn again
    if (restart) process.exit(0);  // a reload failed with a message in hand: a fresh start loads the tools cleanly
    if (text.startsWith('/model')) await auto();  // another model may have auto mode, or not
  }
})().catch(e => { console.error(e); process.exit(1); });
