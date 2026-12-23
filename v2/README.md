# tachles v2

One person's bot on one machine: `keeper` (no AI, all keys, both Telegram bots), `installer` (no AI, the only part with Docker) and the AI bot, a catalog entry (`catalog/claude`).
Design: the task's `simple-design.md`; build order: `build-plan.md`.

    docker compose up -d --build --remove-orphans   # start, restarts by itself
    docker compose logs -f           # watch
    docker compose -f catalog/claude/compose.yaml down && docker compose down   # stop (volumes kept)

Install: `install.sh` (one line, Linux or WSL; see its header). It asks for the keeper bot's token only and prints the pairing link; the keeper then guides creating the assistant's bot, picking the assistant and signing in, all in Telegram. By hand: put `TG_KEEPER_TOKEN` (optionally `TG_AI_TOKEN`, `TG_OWNER_ID`) in `secrets.env` (or the file `V2_SECRETS` names), never in this repo.

Catalog entry: `catalog/<name>/entry.json` + `compose.yaml`. Its images are published images pinned by digest, or built from source: this download, or `"source": "https://github.com/<owner>/<repo>@<full commit>"`, which a throwaway container downloads and the compose file builds from `${SRC}` (a build context only). `"copies": true` allows several accounts: copy `<name>-<label>` is project `tachles-v2-<name>-<label>`, `NAME` in the compose file and `{name}` in `"url"` (by hand: `NAME=whatsapp docker compose -f catalog/whatsapp/compose.yaml -p tachles-v2-whatsapp down`). GitHub serves a fork's commits under the parent's address too: review the commit, not the repo name.
