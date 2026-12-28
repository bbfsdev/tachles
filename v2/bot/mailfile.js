#!/usr/bin/env node
// mailfile put <path>    -> keeps a file of this session's work folder for a message; prints its number for the mailbox's send tool
// mailfile get <number>  -> saves a file from a message to files/ there
const fs = require('fs'), path = require('path');
const [verb, arg] = process.argv.slice(2), headers = { Authorization: `Bearer ${process.env.MAIL_KEY}` };
(async () => {
  if (!(verb === 'put' && arg || verb === 'get' && /^\d+$/.test(arg))) throw new Error('usage: mailfile put <path> | mailfile get <number>');
  process.chdir(process.env.WORK);
  const file = verb === 'put' && fs.realpathSync(arg);
  if (file && !file.startsWith(process.env.WORK + '/')) throw new Error('only files in your work folder');  // it runs without asking the owner
  const big = new Error('too big: 50 MB a file, 200 MB in all (a bigger one only services can take, by its number)');
  if (file && fs.statSync(file).size > 50e6) throw big;
  const r = await fetch(`${process.env.KEEPER_URL}/file` + (verb === 'put' ? `?name=${encodeURIComponent(path.basename(arg))}` : `/${arg}`),
    verb === 'put' ? { method: 'POST', headers, body: fs.readFileSync(file) } : { headers });
  if (r.status === 413) throw big;
  if (!r.ok) throw new Error(r.status === 404 ? 'no such file for you' : `HTTP ${r.status}`);
  if (verb === 'put') return console.log(await r.text());
  const to = `files/${arg}-${path.basename(decodeURIComponent(r.headers.get('content-type').split('name=')[1]))}`;
  fs.mkdirSync('files', { recursive: true });
  fs.writeFileSync(to, Buffer.from(await r.arrayBuffer()));
  console.log(to);
})().catch(e => { console.error(e.message); process.exit(1); });
