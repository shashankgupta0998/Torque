#!/bin/bash
# Install the nightly chain as a launchd job (replaces the older QA-only job com.torqe.qa).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; WEB="$(cd "$HERE/../.." && pwd)"
DST="$HOME/Library/LaunchAgents/com.torqe.nightly.plist"
sed -e "s#__WEB_TORQUE__#$WEB#g" -e "s#__HOME__#$HOME#g" "$HERE/com.torqe.nightly.plist" > "$DST"
plutil -lint "$DST" >/dev/null
launchctl bootout "gui/$(id -u)/com.torqe.qa" 2>/dev/null && mv "$HOME/Library/LaunchAgents/com.torqe.qa.plist" "$HOME/Library/LaunchAgents/com.torqe.qa.plist.disabled" && echo "old com.torqe.qa job removed"
launchctl bootout "gui/$(id -u)/com.torqe.nightly" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$DST"
echo "installed com.torqe.nightly (03:00 daily) → $DST"
