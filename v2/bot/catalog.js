#!/usr/bin/env node
// catalog         -> what this assistant can turn on, and what is on
// catalog <name>  -> suggest it to the owner; the keeper bot asks them with buttons
const [name] = process.argv.slice(2);
fetch(`${process.env.KEEPER_URL}/${name ? "offer" : "catalog"}`, name ? { method: "POST", body: name } : {})
  .then(async r => console.log(name ? (r.ok ? "offered: the owner decides in the keeper bot" : r.status == 409 ? "not offered (unknown, already on, or offered recently)" : `not offered (HTTP ${r.status})`) : r.ok ? await r.text() : `catalog unavailable (HTTP ${r.status})`))
  .catch(e => console.log(`keeper unreachable: ${e.message}`));
