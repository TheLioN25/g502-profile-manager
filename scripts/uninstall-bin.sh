#!/usr/bin/env bash
# Script to uninstall 'g502' and 'g502-gui' executables from ~/.local/bin
set -e

BIN_DIR="${HOME}/.local/bin"

removed=0
if [ -f "${BIN_DIR}/g502" ]; then
    rm -f "${BIN_DIR}/g502"
    echo "• Removed: ${BIN_DIR}/g502"
    removed=1
fi

if [ -f "${BIN_DIR}/g502-gui" ]; then
    rm -f "${BIN_DIR}/g502-gui"
    echo "• Removed: ${BIN_DIR}/g502-gui"
    removed=1
fi

if [ "$removed" -eq 1 ]; then
    echo ""
    echo "✓ 'g502' and 'g502-gui' executables successfully uninstalled from ~/.local/bin."
else
    echo "No installed binaries found in ~/.local/bin."
fi
