#!/usr/bin/env bash
# Setup script for the AI tools listed in docs/ai-tools-setup.md.
#
# What it does:
#   1. Installs system tools (ffmpeg) and official CLIs (npm / uv).
#   2. Installs official Claude Code skills into THIS project's .claude/skills.
#
# What it does NOT do:
#   - No logins, no API keys, no tokens. Those are steps for the user.
#   - No publishing, no sending of email or posts, no paid sign-ups.
#   - It does not edit index.html or any site content.
#
# Safety note: skills run with the agent's full permissions. Review the code
# of each skill (SKILL.md and scripts/) before relying on it.
#
# Safe to run repeatedly.

set -u
cd "$(dirname "$0")/.." || exit 1

log() { printf '\n== %s\n' "$*"; }
warn() { printf '!! %s\n' "$*" >&2; }

log "System tools"
if ! command -v ffmpeg >/dev/null 2>&1; then
  (apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg) \
    || warn "ffmpeg install failed"
fi
command -v ffmpeg >/dev/null 2>&1 && echo "ffmpeg: ok"

log "Official CLIs (npm)"
for pkg in vercel @openai/codex @google/gemini-cli hyperframes; do
  npm i -g "$pkg" >/dev/null 2>&1 && echo "npm: $pkg ok" || warn "npm install failed: $pkg"
done

log "Graphify (PyPI package graphifyy, via uv)"
if command -v uv >/dev/null 2>&1; then
  uv tool install graphifyy >/dev/null 2>&1 && echo "graphify: ok" || warn "graphify install failed"
else
  warn "uv not found; skipping graphify"
fi

log "Official skills into .claude/skills of this project"
# Source repositories are the ones named in docs/ai-tools-setup.md.
SKILLS=(
  "https://github.com/pbakaus/impeccable --skill impeccable"
  "https://github.com/Leonxlnx/taste-skill"
  "https://github.com/emilkowalski/skills --skill emil-design-eng"
  "https://github.com/mvanhorn/last30days-skill --skill last30days"
  "https://github.com/blader/humanizer"
  "https://github.com/JuliusBrussee/caveman"
  "https://github.com/vercel-labs/skills --skill find-skills"
  "https://github.com/nextlevelbuilder/ui-ux-pro-max-skill --skill ui-ux-pro-max"
)
for spec in "${SKILLS[@]}"; do
  # shellcheck disable=SC2086
  npx -y skills add $spec -a claude-code -y >/dev/null 2>&1 \
    && echo "skill: $spec ok" || warn "skill install failed: $spec"
done

log "Done"
echo "Next: follow the user steps in docs/ai-tools-setup.md (logins and keys)."
