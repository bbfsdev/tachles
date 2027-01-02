// What this session is, for bridge.js, app.js and publish.js. Started by start.js.
const { spawn } = require('child_process');
const fs = require('fs');

const { SESSION, ...env } = process.env;
const { address, type, parent, ai: aiName, key, name } = JSON.parse(SESSION);
const ai = require(`./${aiName}.js`);
const keeper = env.KEEPER_URL, main = address === 'main';
const auth = { Authorization: `Bearer ${key}` };
const home = main ? '/home/bot' : `/home/bot/sessions/${address.replace('/', '.')}`;
const cwd = `${home}/work`;
fs.mkdirSync(cwd, { recursive: true });
const mailbox = { type: 'http', name: 'mailbox', url: `${keeper}/mcp/mailbox`, headers: [{ name: 'Authorization', value: auth.Authorization }] };
// What a project or a task is told; what they all share is in the image (CLAUDE.md)
const about = reads => main ? reads : `You are not the main chat: you are the session of the ${type} ${address}, under ${parent}. Work on what your messages ask, and answer them with the mailbox's send tool (with re), usually to ${parent}. ${reads} There a line without [mailbox], [timer] or [keeper] in front is the owner speaking to you: just answer it. After a [mailbox] line, end with one short line for them: what came, what you did.` + (type === 'project' ? ' You keep the overview of this project (what blocks what, what is next, what waits on the owner) and send work to its tasks; you do no task work yourself.' : '');
// The services the owner turned on that have tools (catalog "mcp"), reached through the keeper, which adds the token
const services = () => fetch(`${keeper}/catalog`).then(r => r.json()).catch(() => null).then(c => c && Object.entries(c)
  .filter(([, e]) => e.on && e.mcp).map(([name, e]) => ({ type: 'http', name, url: `${keeper}/mcp/${name}`, headers: [...mailbox.headers, ...(e.v ? [{ name: 'X-Version', value: e.v }] : [])] })));  // X-Version: changes when the service is rebuilt, so its new tools are loaded (the keeper doesn't pass it on)
// The owner's recipes as they are now: the AI reads them only when it starts or loads a conversation
const recipes = () => {
  try { return fs.readdirSync(ai.recipes).map(n => n + fs.statSync(`${ai.recipes}/${n}/SKILL.md`).mtimeMs).join(); }
  catch { return ''; }  // just being written: loaded at the next look
};

// Its AI's own program, in a terminal nobody sees (app.js, publish.js)
const terminal = args => spawn('script', ['-qfec', `stty cols 150 rows 45; exec ${[ai.app.command, ...args].map(ai.app.quote).join(' ')}`, '/dev/null'],
  { cwd, stdio: ['pipe', env.APP_SHOW ? 'inherit' : 'ignore', 'inherit'], env: { ...ai.app.env(env), TERM: 'xterm-256color', MAIL_KEY: key, WORK: cwd } });
module.exports = { env, address, name, ai, keeper, main, type, auth, key, cwd, sessionFile: `${home}/acp.session`, mailbox, about, services, recipes, terminal };
