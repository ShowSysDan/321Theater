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
- Only four routes, mirroring the parts of Ollama's API the app uses:
  `GET /api/version`, `GET /api/tags`, `POST /api/chat`, `POST /api/pull`.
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

- `NODE_ALLOW_IPS` (**required** since 3.61.1): the app servers' IPs or CIDRs,
  comma-separated, e.g. `10.201.2.101,10.201.2.102,10.201.2.103`. While it is
  empty the node refuses to start (`CONFIG_INVALID NODE_ALLOW_IPS is required`
  in its journal).
- `NODE_MODELS`: the model(s) the app uses, e.g. `llama3.1:8b`. **Pull model**
  in Settings → AI only works for models listed here. Empty = chat with any
  model installed on the node, but **Pull model** is always refused.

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

The install prints three lines. Put them in the `.env` of every app server
that should use the node, then restart that app
(`sudo systemctl restart 321theater`; the app reads `.env` only at start).
The URL line is printed as `https://<this-box-ip>:11500`: replace the
placeholder with the address the app servers use to reach this box:

```
AI_NODE_URL=https://10.201.2.150:11500
AI_NODE_SECRET=…
AI_NODE_CERT_SHA256=…
```

All three must be set, and valid, or the app server ignores the node
completely (see [App server: node ignored](#app-server-node-ignored) below).
The secret is printed only when install.sh creates it (or with
`--show-secret`): it's a password, so paste it only into the app servers'
`.env` files and clear the terminal scrollback afterwards.

Settings → AI → Servers then shows those servers "via AI node". **Test this
server** checks only the app server that answered your click (behind a load
balancer or VIP, read the host name at the start of the result:
`<host> → AI node`). It reads the node's version and model list, so it proves
the pin, the secret, the clock and the allow-list, but it doesn't load the
model or send a chat: run one real job (AI Extract, or a weekly summary — see
Settings → AI → AI History) to prove the model answers. Set the model in Settings → AI (or
`OLLAMA_MODEL` per server) and press **Pull model** once.

## node.env settings

`/etc/321ai-node/node.env` (owner root, group `321ai-node`, mode 640). Restart
after any change: `sudo systemctl restart 321ai-node`.

| Key | Default | What it does |
| --- | --- | --- |
| `NODE_LISTEN` | `0.0.0.0:11500` | Address:port to listen on (HTTPS). Keep the port above 1023: the service has no privilege to bind lower ports. |
| `NODE_SECRET` | generated | Shared secret, **at least 32 characters** (shorter and the node won't start). Every app server's `AI_NODE_SECRET` must be exactly this. |
| `NODE_CERT` / `NODE_KEY` | `/etc/321ai-node/node.crt` / `.key` | TLS certificate + key, made by install.sh. |
| `NODE_OLLAMA_URL` | `http://127.0.0.1:11434` | The Ollama on this machine. Must be a loopback address. |
| `NODE_MODELS` | empty | Allowed models, comma-separated. Empty: chat with any installed model, pulls refused. Set: chat and pull only these. `llama3.2` also matches `llama3.2:latest`. |
| `NODE_ALLOW_IPS` | empty (**required**) | App servers allowed to connect, IPs or CIDRs, comma-separated. |
| `NODE_MAX_CONCURRENT` | `2` (1–16) | Model calls at once. The cluster's Settings → AI "concurrent sessions" also limits this. |
| `NODE_QUEUE_S` | `600` (1–3600) | How long a call may wait for a free slot (never longer than the app server waits). |
| `NODE_MAX_CTX` | `32768` (2048–262144) | Largest context size (`num_ctx`) a caller may ask for. |

## Adding an app server later

1. Add its IP to `NODE_ALLOW_IPS` in `/etc/321ai-node/node.env`, then
   `sudo systemctl restart 321ai-node` (and open the firewall for it).
2. Get the three values for its `.env`:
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
3. Put the three lines in the new server's `.env`, restart it
   (`sudo systemctl restart 321theater`), and press **Test this server** in
   Settings → AI on it.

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
every app server together; the release notes say when.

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
fingerprint fails with `cert_mismatch`** (nothing is sent, so nothing leaks,
but its AI Extract and weekly summaries wait in the queue and then fail with
`ai_busy` / `no_ai_server`). Put the new `AI_NODE_CERT_SHA256` in each app
server's `.env` and restart it (`sudo systemctl restart 321theater`) straight
away.

**Secret.** Make a new one (at least 32 characters; `openssl rand -hex 32`
gives 64), put it in `node.env`, and restart the node:

```bash
NEW="$(openssl rand -hex 32)"
sudo sed -i "s/^NODE_SECRET=.*/NODE_SECRET=${NEW}/" /etc/321ai-node/node.env
sudo systemctl restart 321ai-node
echo "AI_NODE_SECRET=${NEW}"     # then clear the terminal scrollback
```

Then set `AI_NODE_SECRET` to the same value in every app server's `.env` and
restart each one. Between the node's restart and an app server's restart, that
server's calls fail with `node_unauthorized`.

## Errors you may see

**Test this server** (Settings → AI) shows the code in its message; the
**Servers** table shows the last probe's result. A failed AI job shows the
text below; codes without their own text show "The AI job failed. Try again.",
and the code itself is in the app server's log
(`journalctl -u 321theater | grep AI_JOB_FAILED` → `err=<code>`).

| Code | Meaning | Fix |
| --- | --- | --- |
| `cert_mismatch` | `AI_NODE_CERT_SHA256` doesn't match the node's certificate. Nothing was sent. | Copy the current fingerprint (see [Adding an app server later](#adding-an-app-server-later)); restart 321theater. |
| `unreachable` | No connection: node down, wrong address / port, firewall, or this app server's IP isn't in `NODE_ALLOW_IPS` (the node's journal then shows `REFUSED ip=… reason=not_allowed`). | `systemctl status 321ai-node`, check `AI_NODE_URL`, the firewall and `NODE_ALLOW_IPS`. |
| `node_unauthorized` | `AI_NODE_SECRET` differs from `NODE_SECRET`, or the clocks differ by more than a minute. | Compare the secrets; run `timedatectl` on both boxes. |
| `node_model_not_allowed` | The model isn't in `NODE_MODELS`. For **Pull model**, also when `NODE_MODELS` is empty. | Add the model to `NODE_MODELS`, restart 321ai-node. |
| `ollama_unreachable` | The node is up but its Ollama isn't. | `systemctl status ollama`, `journalctl -u ollama`. |
| `node_busy` | All `NODE_MAX_CONCURRENT` slots stayed busy longer than `NODE_QUEUE_S` (or than the app server was willing to wait). | Try again; lower the cluster's concurrent sessions or raise `NODE_MAX_CONCURRENT` if the GPU has room. |
| `node_ollama_http_404` | The model isn't installed on the node. | **Pull model** in Settings → AI (the model must be in `NODE_MODELS`), or `ollama pull <model>` on the node. |
| `node_ollama_http_<other>` | The node's Ollama returned that HTTP error. | `journalctl -u ollama` on the node. |
| `node_ollama_timeout` | The node's Ollama didn't answer in time (often a large model still loading). | Try again; check the GPU / memory and `journalctl -u ollama`. |
| `node_ollama_reset` | The node's connection to its Ollama dropped. | `journalctl -u ollama`. |
| `node_bad_model` | The model name isn't a valid name. | Fix the model in Settings → AI or `OLLAMA_MODEL`. |
| `node_not_found`, `node_bad_json`, `node_bad_body`, `node_bad_messages` | The node didn't understand the request. Usually the node and the app servers run different releases. | Update the node and the app servers to the same release. |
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

### App server: node ignored

An app server uses the node only when `AI_NODE_URL`, `AI_NODE_SECRET` and
`AI_NODE_CERT_SHA256` are **all** set and valid: the URL is just
`https://address:port` (no path, no user name, port 1–65535), the secret is at
least 32 characters, and the fingerprint is 64 hex digits (colons allowed).
Otherwise the app server ignores the node and writes one line to its log
naming the first problem it found (once per configuration), e.g.

```
CONFIG_INVALID key=AI_NODE reason=AI_NODE_SECRET_must_be_at_least_32_characters_
```

and falls back to its own Ollama (`OLLAMA_URL` in `.env`, else the URL in
Settings → AI, else `http://127.0.0.1:11434`). A server with no Ollama of its
own then takes no AI jobs at all; the jobs run on another capable server, or
end as `no_ai_server`. Settings → AI → Servers won't show it "via AI node".

Check on the app server:

```bash
cd <app dir> && venv/bin/python app_config.py          # lists the AI_NODE_* keys (secret masked)
journalctl -u 321theater | grep CONFIG_INVALID
```

`app_config.py` warns `only … of the three AI_NODE_* keys are set — the app
IGNORES the AI node until all three are` for a partial set; it doesn't check
the values, so a complete but invalid set shows only in the `CONFIG_INVALID`
log line. Fix `.env`, then `sudo systemctl restart 321theater`.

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
