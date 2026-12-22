# tachles v2

One person's bot on one machine: `keeper` (no AI, all keys, both Telegram bots) and `bot` (the AI, no keys).
Design: the task's `simple-design.md`; build order: `build-plan.md`.

    docker compose up -d --build     # start, restarts by itself
    docker compose logs -f           # watch
    docker compose down              # stop (volumes kept)

Keys go in `secrets.env` (or the file `V2_SECRETS` names), never in this repo: `TG_AI_TOKEN`, `TG_KEEPER_TOKEN`, and optionally `TG_OWNER_ID`; without it the keeper logs a one-time pairing link, with it open the keeper bot and press Start once.
