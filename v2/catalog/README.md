# Adding a service to the catalog

The keeper knows no service by name. A service is a folder here plus a program that keeps the contract below; nothing
in the keeper, the installer or the bot changes for it.

## The folder: `catalog/<name>/`

`entry.json`:

| Field | Meaning |
|---|---|
| `title` | What the owner sees in `/extensions`, e.g. "Galshan" |
| `kind` | `service` (this guide); `assistant` is the AI bot itself (`catalog/claude`) |
| `source` | `https://github.com/<owner>/<repo>@<full commit>`: downloaded into the build context `${SRC}`. Or leave it out and use published images pinned by digest. Review the commit, not the repo name (a fork's commits show under the parent's address too) |
| `keys` | Keys the keeper makes for this setup and passes to the compose file as environment variables. `ADMIN_TOKEN`: the owner's actions; `ASSISTANT`: the assistant's calls. Never put a key in the repo |
| `url` | Its address on the keeper's network, e.g. `http://{name}:8000` (`{name}` is the copy's name) |
| `mcp` | `true`: it has tools for the assistant at `<url>/mcp` |
| `features` | The path of its owner-action list, e.g. `/features` |
| `first` | The name of an owner action to run right after it is turned on, e.g. `status` (which can lead on to linking it) |
| `copies` | `true`: the owner may add more of it (one container set each, see Accounts) |
| `watch` | The name of an owner action (a GET) the keeper runs every 10 minutes; when its answer offers an action, the owner is told once, with its button (e.g. `status`: WhatsApp was unlinked) |
| `events` | The path that tells the keeper what is new, e.g. `/events`: this service is a source of events (below) |
| `hosts` | Internet hosts it needs, e.g. `["mmg.whatsapp.net"]` (`"*.zoom.us"`: any name under zoom.us, for hosts that differ per account; only public addresses), when it is on no network with internet: it reaches these alone, port 443 (one that differs per owner: `x-host`, below), through the keeper: `HTTPS_PROXY: http://${NAME:?}:${ADMIN_TOKEN}@tachles_keeper:3128` |
| `ssh` | `true`: it may ask the owner for one computer to reach over SSH (`"x-host": "ssh"`, below) |
| `hears` | It turns audio and video into text: the path for that, as katzran's `/jobs`, with its `USER_TOKEN`. The keeper uses whichever is on when it needs the words itself (an event that is a recording); the assistant uses the service's own tool |
| `uses` | Other services it calls, e.g. `{"KATZRAN_TOKEN": "katzran"}`: the environment variable that gets that service's `USER_TOKEN`. The keeper makes the key and turns that service on with this one, the first time; they talk directly, at its `url`. Must work while the other is off. A service made to be used lists `USER_TOKEN` in its `keys` |
| `with_assistant` | `true`: turned on together with the assistant, the first time |

`compose.yaml`: one compose project, `name: ${PROJECT:-tachles-v2}-<name>`. Build from `${SRC}` or use pinned images. Join the
keeper's network under the service's name:
`networks: { svc: { aliases: ["${NAME:?}"] } }` with `svc: { external: true, name: "${PROJECT:-tachles-v2}_svc" }`. Harden it: `read_only`,
`cap_drop: [ALL]`, `no-new-privileges`, a memory limit. With `copies`, use `${NAME:?}` for the alias and the volume names.

## The program: what the keeper calls

Every call carries `Authorization: Bearer <key>`. The service checks it and answers 401/404 to anything else.

- **Assistant: `POST /mcp`** (MCP over HTTP, JSON answers) with the `ASSISTANT` key. The keeper forwards it unchanged, so
  the tool list is the service's own. The assistant reaches nothing else of the service.
- **Owner: `GET <features>`** with the `ADMIN_TOKEN`. The answer is `{"features": [action, ...]}`; the keeper shows one
  button per action in the service's `/extensions` menu and fetches the list again each time the menu opens:
  ```json
  {"name": "log", "title": "Recent pages", "method": "GET", "path": "/log", "summary": "The last 10 pages opened",
   "input": {"type": "object", "properties": {...}, "required": [...]}}
  ```
  An action is called with the `ADMIN_TOKEN`: a GET with its inputs in the query string, any other method with a JSON body
  (so secret and file inputs only on those; an empty tick list sends no value in a GET).
  The answer is JSON; the keeper shows it as text (a list one line each, an object `key: value · ...`). An action that
  changes something and takes no input asks the owner "Sure?" first.
  `"x-asked": true`: no "Sure?", for an action whose button comes with the question itself (an offer).
  An action with `"x-menu": false` isn't in the menu; it is reached through an answer's buttons: `{"next": {"text": "...",
  "actions": [{"name": "website", "title": "a.com ✓", "args": {"site": "a.com"}}]}}` gives a button per listed action,
  its `args` already given (not asked again). That's how a service nests menus (Websites → a website → an account). A change still asks "Sure?"
  when nothing is left to ask. The keeper doesn't check `args` against the action's inputs: the service checks them. Such
  buttons stop working when the keeper restarts (the owner opens the menu again).
- **Input types** (in each property; the keeper asks for each required input in the chat):
  - a plain string: asked as text. Its `description` is the question.
  - `"x-secret": true`: deleted from the chat right away and never written to the transcript (passwords, keys).
  - `"x-file": true`: the owner sends a file (or pastes it); its text is the value (e.g. a cookies.txt). Deleted from the chat too.
  - `"x-host": true`: the service's own address, when each owner has another (a Grafana, a Jira of their own). What the owner types comes as
    `https://name.example.com/path`, and the keeper opens that host for this service (each copy its own), while the action runs and, once it
    answers 2xx with JSON (so refuse a wrong one with a 4xx), in place of the one before; one that fails or doesn't answer leaves it as it was. Only what they type opens one, never an `args`, a button or
    an `enum`. Https on port 443 and public names only (IPv4); a redirect to another host stays closed. One per action. A change counts for new connections.
  - `"x-host": "ssh"`: the same for one computer reached over SSH; only for an entry with `"ssh": true`. The owner types a name or IPv4 address, with a
    port or not; it comes as `host:port` (22 if none). The keeper opens exactly that: `CONNECT host:port` at the same proxy, as written there. It may be in the
    owner's own network (one address per service, of either kind: a new one replaces it), or the bot's own machine (by its address there), but no container next to the keeper; the name is looked up again on every connection.
    A tunnel silent for 5 minutes is closed: use `ServerAliveInterval 60`. On the bot's own machine a login with root, sudo or Docker could read all the keeper's keys: warn, and refuse it if you can.
  - `"enum": [...]`: buttons, one per choice.
  - `"type": "array"` with `"x-options": "<GET path>"`: a tick list. The path answers `[{"id", "name", "on"}]` (ids are strings); the value
    is the ticked ids, or `"*"` for "all, new ones too".
- **What next:** an answer `{"next": {"text": "...", "action": {...}}}` shows the text instead, then runs that action
  if it asks the owner for input, e.g. "open this address and sign in", then a secret input for the code it gives (OAuth sign-ins).
  Its `"args"` are inputs already known: not asked again (e.g. the website, so only the file is asked).
  After an input the text is shown without the action's title, so it must make sense on its own ("Account work saved", not "Saved").
- **Asking the owner: `POST http://tachles_keeper:8082/ask`** with its own `ADMIN_TOKEN`, `{"title", "options": [...]}`
  → `{"choice": <index>}`, or `{"choice": null}` after two minutes (not done, but not a no). One at a time: 429 `{"refused": "open"}` while its last question is
  still open, 429 `{"refused": "unanswered", "asked": "10:56", "until": "11:09"}` (the owner's local time) for 10 minutes after one got no answer,
  unless the owner has written since to the session that calls ("send it again"): so tell the assistant to try again when they write, not before.
  If they write to the session that called instead of tapping, the question closes at once: `{"choice": null, "wrote": true}` (= not done; the next call may ask again).
  Don't keep a "not again" of your own: the keeper is the one place that decides when not to ask. For a question that may come again (a site), add `"about": "<what>"` and
  While the owner is in claude.ai (any question, up to 6,000 characters): 429 `{"refused": "session", "say": "..."}`: pass `say` to the assistant as the tool's answer
  (it asks the owner there and calls again, the same; the keeper then answers `{"choice": 0}`).
  `"deny": <index>`: after a tap on that option the same `about` gets 429 `{"refused": "denied", "asked": "03:29"}` for an hour, or until the owner writes to the session that calls.
  Say what happened: not answered isn't a no.
  Pass on the call's `X-Call` header: then the question shows in that session's own topic, if it has one, and only words to that session close it. For approvals such as "may the assistant read this new
  site?"; every question comes to the owner in one place, under the service's title.
  - `"text"`: before a change, all of what will be done (up to 50,000 characters, more is a 400): shown exactly, each line marked `│`, hidden characters
    written out (⟨U+200B⟩), spaces that could go unnoticed as ␣, a long one as a file. Don't mark or cut it yourself.
  - `"bulk": true`: nothing leaves the owner's hands (no mail, post, message or share to anyone; e.g. moving or creating their own files). After 3 yeses to the same tool
    for the same session (with `X-Call`), the keeper adds "Yes, and for 10 min"; then that tool's questions with `bulk` get `{"choice": 0}` at once, and the owner gets one summary at the end.
    Never for what goes out. The first option must be the yes. The keeper records every question and answer (titles only) for /approvals.
  - An option over 40 characters is listed in full in the question, by number; short ones read better. `title` says in a line what it is (500 characters, spaces and line ends are not kept).
  - `"wait"`: seconds until the question closes (120 if not given, at most 300), counted from the call. The keeper ends the assistant's call after 400 seconds, doing it included. Let the call itself wait 15 seconds more, so an answer in the last second still arrives.
- **The owner's time zone:** `X-Zone` (like `Asia/Jerusalem`, as set with /timezone) on each `POST /mcp` and on the keeper's own calls: show times in it.
- **Which session calls:** `X-Session` on each `POST /mcp`, set by the keeper: `main`, `website` (a project), `website/fix-login` or `main/fix-login` (a task). It stays the same as long as the task lives; a closed task
  opened again, or a new one given the same name, has the same one. No header: no open session (e.g. a task just closed); don't guess one.
  It tells sessions apart, but is no lock between them: they share one box.
- **Files:** a tool that takes files has an input `file` (a number) or `files` (a list); one that makes a file answers with its number. While the
  call runs, with its own `ADMIN_TOKEN` and the call's `X-Call` header passed on: `GET http://tachles_keeper:8082/file/<number>` gives one the call
  names (its name is in the Content-Type), `POST .../file?name=<name>` keeps one for the session that called → its number (1 GB at most, sent and read piece by piece; both ways have a `Content-Length`; 413, or a connection that breaks while sending: too big or no room; save what you read first, a pause of 30 seconds ends it, and compare its size). One over 50 MB is for services only (Telegram and the assistant take no bigger ones) and goes a day after its last use. Work that takes longer than the call: answer with a job, and let a later call of the same session bring the result. Nothing else, and nothing after the call.
  Before a file leaves the owner's hands: `/ask` with `"file": <number>` (or a list) and the `X-Call` header shows them with the question.
- **Offering an action: `POST http://tachles_keeper:8082/offer`** with its own `ADMIN_TOKEN`, `{"title", "action": {"name",
  "title", "args"}}` (one of its listed actions, as in an answer's buttons) → 200 without waiting for the owner (the keeper reads the action list meanwhile, so the service must be able to answer).
  The offer shows in the assistant's chat; a tap runs the action in the keeper chat, so what it asks (a file, a
  password) never goes through the assistant's. 429 within a minute of the last one, 400 not one of its actions, 502 not sent. E.g. "this site has a sign-in".

- **Events: `GET <events>?after=<cursor>`** with the `ADMIN_TOKEN`, every 3 minutes in the owner's day: what is new since that cursor, the
  oldest first, 100 at most → `{"cursor": "...", "events": [...]}`. An empty `after` (the first time): only the cursor to start from, no events.
  An event, the same for every source: `key` (its own id, never reused), `text`, `time` (Unix), `who`, `place` (the chat, mailbox, calendar, repo), `thread`
  (what belongs together), `link`, `to_me` (addressed to the owner), `mine` (the owner wrote it), `before` (up to 5 earlier items of the thread,
  `[{"who", "text", "mine"}]`). `audio` (a recording: the path to get it at this service, with the `ADMIN_TOKEN`; its words are added to `text`; at most 2 minutes of work for one, 5 for all that came together). Only `key` and `text` are needed. The keeper keeps each once and gives all sources' events together to the sorter, an AI
  without tools, which makes them tasks, updates of tasks, news or nothing by the owner's `sort-events` recipe. **The owner picks the places**
  (chats, mailboxes ...) in an owner action of the service, none at first; the service sends nothing else.

## Accounts and other credentials

Each service holds and uses its own credentials: only it knows how to refresh a token, pool connections or keep a
session. The keeper never stores them and never forwards them.

- **One account = one copy**, for every connection (WhatsApp, Slack, GitHub, Google): `"copies": true`, one container set
  per account, named `<name>-<label>`, with its own keys, tools and settings.
- **Only Galshan** keeps accounts inside one service: site logins are many and small. There every tool takes an `account` argument, and the service offers an `accounts` tool that names
  them and what each covers, live (never the secrets). When exactly one account fits, the service uses it without being
  told; with several, it refuses and lists them. Tools never return a secret.
- **The owner manages them** through owner actions: add (with secret, file or link inputs), sign in again, rename,
  remove.
- **Storage.** On the service's own volume, never in a repo or a log; Turn off keeps the volume, so removing an account
  (an owner action) is what deletes its secret. **Encrypt it: `GET http://tachles_keeper:8082/key`** with the
  `ADMIN_TOKEN` → `{"key": "..."}`, this service's own, always the same, ready for Fernet (Python's `cryptography`); keep it in memory only.
  404: the owner has set no passphrase: store as is, and ask again before each save and at least every hour; once there is a key, encrypt what is there.
  423: locked since the machine restarted: what is encrypted can't be read, so say "Locked: type your passphrase in the keeper chat", save nothing over it, and ask again at the next call.
  Encrypted, and the key doesn't open it or it is 404 (the passphrase was forgotten, or a wrong restore): not connected; set the old file aside once (`.locked`), never write over it; only the owner's
  Disconnect or Forget deletes it. Any other answer, or none: as 423.

## Rules

- The assistant reaches a service only through the keeper, with the `ASSISTANT` key; it never sees `ADMIN_TOKEN` or a
  credential, and no tool or error message may carry one.
- Owner actions never appear in the assistant's tool list. Action paths start with `/` (on the service itself) and carry no query; names differ in their first 30 bytes.
  The keeper follows no redirect from a service.
- The compose file takes no network alias but `${NAME}`, and no service key, `container_name` or `hostname` that is
  another service's name or `tachles_keeper` (the keeper's).
- A service needs internet only if its job does; keep everything else on internal networks (see `whatsapp/`).
- Page text, messages and files a service reads are untrusted data: it never acts on what they say.

## Examples

- `katzran/`: Voice to text, for other services (`uses`), the keeper (`hears`) and the assistant (its tool `to_text`: a file's number → its words): no owner actions, one for the whole system.
- `galshan/`: Galshan, web browsing. Tools `browse` (with `account`) and `accounts`; it keeps the owner's websites and accounts
  on its volume and asks through `/ask` before a new site. Owner actions at `/features`: websites, sign in with a
  password (secret) or cookies (file), add cookies, rename and remove (the current accounts as choices), status, stop.
- `media/`: Audio & Video: one tool, `cut`: a file number in, its length or pieces cut by timecodes out as file numbers (mp3, m4a, wav, mp4); ffmpeg with fixed arguments, no internet, asks nothing.
- `shortlinks/`: Short links on the owner's own shortener (a small service of theirs that takes `POST /api/shorten` with a key). Connect: its address (`x-host`) and the key; one tool, `shorten`; an address that is itself a key asks first (`/ask` with `text`).
- `whatsapp/`: read-only WhatsApp, with copies for more accounts. Owner actions at `/admin/features`: Status (not
  linked: on to linking), Link with phone (a code to type in WhatsApp), Choose chats (a tick list; the gateway keeps the
  pick and gives the assistant only those chats). `first: status` walks the owner into linking right after turning it on.
  After the code is typed in WhatsApp, Status says it is linked (a service can't message the owner by itself). Upgrading
  from a keeper that linked WhatsApp itself: Turn off and on once; the gateway keeps the link, the assistant's key and
  the chosen chats.
