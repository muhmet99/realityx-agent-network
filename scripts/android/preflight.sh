#!/data/data/com.termux/files/usr/bin/bash
# Read-only REALITYX Android host preflight. Run with:
# bash scripts/android/preflight.sh
set -u

section() { printf '\n===== %s =====\n' "$1"; }

section "Android"
for key in ro.product.manufacturer ro.product.model ro.build.version.release ro.build.version.sdk ro.product.cpu.abi ro.product.cpu.abilist; do
  printf '%s: ' "$key"
  getprop "$key" 2>/dev/null || true
done

section "Kernel and architecture"
uname -a 2>/dev/null || true
printf 'Termux prefix: %s\n' "${PREFIX:-unknown}"
printf 'Shell: %s\n' "$SHELL"

section "Memory"
grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo 2>/dev/null || true

section "Storage"
df -h "$HOME" 2>/dev/null || true
df -h /data 2>/dev/null || true

section "Termux packages"
if command -v pkg >/dev/null 2>&1; then
  pkg list-installed 2>/dev/null | grep -Ei '^(termux-tools|proot|proot-distro|nodejs|nodejs-lts|python|git|termux-services|termux-api)' || true
else
  echo "pkg command not found: this script must be run inside Termux."
fi

section "Network"
if command -v curl >/dev/null 2>&1; then
  curl -Is --max-time 5 https://github.com 2>/dev/null | head -n 1 || true
else
  echo "curl not installed"
fi

section "Manual checks"
echo "1. Confirm Termux and Termux:Boot came from the same trusted signing source."
echo "2. Exempt Termux from battery optimization if Android settings allow it."
echo "3. Record free internal storage and whether the phone can remain on power/Wi-Fi."
echo "4. This script is read-only; it does not install packages or change settings."
