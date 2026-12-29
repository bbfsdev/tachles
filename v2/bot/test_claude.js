// Offline test of what claude.js makes of a transcript's lines (written by Claude Code 2.1.353). Run: node bot/test_claude.js
const { app } = require('./claude.js');
let bad = 0;
const check = (name, m, want) => {
  const got = app.line(m), ok = !!got.said === !!want.said && !!(got.said && got.owner) === !!want.owner && !!got.end === !!want.end && got.link === want.link;
  bad += !ok;
  console.log(ok ? 'PASS' : 'FAIL', name);
};
const user = (content, more) => ({ type: 'user', isSidechain: false, message: { role: 'user', content }, ...more });
const ai = (stop_reason, more) => ({ type: 'assistant', isSidechain: false, message: { content: [], stop_reason }, ...more });
check('its link', { type: 'bridge-session', bridgeSessionId: 'cse_01Ab' }, { link: 'https://claude.ai/code/session_01Ab' });
check('the owner, in claude.ai', user('hello', { promptSource: 'queued' }), { said: true, owner: true });
check('typed here', user('[mailbox] New: #1', { promptSource: 'typed' }), { said: true });
check('a sub-agent ended', user('<task-notification>', { promptSource: 'system' }), { said: true });
check("a tool's result", user([{ type: 'tool_result', content: 'x' }]), {});
check('a sub-agent is told', user('look', { isSidechain: true }), {});
check('a /command: no turn', user('<command-name>/model</command-name>'), {});
check('... and what it says', user('<local-command-stdout>ok</local-command-stdout>'), {});
check('it made room: not the owner', user('This session is being continued', { isCompactSummary: true }), {});
check('the owner stopped it', user([{ type: 'text', text: '[Request interrupted by user]' }]), { end: true });
check('it calls a tool', ai('tool_use'), {});
check('the end of its turn', ai('end_turn'), { end: true });
check("the end of a sub-agent's", ai('end_turn', { isSidechain: true }), {});
console.log(bad ? 'FAILED' : 'all passed');
process.exit(bad ? 1 : 0);
