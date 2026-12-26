#!/usr/bin/env bash
# Reproducible setup for the AINA AI development infrastructure.
# Idempotent: safe to re-run. Installs only what is missing; never deletes user data.
# Requires: claude (Claude Code CLI), node/npm, network access to github.com, dl.google.com, registry.npmjs.org.
# Secrets are NOT set here. Stitch API key and Google/XMemo sign-in are manual steps (see report).
set -u

log() { printf '[setup-ai-infra] %s\n' "$*"; }
ok_or_warn() { if "$@"; then log "OK: $*"; else log "WARN (failed): $*"; fi; }

# 1. Backup user configuration before changes
BK="$HOME/backup-ai-infra-$(date +%s)"
mkdir -p "$BK"
cp -a "$HOME/.claude.json" "$BK/" 2>/dev/null || true
cp -a "$HOME/.claude/settings.json" "$BK/" 2>/dev/null || true
log "backup: $BK"

# 2. Claude Code plugins (marketplaces are added once; re-adding is harmless)
ok_or_warn claude plugin marketplace add google/elephant-goldfish-model
ok_or_warn claude plugin install egm@egm
ok_or_warn claude plugin marketplace add addyosmani/agent-skills
ok_or_warn claude plugin install agent-skills@addy-agent-skills

# 3. Stitch Skills (global, Claude Code). Uses the open skills CLI, as in the upstream README.
ok_or_warn npx -y skills add google-labs-code/stitch-skills --skill '*' -a claude-code -g -y

# 4. Official Google Workspace CLI (gwscli) and its skills.
#    Do NOT install community packages named gws / gws-cli.
ok_or_warn npm install -g @googleworkspace/gwscli
mkdir -p "$HOME/.claude/skills"
ok_or_warn gwscli skills install --dir "$HOME/.claude/skills"

# 5. XMemo MCP: the plugin is installed from the synced claude.ai plugin set.
#    Its endpoint needs https://xmemo.dev allowed in the environment, then OAuth via /mcp in Claude Code.
if curl -s -m 15 -o /dev/null -w '%{http_code}' -X POST https://xmemo.dev/mcp | grep -qE '^(200|400|401)$'; then
  log "OK: xmemo.dev reachable (sign-in via /mcp still required if 401)"
else
  log "WARN: xmemo.dev unreachable: add xmemo.dev to the environment's allowed hosts"
fi

# 6. Verification (no secrets printed)
claude plugin list 2>/dev/null | grep -E 'egm@egm|agent-skills@addy-agent-skills' || log "WARN: plugins not listed"
gwscli version 2>/dev/null | head -1 || log "WARN: gwscli missing"
ls "$HOME/.claude/skills" | grep -c -E '^stitch-|^design-md$|^taste-design$|^enhance-prompt$' | sed 's/^/[setup-ai-infra] stitch skill dirs: /'
log "done. Manual steps remaining: Stitch API key (Network secrets), Google sign-in (gwscli auth login or claude.ai Google connectors), XMemo /mcp sign-in."
