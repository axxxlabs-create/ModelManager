#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
rm -f "$HOME/.termux/boot/10-imagespider"
echo "Removed ImageSpider's Termux:Boot launcher. Application files and ~/.imagespider data were preserved."
