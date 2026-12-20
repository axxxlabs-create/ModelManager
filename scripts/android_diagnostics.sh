#!/data/data/com.termux/files/usr/bin/bash
set -u
printf '%s\n' '=== ImageSpider Android diagnostics ==='
printf 'Date: '; date
printf 'Termux prefix: %s\n' "${PREFIX:-unknown}"
printf 'Architecture: '; uname -m
printf 'Kernel: '; uname -sr
printf '\nDisk:\n'; df -h "$HOME" 2>/dev/null || true
printf '\nMemory:\n'; grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree' /proc/meminfo 2>/dev/null || true
printf '\nPython:\n'; python --version 2>&1 || true
printf '\nEnvironments:\n'; for v in .venv .venv2; do [ ! -x "$v/bin/python" ] || "$v/bin/python" --version; done
printf '\nImageSpider processes:\n'; ps -A 2>/dev/null | grep -E '[i]magespider|[g]unicorn|[f]lask' || true
printf '\nSQLite:\n'; command -v sqlite3 || true
printf '\nVulkan / upscaler:\n'; command -v realesrgan-ncnn-vulkan || true
