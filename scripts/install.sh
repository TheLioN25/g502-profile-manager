#!/usr/bin/env bash
# One-step installer for a cloned copy: checks the requirements, installs the
# g502 and g502-gui commands and the menu entry, optionally installs the
# background service, and checks that libratbag sees the mouse.
# It never installs system packages: it only says which ones are missing.
set -e

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"

# Same package lists as "System requirements" in README.md and README.es.md
APT_CMD="sudo apt install libratbag-tools ratbagd python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo"
PACMAN_CMD="sudo pacman -S libratbag python-gobject gtk4 libadwaita python-cairo"
DNF_CMD="sudo dnf install libratbag-ratbagd python3-gobject gtk4 libadwaita python3-cairo"

print_dependency_hint() {
    local id=""
    if [ -r /etc/os-release ]; then
        id="$(. /etc/os-release && echo "${ID} ${ID_LIKE}")"
    fi
    echo "Install the dependencies for your distribution, then run this script again:"
    case "${id}" in
        *debian*|*ubuntu*) echo "  ${APT_CMD}" ;;
        *arch*) echo "  ${PACMAN_CMD}" ;;
        *fedora*) echo "  ${DNF_CMD}" ;;
        *)
            echo "  Debian, Ubuntu: ${APT_CMD}"
            echo "  Arch, Manjaro:  ${PACMAN_CMD}"
            echo "  Fedora:         ${DNF_CMD}" ;;
    esac
}

# 1. Requirements
missing=""
command -v ratbagctl >/dev/null 2>&1 || missing="${missing} ratbagctl (libratbag)"
if ! python3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >/dev/null 2>&1; then
    missing="${missing} python3 (3.10+)"
elif ! python3 -c "import gi, cairo; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1'); from gi.repository import Gtk, Adw" >/dev/null 2>&1; then
    missing="${missing} GTK4/Libadwaita/PyGObject/pycairo"
fi
if [ -n "${missing}" ]; then
    echo "✗ Missing:${missing}"
    print_dependency_hint
    exit 1
fi
echo "✓ Requirements found."
echo ""

# 2. Commands and menu entry
"${SCRIPTS_DIR}/install-bin.sh"
echo ""
"${SCRIPTS_DIR}/install-desktop.sh"
echo ""

# 3. Optional background service
answer="n"
if [ -t 0 ]; then
    read -r -p "Switch profiles automatically in the background (systemd user service)? [y/N] " answer || answer="n"
fi
case "${answer}" in
    [yY]*) "${SCRIPTS_DIR}/install-service.sh" ;;
    *) echo "Background service skipped. Install it later with ./scripts/install-service.sh" ;;
esac
echo ""

# 4. PATH and mouse checks
case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *)
        echo "! ${BIN_DIR} is not in your PATH, so the g502 and g502-gui commands won't be found."
        echo "  Add this line to your shell profile (~/.bashrc, ~/.zshrc...) and open a new terminal:"
        echo "    export PATH=\"\$HOME/.local/bin:\$PATH\""
        echo ""
        ;;
esac

# ratbagctl exits with 0 and prints errors on stdout ("Unable to connect to
# ratbagd: ..."), so keep only device lines such as "warbling-mara:  Logitech ..."
devices="$(ratbagctl list 2>/dev/null | grep -E '^[^[:space:]:]+:' | grep -Ev '^(Error|Warning|Unable)' || true)"
if [ -n "${devices}" ]; then
    echo "✓ Mouse found:"
    echo "${devices}"
else
    echo "! ratbagctl doesn't list any mouse. Check that it is connected."
    echo "  If it still doesn't show up, start the mouse service and try again:"
    echo "    sudo systemctl enable --now ratbagd"
fi
