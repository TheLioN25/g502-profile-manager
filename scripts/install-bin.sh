#!/usr/bin/env bash
# Script to install user executables 'g502' and 'g502-gui' into ~/.local/bin
set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${HOME}/.local/bin"

mkdir -p "${BIN_DIR}"

# 1. Create launcher script for CLI (g502)
cat << 'EOF_INNER' > "${BIN_DIR}/g502"
#!/usr/bin/env bash
REPO_ROOT_RESOLVED="@REPO_ROOT@"
exec python3 "${REPO_ROOT_RESOLVED}/src/cli.py" "$@"
EOF_INNER
sed -i "s|@REPO_ROOT@|${REPO_ROOT}|g" "${BIN_DIR}/g502"
chmod +x "${BIN_DIR}/g502"
echo "• CLI executable installed at: ${BIN_DIR}/g502"

# 2. Create launcher script for GUI (g502-gui)
cat << 'EOF_INNER' > "${BIN_DIR}/g502-gui"
#!/usr/bin/env bash
REPO_ROOT_RESOLVED="@REPO_ROOT@"
exec python3 "${REPO_ROOT_RESOLVED}/src/gui/app.py" "$@"
EOF_INNER
sed -i "s|@REPO_ROOT@|${REPO_ROOT}|g" "${BIN_DIR}/g502-gui"
chmod +x "${BIN_DIR}/g502-gui"
echo "• GUI executable installed at: ${BIN_DIR}/g502-gui"

# 3. Automatic regional language detection on first install
if [ ! -f "${HOME}/.config/g502-preferences.json" ]; then
    echo ""
    "${REPO_ROOT}/scripts/detect-locale.sh" --apply
fi

echo ""
echo "✓ Binaries installed successfully!"
echo "  You can now run directly from any terminal:"
echo "  - g502 --help"
echo "  - g502 list"
echo "  - g502 export"
echo "  - g502-gui"
