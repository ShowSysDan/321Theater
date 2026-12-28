#!/usr/bin/env bash
# 3·2·1→Theater gateway — VPS install / update script (cyclorama).
#
# Installs everything the gateway needs on a Debian VPS with firewalld:
# packages (caddy, python3-venv, fail2ban), the service user, /opt/321gateway
# + venv, /etc/321gateway/gateway.env (GATE_SECRET_KEY auto-generated),
# the systemd unit, its Caddy site file (/etc/caddy/sites.d/321theater.caddy,
# shared Caddy: other apps keep their own files), firewalld rules, and the
# fail2ban jail.
#
# Idempotent: re-running is the UPDATE path — it re-syncs the app files from
# this directory, re-installs requirements, and restarts the service. It
# never overwrites an existing gateway.env or an existing site file; it never
# rewrites the main /etc/caddy/Caddyfile wholesale (only moves 321T's own block
# out of it into sites.d, once, and adds the import line).
#
# Usage:  sudo bash install.sh                 (run from this gateway/ dir —
#                                               e.g. the sparse checkout in
#                                               /opt/321gateway-src/gateway)
#         sudo bash install.sh --rewrite-caddy (also regenerate 321theater.caddy
#                                               from GATE_APP_INTERNAL_URLS —
#                                               use after changing the server
#                                               list in gateway.env)

set -euo pipefail

REWRITE_CADDY=0
for arg in "$@"; do
    case "$arg" in
        --rewrite-caddy) REWRITE_CADDY=1 ;;
        *) echo "Unknown option: $arg" >&2; exit 1 ;;
    esac
done

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/opt/321gateway"
ENV_DIR="/etc/321gateway"
ENV_FILE="${ENV_DIR}/gateway.env"
SERVICE_FILE="/etc/systemd/system/321gateway.service"
CADDYFILE="/etc/caddy/Caddyfile"
SITE="dpc.321.theater"
RUN_USER="gateway"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; exit 1; }
step()  { echo -e "\n${CYAN}==> $*${NC}"; }

echo ""
echo -e "${CYAN}╔══════════════════════════════════════════╗${NC}"
echo -e "${CYAN}║   3·2·1→THEATER — Public Gateway (VPS)   ║${NC}"
echo -e "${CYAN}╚══════════════════════════════════════════╝${NC}"
echo ""

[ "$(id -u)" -eq 0 ] || error "Run as root: sudo bash install.sh"
[ -f "${SRC_DIR}/gateway_app.py" ] || error "gateway_app.py not found next to this script — run it from the gateway/ directory."

# ── Packages ──────────────────────────────────────────────────────────────────
step "Installing packages (caddy, python3-venv, fail2ban)..."
if command -v apt-get &>/dev/null; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy python3-venv fail2ban curl rsync
else
    warn "apt-get not found — install caddy, python3-venv, fail2ban manually, then re-run."
fi
command -v caddy &>/dev/null || error "caddy is not installed."

# ── Service user ──────────────────────────────────────────────────────────────
step "Service user '${RUN_USER}'..."
if id "${RUN_USER}" &>/dev/null; then
    info "User exists."
else
    useradd --system --no-create-home --shell /usr/sbin/nologin "${RUN_USER}"
    info "Created system user '${RUN_USER}'."
fi

# ── App files + venv ──────────────────────────────────────────────────────────
step "Syncing app files to ${APP_DIR}..."
mkdir -p "${APP_DIR}"
rsync -a --exclude venv --exclude install.sh --exclude '*.env*' \
    "${SRC_DIR}/" "${APP_DIR}/"
info "Files synced from ${SRC_DIR}."

step "Python virtual environment..."
if [ ! -f "${APP_DIR}/venv/bin/pip" ]; then
    python3 -m venv "${APP_DIR}/venv"
    info "Created venv."
fi
"${APP_DIR}/venv/bin/pip" install --quiet --upgrade pip
"${APP_DIR}/venv/bin/pip" install --quiet -r "${APP_DIR}/requirements.txt"
chown -R "${RUN_USER}:${RUN_USER}" "${APP_DIR}"
# Caddy (user caddy) serves offline/unavailable.html itself when the
# gateway or the tunnel is down, so that one page must be world-readable.
chmod 755 "${APP_DIR}" "${APP_DIR}/offline"
chmod 644 "${APP_DIR}/offline/unavailable.html"
info "Dependencies installed."

# ── Environment / secrets ─────────────────────────────────────────────────────
step "Configuration (${ENV_FILE})..."
mkdir -p "${ENV_DIR}"
if [ -f "${ENV_FILE}" ]; then
    info "gateway.env already exists — leaving it untouched."
else
    GATE_SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
    cat > "${ENV_FILE}" << EOF
# 3·2·1→Theater gateway configuration. See gateway.env.example for docs.
GATE_SECRET_KEY=${GATE_SECRET_KEY}
# MUST equal GATEWAY_SHARED_SECRET in the app server's .env — fill this in:
GATE_SHARED_SECRET=
# Every 321T server, comma-separated, preference order. The gateway and the
# generated Caddyfile both follow whichever server holds the primary role.
# After changing this list: sudo bash install.sh --rewrite-caddy
GATE_APP_INTERNAL_URLS=http://10.201.2.101:5400
GATE_SESSION_HOURS=12
GATE_COOKIE_NAME=__Host-321gate
EOF
    info "Created gateway.env with a fresh GATE_SECRET_KEY."
fi
chown "root:${RUN_USER}" "${ENV_FILE}"
chmod 640 "${ENV_FILE}"
if ! grep -q '^GATE_SHARED_SECRET=..*' "${ENV_FILE}"; then
    NEED_SECRET=1
    warn "GATE_SHARED_SECRET is empty — the gateway will refuse to start."
    warn "Set it to the app server's GATEWAY_SHARED_SECRET value:"
    warn "    sudo nano ${ENV_FILE} && sudo systemctl restart 321gateway"
else
    NEED_SECRET=0
fi

# ── systemd service ───────────────────────────────────────────────────────────
step "systemd service..."
cp "${SRC_DIR}/321gateway.service" "${SERVICE_FILE}"
systemctl daemon-reload
systemctl enable 321gateway >/dev/null 2>&1
if [ "${NEED_SECRET}" -eq 0 ]; then
    systemctl restart 321gateway
    sleep 1
    if curl -sf http://127.0.0.1:8100/__gate/healthz >/dev/null; then
        info "321gateway is running (healthz OK)."
    else
        warn "321gateway did not answer healthz — check: journalctl -u 321gateway -n 30"
    fi
else
    info "Service installed + enabled; start it after setting GATE_SHARED_SECRET."
fi

# ── Caddy (shared) ────────────────────────────────────────────────────────────
# Caddy on this VPS can serve several apps (e.g. glow.lighting next to
# dpc.321.theater). Convention: the main Caddyfile only holds global options
# and `import /etc/caddy/sites.d/*.caddy`; each app owns ONE file there. This
# section only ever writes 321T's file, adds the import line if it is missing,
# validates the WHOLE config before reloading, and puts both files back if
# Caddy rejects them. It never rewrites the main Caddyfile wholesale.
step "Caddy..."
SITES_DIR="/etc/caddy/sites.d"
OWN_SITE="${SITES_DIR}/321theater.caddy"
mkdir -p "${SITES_DIR}"
# The upstream server list is read from gateway.env — the single source of
# truth for every 321T installation. Multiple servers get a health-checked
# block that follows the app's own primary election.
UPSTREAM_URLS=$(grep -E '^GATE_APP_INTERNAL_URLS=' "${ENV_FILE}" | tail -1 | cut -d= -f2- || true)
if [ -z "${UPSTREAM_URLS}" ]; then
    UPSTREAM_URLS=$(grep -E '^GATE_APP_INTERNAL_URL=' "${ENV_FILE}" | tail -1 | cut -d= -f2- || true)
fi
[ -n "${UPSTREAM_URLS}" ] || UPSTREAM_URLS="http://10.201.2.101:5400"

CADDY_STAMP="$(date +%Y%m%d%H%M%S)"
CADDY_BAK_MAIN=""; CADDY_BAK_OWN=""
if [ -f "${CADDYFILE}" ]; then CADDY_BAK_MAIN="${CADDYFILE}.bak.${CADDY_STAMP}"; cp -p "${CADDYFILE}" "${CADDY_BAK_MAIN}"; fi
if [ -f "${OWN_SITE}" ]; then CADDY_BAK_OWN="${OWN_SITE}.bak.${CADDY_STAMP}"; cp -p "${OWN_SITE}" "${CADDY_BAK_OWN}"; fi
caddy_restore() {
    warn "Restoring the Caddy files from before this run..."
    if [ -n "${CADDY_BAK_MAIN}" ]; then cp -p "${CADDY_BAK_MAIN}" "${CADDYFILE}"; else rm -f "${CADDYFILE}"; fi
    if [ -n "${CADDY_BAK_OWN}" ]; then cp -p "${CADDY_BAK_OWN}" "${OWN_SITE}"; else rm -f "${OWN_SITE}"; fi
}

# 1. Move 321T's site block out of the main Caddyfile (the pre-shared layout),
#    word for word so hand edits survive, and make sure the main file imports
#    sites.d. Other sites and global options in the main file are left alone.
python3 - "${CADDYFILE}" "${OWN_SITE}" "${SITE}" "${SITES_DIR}" << 'PYEOF'
import os, re, sys
main, own, site, sites_dir = sys.argv[1:]
imp = f'import {sites_dir}/*.caddy'
header = (f'# Shared Caddy: each app owns one file in {sites_dir}/ (321T: 321theater.caddy).\n'
          '# Keep this import line (after the global options block, if any).\n')
text = open(main).read() if os.path.exists(main) else ''
lines = text.splitlines(keepends=True)
code = lambda l: re.sub(r'(^|\s)#.*', '', l)          # braces in comments don't count
start = next((i for i, l in enumerate(lines)
              if re.match(r'^(https?://)?' + re.escape(site) + r'(:\d+)?\s*\{\s*$', l)), None)
if start is not None:
    depth, end = 0, None
    for j in range(start, len(lines)):
        depth += code(lines[j]).count('{') - code(lines[j]).count('}')
        if depth == 0:
            end = j + 1
            break
    if end is None:
        sys.exit(f'could not find the end of the {site} block in {main}; fix it by hand')
    a = start                                         # take its leading comment lines along
    while a > 0 and lines[a - 1].lstrip().startswith('#'):
        a -= 1
    block = ''.join(lines[a:end])
    if os.path.exists(own):
        print(f'    {site} was in BOTH {main} and {own}: keeping {own}, removing it from {main}')
    else:
        open(own, 'w').write(block)
        print(f'    moved the {site} block from {main} to {own} (unchanged)')
    del lines[a:end]
    text = ''.join(lines)
    # The old template's header comment (a separate paragraph) would be left
    # behind saying "Install to /etc/caddy/Caddyfile": drop that paragraph only.
    paras = re.split(r'(\n\s*\n)', text)
    old = [i for i, p in enumerate(paras) if '3·2·1→Theater public gateway' in p
           and all(l.lstrip().startswith('#') for l in p.strip().splitlines())]
    for i in reversed(old):
        del paras[i:i + 2]
    if old:
        text = ''.join(paras)
        print(f"    dropped 321T's old header comment from {main}")
addr = re.compile(r'^([^\s#{}()][^{]*?)\s*\{\s*$')
if '/usr/share/caddy' in text and [m.group(1) for m in map(addr.match, text.splitlines()) if m] == [':80']:
    text = ''                                         # Debian's stock welcome page: nothing to keep
    print(f"    replaced Debian's default welcome-page {main}")
if not re.search(r'^\s*import\s+' + re.escape(sites_dir) + r'/\*(\.caddy)?\s*$', text, re.M):
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines) and (not lines[i].strip() or lines[i].lstrip().startswith('#')):
        i += 1
    if i < len(lines) and lines[i].strip() == '{':    # global options must stay first
        depth = 0
        for j in range(i, len(lines)):
            depth += code(lines[j]).count('{') - code(lines[j]).count('}')
            if depth == 0:
                i = j + 1
                break
    lines[i:i] = [header, imp + '\n', '\n']
    text = ''.join(lines)
    print(f'    {main} now imports {sites_dir}/*.caddy')
os.makedirs(os.path.dirname(main) or '.', exist_ok=True)
open(main, 'w').write(text)
PYEOF

# 2. 321T's own site file: generated from Caddyfile.example + gateway.env the
#    first time, regenerated only with --rewrite-caddy.
if [ -f "${OWN_SITE}" ] && [ "${REWRITE_CADDY}" -eq 0 ]; then
    info "${OWN_SITE} already serves ${SITE} — leaving it untouched."
    info "(To regenerate from GATE_APP_INTERNAL_URLS: install.sh --rewrite-caddy)"
else
    python3 - "${SRC_DIR}/Caddyfile.example" "${OWN_SITE}" "${UPSTREAM_URLS}" << 'PYEOF' \
        || { caddy_restore; error "Caddy site generation failed: nothing was reloaded and the Caddy files are back as they were."; }
import sys
src, dst, raw = sys.argv[1], sys.argv[2], sys.argv[3]
# Stripping https:// to host:port would silently send plain HTTP to what the
# operator declared a TLS upstream: refuse it instead.
bad = [u.strip() for u in raw.split(',') if u.strip().lower().startswith('https://')]
if bad:
    sys.exit('GATE_APP_INTERNAL_URLS: https upstreams are not supported here: ' + ', '.join(bad))
ups = []
for u in raw.split(','):
    u = u.strip()
    if not u:
        continue
    u = u.removeprefix('http://').split('/')[0]
    if u:
        ups.append(u)
if not ups:
    sys.exit('GATE_APP_INTERNAL_URLS has no usable server')
marker = '\t\treverse_proxy 10.201.2.101:5400\n'
text = open(src).read()
assert marker in text, 'upstream marker line missing from Caddyfile.example'
if len(ups) > 1:
    block = ('\t\treverse_proxy ' + ' '.join(ups) + ' {\n'
             '\t\t\tlb_policy first\n'
             '\t\t\thealth_uri /internal/cluster/primary\n'
             '\t\t\thealth_interval 5s\n'
             '\t\t\thealth_timeout 3s\n'
             '\t\t}\n')
else:
    block = '\t\treverse_proxy ' + ups[0] + '\n'
open(dst, 'w').write(text.replace(marker, block))
print(f'    upstreams: {" ".join(ups)}')
PYEOF
    info "Wrote ${OWN_SITE} for ${SITE} (upstreams from gateway.env)."
fi

# 3. Validate everything (every app's site), then reload. Never reload a
#    config Caddy rejects, and never leave one on disk.
if CADDY_OUT=$(caddy validate --config "${CADDYFILE}" --adapter caddyfile 2>&1); then
    systemctl enable caddy >/dev/null 2>&1 || true
    systemctl reload caddy 2>/dev/null || systemctl restart caddy
    info "Caddy reloaded. (Certificate issuance needs DNS for ${SITE} → this VPS and port 80/443 open.)"
    rm -f "${CADDY_BAK_MAIN}" "${CADDY_BAK_OWN}"          # only kept when something went wrong
else
    echo "${CADDY_OUT}" | tail -5 >&2
    caddy_restore
    warn "Caddy rejected the config: nothing was reloaded and the files are back as they were"
    warn "(copies kept: ${CADDY_BAK_MAIN:-none} ${CADDY_BAK_OWN:-})."
fi

# ── firewalld ─────────────────────────────────────────────────────────────────
step "Firewall (firewalld)..."
if command -v firewall-cmd &>/dev/null && firewall-cmd --state &>/dev/null; then
    firewall-cmd --permanent --add-service=http  >/dev/null
    firewall-cmd --permanent --add-service=https >/dev/null
    firewall-cmd --reload >/dev/null
    info "http + https allowed (no WireGuard rule needed — this VPS dials out)."
else
    warn "firewalld not running — open ports 80 and 443 with your firewall of choice."
fi

# ── fail2ban ──────────────────────────────────────────────────────────────────
step "fail2ban jail for OTP guessing..."
if command -v fail2ban-client &>/dev/null; then
    # Anchored to the start of OUR line: the same journal holds the access log,
    # and a visitor must not be able to write a ban for another address into it.
    cat > /etc/fail2ban/filter.d/321gateway.conf << 'EOF'
[INCLUDES]
before = common.conf

[Definition]
_daemon = 321gateway
failregex = ^%(__prefix_line)sGATE_OTP_FAIL ip=<HOST>(?:\s|$)
journalmatch = _SYSTEMD_UNIT=321gateway.service
EOF
    cat > /etc/fail2ban/jail.d/321gateway.conf << 'EOF'
[321gateway]
enabled  = true
backend  = systemd
filter   = 321gateway
banaction = firewallcmd-rich-rules
maxretry = 10
findtime = 600
bantime  = 3600
EOF
    systemctl restart fail2ban
    info "Jail active: 10 failed codes / 10 min → 1 h ban (via firewalld rich rules)."
else
    warn "fail2ban not installed — skipping jail."
fi

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo -e "${CYAN}══════════════════════ Done ══════════════════════${NC}"
if [ "${NEED_SECRET}" -eq 1 ]; then
    echo -e "${YELLOW}NEXT STEP:${NC} set GATE_SHARED_SECRET in ${ENV_FILE}"
    echo "  (must equal GATEWAY_SHARED_SECRET on the app server), then:"
    echo "      sudo systemctl restart 321gateway"
fi
echo "Checks:"
echo "  systemctl status 321gateway caddy"
echo "  curl -s http://127.0.0.1:8100/__gate/healthz     # {\"ok\": true}"
echo "  curl -s https://${SITE}/robots.txt               # once DNS is live"
echo "Update later: git pull in the checkout, then re-run this script."
