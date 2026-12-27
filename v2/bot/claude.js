// What is Claude's own: how it starts, its limits, its modes and its tools' names. Another AI = another file like this one.
module.exports = {
  command: 'claude-agent-acp',
  // The limits, given to each session too: an organization's own settings replace the image's managed-settings.json.
  // Its own settings files don't count: the bot can write those, and an allow rule or a hook in one would widen its limits.
  // No plan mode: leaving it would end auto mode.
  _meta: { claudeCode: { options: { disallowedTools: ['WebFetch', 'EnterPlanMode', 'ExitPlanMode'], settingSources: [], allowDangerouslySkipPermissions: false } } },
  // The sorter reads what strangers wrote: no tools at all, nothing kept, a cheaper model
  sorter: { claudeCode: { options: { tools: [], settingSources: [], allowDangerouslySkipPermissions: false, model: 'sonnet', persistSession: false } } },
  modes: { unasked: 'auto', ask: 'default' },
  recipes: '/etc/claude-code/.claude/skills',  // the owner's, read-only
  tooLoose: 'acceptEdits',  // the adapter's stand-in on a model without auto mode: it would edit files unasked
  // A tool call -> what it is, for the bridge's rules: { search }, { command }, { skill }, { service }, { writes }
  tool: ({ name = '', rawInput: i = {} }) => ({
    search: name === 'WebSearch',
    command: name === 'Bash' ? i.command : undefined,
    skill: name === 'Skill' && !i.args ? i.skill : undefined,
    service: name.match(/^mcp__(.+?)__/)?.[1],
    writes: ['Write', 'Edit'].includes(name) ? i.file_path : undefined,
  }),
};
