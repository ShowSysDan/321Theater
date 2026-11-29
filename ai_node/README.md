# 3·2·1→Theater AI node

A dedicated box (a GPU server) that runs the AI model for every 321Theater app
server, **without database access**.

```
 app servers (claim jobs from PostgreSQL, build prompts, store results)
      │  HTTPS, certificate pinned by fingerprint, every request signed
      ▼
 AI node: ai_node.py ──► Ollama on 127.0.0.1 (no password, never on the network)
```

- The app servers do all the database work: they claim AI jobs from the queue,
  build the prompt (already scrubbed of names, contacts and money), and write
  the results. The node only gets one model call at a time and keeps nothing.
- The node has no database login, no S3 keys and no 321Theater app code. It's
  one standard-library Python file (`ai_node.py`).
- Only six routes, mirroring the parts of Ollama's API the app uses:
  `GET /api/version`, `GET /api/tags`, `GET /api/ps` (which models are loaded:
  names, sizes and unload time only), `POST /api/chat`, `POST /api/pull`, and
  `POST /api/load` (3.61.1: warms a model up with an empty chat; allowed models
  only, takes a model slot like a call, and waits no longer than the caller).
  Ollama's delete / create / copy / push are not reachable. Chat requests are
  rebuilt from an allow-list (roles, text, JSON format, clamped options).
- Security on the LAN:
  - HTTPS with a self-signed certificate. The app servers **pin** its SHA-256
    fingerprint and check it before sending anything, so notes and comments
    never go to a box that isn't this one.
  - Every request is signed with a shared secret (HMAC-SHA256), within a
    ±60 s clock window, and each request can be used only once.
  - `NODE_ALLOW_IPS` (required): only the app servers' addresses may connect.
    Anything else is dropped before TLS.
  - At most 32 connections at once and 8 per address. A connection that hasn't
    sent a valid signature within 15 s of connecting is cut, so a slow or
    idle client can't hold a slot.
  - A chat call waits for a free model slot and for the first byte no longer
    than the app server itself waits (the app sends its deadline in the signed
    request), so a call the app gave up on never keeps the GPU busy.
  - The node's log has method, path, status, time, IP and an error code, never
    prompt or answer text.

## Before you install

- **Clocks must be in sync** on the AI box and on every app server that uses
  it. A request signed more than 60 s away from the node's clock is refused
  (`node_unauthorized`), so every AI call fails. Use NTP (systemd-timesyncd or
  chrony) on all of them and check with `timedatectl`: it must say
  `System clock synchronized: yes`.

  ```bash
  timedatectl                     # "System clock synchronized: yes"
  sudo timedatectl set-ntp true   # turn on systemd-timesyncd if it says no
  ```

- **Keep the box single-purpose.** Ollama has no password and listens on
  127.0.0.1, so anyone with a login on this machine can use it directly (run
  prompts, pull or delete models). Don't give other people shell accounts on it
  and don't run other services there.
- Know the app servers' IP addresses. The node won't start without them.

## Install (on the AI box, Debian / Ubuntu, Python 3.8+)

```bash
sudo git clone --filter=blob:none --sparse https://github.com/ShowSysDan/321Theater /opt/321ai-node-src
cd /opt/321ai-node-src && sudo git sparse-checkout set ai_node
sudo bash ai_node/install.sh --with-ollama
```

`--with-ollama` installs Ollama with its official installer (if it isn't
there yet) and writes a systemd drop-in,
`/etc/systemd/system/ollama.service.d/50-321theater-localhost.conf`, that pins
`OLLAMA_HOST=127.0.0.1:11434`. It never overwrites a drop-in of that name that
you wrote yourself, and it warns if Ollama still listens on a network address.

On the first run the node **does not start yet**: `NODE_ALLOW_IPS` is empty,
and the script warns about it. Edit `/etc/321ai-node/node.env`:

- `NODE_ALLOW_IPS` (**required** since 3.61.1): **every** app server's IP or CIDR,
  comma-separated, e.g. `10.201.2.101,10.201.2.102,10.201.2.103`. While it is
  empty the node refuses to start (`CONFIG_INVALID NODE_ALLOW_IPS is required`
  in its journal).
- `NODE_MODELS`: the model(s) the app uses, e.g. `llama3.1:8b`. **Pull on AI
  node** in Settings → AI works only for models listed here; **Load now**
  follows the chat rule. Empty = chat and load with any model installed on the
  node, but pulls are always refused.

```bash
sudo systemctl restart 321ai-node
sudo systemctl status 321ai-node      # should be "active (running)"
```

**Firewall the port too.** `NODE_ALLOW_IPS` drops other addresses, but a
firewall keeps them from reaching the service at all. Allow the node's port
(11500 unless you changed `NODE_LISTEN`) only from the app servers, and never
open Ollama's port 11434. With ufw, for example:

```bash
sudo ufw allow from 10.201.2.101 to any port 11500 proto tcp
sudo ufw allow from 10.201.2.102 to any port 11500 proto tcp
```

The install prints three values (as `AI_NODE_*` lines): the URL, the secret and
the certificate fingerprint. The URL is printed as `https://<this-box-ip>:11500`:
replace the placeholder with the address the app servers use to reach this box.

```
AI_NODE_URL=https://10.201.2.150:11500
AI_NODE_SECRET=…
AI_NODE_CERT_SHA256=…
```

The secret is printed only when install.sh creates it (or with
`--show-secret`): it's a password, so paste it only into Settings → AI (or an
app server's `.env`) and clear the terminal scrollback afterwards.

## Connect the app servers (Settings → AI → AI node)

Since 3.61.1 the node is set up **once, in the app**, for every server on the
database (no `.env` edit, no restart):

1. On any app server, open Settings → AI → **AI node (shared GPU box)**.
2. Tick **Use the AI node**, paste the **Node URL**, **Certificate SHA-256** and
   **Secret**, and set the **Node model** (blank = the app's local model; it
   must be listed in `NODE_MODELS`). The secret is write-only: it's never
   shown again, and a blank secret keeps the saved one.
3. Press **Test node**. It tests the values as typed, from the app server that
   answered your click, without saving: it reads the node's version, which models are loaded, and its model
   list, so it proves the pin, the secret, the clock and the allow-list for
   that server. (A blank secret can only be tested against the saved URL and
   fingerprint, so the saved secret is never sent anywhere else.)
4. Press **Save AI node settings**. They go into the shared `app_settings`
   (`ai_node_enabled`, `ai_node_url`, `ai_node_cert_sha256`, `ai_node_model`,
   `ai_node_secret`); every app server picks them up within about a minute.
5. Work through the checklist under the panel (*Node status from this
   server*):
   - **Reachable from this server** (with the node's Ollama version), or
     *Not reachable* with a code (see [Errors](#errors-you-may-see)).
   - **Model … is installed on the node**, or press **Pull on AI node**.
   - **Loaded in memory and ready** (MB on the GPU, unloads in N min unless
     used), or press **Load now** so the first job doesn't wait for a cold
     load. *Loaded in memory: unknown* means the node runs a release older
     than 3.61.1 (no `/api/ps`): update it.

   Pull and Load are queued model jobs with progress in the panel, visible
   from every server; one model job per app server runs at a time.

The **Servers** table then has an **AI node** column with each server's own
view of the node (each server talks to the node itself, so a server missing
from `NODE_ALLOW_IPS` shows *Down* there while the others are fine).
**Test this server** reports the server's local Ollama **and** the node. Run
one real job (AI Extract, or a weekly summary — see Settings → AI → AI
History) to prove the model answers.

**Per-server overrides (optional).** A server whose `.env` sets
`AI_NODE_URL`, `AI_NODE_SECRET` and `AI_NODE_CERT_SHA256` uses those instead of
the shared settings (restart it after editing: the app reads `.env` only at
start). Set all three or none: a partial set means that server uses **no** node
(see [App server: node not used](#app-server-node-not-used)). `AI_NODE_MODEL`
overrides the node model, and `AI_NODE_URL=off` keeps a server off the node
entirely. A `TEST_MODE` server ignores the shared settings unless its `.env` says
`AI_NODE_URL=shared` (3.61.2; or sets its own three keys), so a test box never sends work to production's node by
accident.

**Fallback.** Each app server checks the node and its own Ollama (if any) every
minute, sends calls to the node first while it answers with the model, and
moves a call to its own Ollama only when **nothing reached a model**: node
unreachable, `cert_mismatch`, `node_unauthorized`, `node_busy`,
`ollama_unreachable`, `node_model_not_allowed`, `node_bad_model` or
`node_ollama_http_404`. A
timeout or error after the model started answering is final (no call runs
twice). The app server logs `AI_FAILOVER job=… from=node code=…`, and a job
that ran on the local model records that model (and is never reused as if the
node model wrote it). Keep Ollama with a model on at least one app server if
AI should keep working through a node outage.

## node.env settings

`/etc/321ai-node/node.env` (owner root, group `321ai-node`, mode 640). Restart
after any change: `sudo systemctl restart 321ai-node`.

| Key | Default | What it does |
| --- | --- | --- |
| `NODE_LISTEN` | `0.0.0.0:11500` | Address:port to listen on (HTTPS). Keep the port above 1023: the service has no privilege to bind lower ports. |
| `NODE_SECRET` | generated | Shared secret, **at least 32 characters** (shorter and the node won't start). The secret saved in Settings → AI (and any app server's `AI_NODE_SECRET` override) must be exactly this. |
| `NODE_CERT` / `NODE_KEY` | `/etc/321ai-node/node.crt` / `.key` | TLS certificate + key, made by install.sh. |
| `NODE_OLLAMA_URL` | `http://127.0.0.1:11434` | The Ollama on this machine. Must be a loopback address. |
| `NODE_MODELS` | empty | Allowed models, comma-separated. Empty: chat with any installed model, pulls refused. Set: chat, pull and load only these. `llama3.2` also matches `llama3.2:latest`. |
| `NODE_ALLOW_IPS` | empty (**required**) | App servers allowed to connect, IPs or CIDRs, comma-separated. |
| `NODE_MAX_CONCURRENT` | `2` (1–16) | Model calls at once. The cluster's Settings → AI "concurrent sessions" also limits this. |
| `NODE_QUEUE_S` | `600` (1–3600) | How long a call may wait for a free slot (never longer than the app server waits). |
| `NODE_MAX_CTX` | `32768` (2048–262144) | Largest context size (`num_ctx`) a caller may ask for. |

## Adding an app server later

1. Add its IP to `NODE_ALLOW_IPS` in `/etc/321ai-node/node.env`, then
   `sudo systemctl restart 321ai-node` (and open the firewall for it).
2. Only if this server should override the shared settings in its `.env`, get
   the three values:
   - `AI_NODE_URL`: `https://<this box's address>:11500` (the port from
     `NODE_LISTEN`).
   - `AI_NODE_CERT_SHA256`: re-running `sudo bash ai_node/install.sh` prints
     it every time, or read it from the certificate:

     ```bash
     openssl x509 -in /etc/321ai-node/node.crt -noout -fingerprint -sha256
     ```

     The app accepts it with or without the colons, in either case.
   - `AI_NODE_SECRET`: a plain re-run does **not** print it (it shows
     `<unchanged — re-run with --show-secret …>`). Either run
     `sudo bash ai_node/install.sh --show-secret`, or read it as root:

     ```bash
     sudo grep '^NODE_SECRET=' /etc/321ai-node/node.env
     ```
3. With the shared settings in Settings → AI, step 1 (allow-list + firewall)
   is all a new server needs: it picks the node up by itself. Look at its row
   in Settings → AI → Servers (AI node column), or press **Test this server**
   on it. Step 2's values are needed only for a server that overrides the
   shared settings in its `.env` (then restart it).

## Update

```bash
cd /opt/321ai-node-src && sudo git pull && sudo bash ai_node/install.sh
```

The update installs the new `ai_node.py` and systemd unit and restarts the
service. It never overwrites `node.env` or the certificate, and never prints
the secret (add `--show-secret` if you need it).

Settings added in a newer release are **appended** to your existing
`node.env`, commented out, so nothing changes until you choose to set them
(the built-in defaults apply). They go at the end of the file under a line
like
`# ── Added by install.sh on 2026-11-29 14:05 (commented out; nothing above was changed) ──`,
each with its explanation from `node.env.example`. A key already in the file,
set or commented out, is never added again, and existing lines are never
rewritten. Before appending, the script saves a backup next to it
(`node.env.bak-YYYYMMDD-HHMMSS`, mode 600) and prints
`Added to node.env (commented out): KEY1, KEY2 — backup: <path>`. Nothing
missing = nothing added and no backup. After an update, look at the end of
`node.env` for that block. (On the app servers, `install.sh` does the same for
`.env` via `python3 app_config.py --add-missing`.)

A change to request signing or to the node's routes ships to the node **and**
every app server together; the release notes say when. 3.61.1 is one (new
`/api/ps` and `/api/load`, and new AI heartbeat fields on the app servers):
update the node and **all** app servers together.

## Rotating the certificate or the secret

**Certificate.** install.sh makes a self-signed EC P-256 certificate valid
for **10 years** (`CN=<hostname>-321ai-node`), only when `node.crt` or
`node.key` is missing. The app servers check only its SHA-256 fingerprint, not
the hostname or IP, so you can change the node's address (and `AI_NODE_URL`)
without a new certificate. To rotate it on purpose:

```bash
sudo rm /etc/321ai-node/node.crt /etc/321ai-node/node.key
cd /opt/321ai-node-src && sudo bash ai_node/install.sh   # prints the new AI_NODE_CERT_SHA256
```

From the moment the node restarts, **every app server still holding the old
fingerprint fails with `cert_mismatch`** (nothing is sent, so nothing leaks;
servers with their own Ollama fall back to it, the others' AI Extract and
weekly summaries wait in the queue and then fail with `ai_busy` /
`no_ai_server`). Paste the new fingerprint into Settings → AI → AI node
straight away (**Test node**, **Save**), and into the `.env` of any server that
overrides it (then restart that server).

**Secret.** Make a new one (at least 32 characters; `openssl rand -hex 32`
gives 64), put it in `node.env`, and restart the node:

```bash
NEW="$(openssl rand -hex 32)"
sudo sed -i "s/^NODE_SECRET=.*/NODE_SECRET=${NEW}/" /etc/321ai-node/node.env
sudo systemctl restart 321ai-node
echo "AI_NODE_SECRET=${NEW}"     # then clear the terminal scrollback
```

Then type the same value into Settings → AI → AI node → **Secret**, **Test
node**, **Save** (and set `AI_NODE_SECRET` in the `.env` of any server that
overrides it, then restart that server). Until then, calls fail with
`node_unauthorized` (and go to a server's own Ollama where there is one).

## Errors you may see

**Test node** / **Test this server** (Settings → AI) show the code in their
message; the AI node checklist and the **Servers** table's AI node column show
the last check's result. The codes `cert_mismatch`, `unreachable`,
`node_unauthorized`, `node_busy`, `ollama_unreachable`,
`node_model_not_allowed`, `node_bad_model` and `node_ollama_http_404` mean
nothing reached a model, so the call was retried on the app server's own Ollama when
it has the model. A failed AI job shows the
text below; codes without their own text show "The AI job failed. Try again.",
and the code itself is in the app server's log
(`journalctl -u 321theater | grep AI_JOB_FAILED` → `err=<code>`).

| Code | Meaning | Fix |
| --- | --- | --- |
| `cert_mismatch` | The saved fingerprint (or `AI_NODE_CERT_SHA256`) doesn't match the node's certificate. Nothing was sent. | Copy the current fingerprint (see [Adding an app server later](#adding-an-app-server-later)) into Settings → AI → AI node (or the `.env` override, then restart 321theater). |
| `unreachable` | No connection: node down, wrong address / port, firewall, or this app server's IP isn't in `NODE_ALLOW_IPS` (the node's journal then shows `REFUSED ip=… reason=not_allowed`). | `systemctl status 321ai-node`, check the Node URL, the firewall and `NODE_ALLOW_IPS`. |
| `node_unauthorized` | The saved secret (or `AI_NODE_SECRET`) differs from `NODE_SECRET`, or the clocks differ by more than a minute. | Compare the secrets; run `timedatectl` on both boxes. |
| `node_model_not_allowed` | The model isn't in `NODE_MODELS`. For **Pull on AI node**, also when `NODE_MODELS` is empty. | Add the model to `NODE_MODELS`, restart 321ai-node. |
| `ollama_unreachable` | The node is up but its Ollama isn't. | `systemctl status ollama`, `journalctl -u ollama`. |
| `node_busy` | All `NODE_MAX_CONCURRENT` slots stayed busy longer than `NODE_QUEUE_S` (or than the app server was willing to wait). | Try again; lower the cluster's concurrent sessions or raise `NODE_MAX_CONCURRENT` if the GPU has room. |
| `node_ollama_http_404` | The model isn't installed on the node. | **Pull on AI node** in Settings → AI (the model must be in `NODE_MODELS`), or `ollama pull <model>` on the node. |
| `node_ollama_http_<other>` | The node's Ollama returned that HTTP error. | `journalctl -u ollama` on the node. |
| `node_ollama_timeout` | The node's Ollama didn't answer in time (often a large model still loading). | Try again; check the GPU / memory and `journalctl -u ollama`. |
| `node_ollama_reset` | The node's connection to its Ollama dropped. | `journalctl -u ollama`. |
| `node_bad_model` | The model name isn't a valid name. | Fix the Node model in Settings → AI or `AI_NODE_MODEL`. |
| `node_not_found` (e.g. **Load now** against a pre-3.61.1 node; an old node's missing `/api/ps` shows only as *Loaded in memory: unknown*), `node_bad_json`, `node_bad_body`, `node_bad_messages` | The node didn't understand the request. Usually the node and the app servers run different releases. | Update the node and the app servers to the same release. |
| `node_too_large` | The request was over 2 MB, or Ollama's model list / version answer was over 1 MB. | Use a smaller document; report it if it repeats. |
| `truncated`, `first_byte`, `read_timeout`, `reset` | The answer was cut off, or the model took too long to start or to continue. The node's journal shows the reason on that request's line (`code=ollama_read_timeout`, `stream_error`, `line_too_large`, `client_gone`). | Try again; a smaller or already-loaded model helps. |

The node's own log:

```bash
journalctl -u 321ai-node -f
```

- `START listen=… ollama=… models=… max_concurrent=…`: it started.
- `CONFIG_INVALID <reason>`: it refused to start (short `NODE_SECRET`, empty
  or bad `NODE_ALLOW_IPS`, non-loopback `NODE_OLLAMA_URL`, bad
  `NODE_LISTEN`, unreadable certificate…). systemd retries every 5 s.
- `POST /api/chat 401 3ms ip=10.201.2.101 code=unauthorized`: one line per
  request, with an error code when it failed.
- `REFUSED ip=… reason=not_allowed | too_many_from_ip | too_many_connections`
  and `CONN_ERROR ip=… err=<type>` (e.g. a TLS failure, or a connection cut
  for not signing within 15 s): logged at most once a minute per address and
  reason.

### App server: node not used

An app server uses the node when the shared settings (Settings → AI → AI
node: **Use the AI node** ticked, URL, secret and fingerprint saved) are valid,
or when its own `.env` sets `AI_NODE_URL`, `AI_NODE_SECRET` and
`AI_NODE_CERT_SHA256` — **all** three, valid. The URL is just
`https://address:port` (no path, no user name, port 1–65535), the secret is at
least 32 characters, and the fingerprint is 64 hex digits (colons allowed).
Settings → AI refuses bad values when you save; a bad `.env` (or a partial set,
e.g. a leftover secret with no URL) makes that server use **no** node at all —
not even the shared one — and write one line to its log naming the first
problem (once per configuration), e.g.

```
CONFIG_INVALID key=AI_NODE source=env reason=AI_NODE_SECRET_must_be_at_least_32_characters_
```

The server then uses only its own Ollama (`OLLAMA_URL` in `.env`, else the URL
in Settings → AI, else `http://127.0.0.1:11434`). A server with no Ollama of its
own takes no AI jobs at all; the jobs run on another capable server, or end as
`no_ai_server`. Its AI node column in Settings → AI → Servers shows —.

Other reasons a server shows — there: `AI_NODE_URL=off` in its `.env` (on
purpose), or it is a `TEST_MODE` server without `AI_NODE_URL=shared` (or its own
`AI_NODE_*` lines) — it ignores the shared node by design, and its node panel
says so. **Test node** still passes there, because it tests the typed values.

Check on the app server:

```bash
cd <app dir> && venv/bin/python app_config.py          # lists the AI_NODE_* overrides (secret masked)
journalctl -u 321theater | grep CONFIG_INVALID
```

`app_config.py` warns `only … of the three AI_NODE_* keys are set — this server
uses NO AI node (not even the one in Settings → AI) until all three are set, or
all three are removed` for a partial set, and notes `AI_NODE_URL=off`; it
doesn't check the values, so a complete but invalid set shows only in the
`CONFIG_INVALID` log line. Fix `.env`, then `sudo systemctl restart 321theater`.

### App server log lines

The node's own log stays in its journal (`journalctl -u 321ai-node`); the app
servers log what they did with it (ids, codes, timings and model names only):

- `AI_JOB_START job=… via=node|local model=…`, `AI_JOB_DONE … secs=… model=…
  [failovers=N]`, `AI_JOB_FAILED … err=… model=… [failovers=N]` (a failed pull
  adds Ollama's own reason), `AI_JOB_CANCELLED`, and `AI_CALL_FAILED code=…`
  for one failed call of a weekly run.
- `AI_FAILOVER job=… from=node code=…`: the call went to the server's own
  Ollama instead.
- `AI_NODE_UP` / `AI_NODE_DOWN err=…` / `AI_NODE_MODEL has_model=…` /
  `AI_NODE_REMOVED`: that server's view of the node changed (each worker
  checks, so it may appear once per worker). `AI_LOCAL_*` is the same for the
  server's own Ollama.
- `AI_MODEL_PULL_QUEUED` / `AI_MODEL_LOAD_QUEUED … target=node`,
  `AI_MODEL_PULLED`, `AI_MODEL_LOADED`, and `AI_NODE_TEST` for **Test node**.

## The service (systemd hardening)

`321ai-node.service` runs `python3 -I /opt/321ai-node/ai_node.py` as the
unprivileged `321ai-node` user, restarts it 5 s after any exit, and logs to the
journal as `321ai-node`. It is locked down to what it needs (its own files, an
inbound port and a loopback connection to Ollama): no capabilities
(`CapabilityBoundingSet=` empty, `NoNewPrivileges`), a read-only system
(`ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `PrivateDevices`), only
IPv4 / IPv6 / Unix sockets, a system-call filter (`@system-service`), no
namespaces, `MemoryDenyWriteExecute`, protected kernel settings / logs / clock
/ hostname, `ProtectProc=invisible`, `UMask=0077` and `TasksMax=256`. Updates
reinstall the unit from the repository; don't edit
`/etc/systemd/system/321ai-node.service` by hand (use a drop-in if you must).
