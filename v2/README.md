# tachles v2

One person's bot on one machine: `keeper` (no AI, all keys, both Telegram bots), `installer` (no AI, the only part with Docker) and the AI bot, a catalog entry (`catalog/claude`).
Design: the task's `simple-design.md`; build order: `build-plan.md`.

    docker compose up -d --build --remove-orphans   # start, restarts by itself
    docker compose logs -f           # watch
    docker compose -f catalog/claude/compose.yaml down && docker compose down   # stop (volumes kept)

Sessions: the bot's box runs several, each its own process and conversation: `main` (the owner's chat, always on), projects (`website`) and tasks (`website/fix-login`), which end after 10 idle minutes and start again when they have mail. They write to each other through the keeper's mailbox (`keeper/mail.py`, SQLite): the sender comes from the session's key, a message is never the owner's OK, and after 4 messages between two sessions without the owner they are asked (Go on / Stop). In the keeper chat: `/sessions`, `/limit website/fix-login 20`. In the assistant's chat the owner asks what is open, or to open one: it gets a topic where they talk to it directly; `/hide` in it (waiting) and `/close` (done), or saying so, delete the topic. The main chat has its own topic, always there. A task also has v1's fields (priority, status, done-when, who waits since when, source, size, blocked-by), a log of updates, and when it says it is done the owner gets Done / Not yet. What is Claude's own is in `bot/claude.js`.

Recipes and timers (`keeper/timers.py`): a recipe is a standard skill, `<name>/SKILL.md`: what to do, in words. The owner asks for one in the main chat or a task's topic and saves it with a tap; the keeper keeps every version and writes the current ones to the volume `<project>_recipes`, which every AI bot mounts read-only where it looks for skills. A timer says when: it runs a recipe in the session it was set in, or is a reminder the keeper sends itself, with no AI. Built-in recipes are in `keeper/recipes/` (an update never replaces one the owner changed or removed). After an update that changes `bot/`, turn Claude off and on in /extensions. Times are the owner's: `/timezone Europe/Paris` in the keeper chat (default Asia/Jerusalem).

Events (`keeper/events.py`): what happened outside, the same from every source (a service with `events` in its entry, catalog/README.md). The keeper asks each source every 3 minutes from 7 to 23 and keeps every event once. All that wait go together to the sorter, at most every 5 minutes and only if there are any: an AI session with no tools, nothing kept, a cheaper model. By the recipe `sort-events` it answers with a list, and the keeper applies it: nothing, news (for the morning summary), an update of a task, or a new task (at most 5 without a word from the owner). At 60 runs a day the owner is asked whether it goes on. Until the owner picks places at a source, nothing is collected there.

Backup: `backup.sh` (run it daily) copies the volumes and `secrets.env` to `~/tachles-v2-backups`, the last 7 kept; the files from the chats are not in it. It holds keys: keep it private (once `/passphrase` is set in the keeper chat, the services that support it encrypt what they keep, in backups from then on; after a restore the keeper asks for it). Restore one volume, with every container that uses it stopped (on a new machine, first copy the backup's `secrets.env` to `v2/`):

    gzip -t <backup>/<volume>.tgz && docker run --rm -i -v <volume>:/d alpine:3 sh -c 'find /d -mindepth 1 -delete; tar xz -C /d' < <backup>/<volume>.tgz

Install: `install.sh` (one line, Linux or WSL; see its header). It asks for the keeper bot's token only and prints the pairing link; the keeper then guides creating the assistant's bot, picking the assistant and signing in, all in Telegram. By hand: put `TG_KEEPER_TOKEN` (optionally `TG_AI_TOKEN`, `TG_OWNER_ID`) in `secrets.env` (or the file `V2_SECRETS` names), never in this repo.

Catalog entry: `catalog/<name>/entry.json` + `compose.yaml`; how to add a service, and the contract the keeper relies on: [catalog/README.md](catalog/README.md). By hand: `NAME=whatsapp docker compose -f catalog/whatsapp/compose.yaml -p tachles-v2-whatsapp down`.
