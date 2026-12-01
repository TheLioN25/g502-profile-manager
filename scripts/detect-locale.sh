#!/usr/bin/env bash
# ==============================================================================
# detect-locale.sh — Automatic Region/Language Detection for G502 Profile Manager
# ==============================================================================
# Analyzes the OS locale settings and configures the initial language
# ('es' or 'en') in ~/.config/g502-preferences.json.
# ==============================================================================

set -e

CONFIG_FILE="${HOME}/.config/g502-preferences.json"
MODE="auto"
TARGET_LANG=""

# Terminal output colors
GREEN="\033[1;32m"
CYAN="\033[1;36m"
YELLOW="\033[1;33m"
BLUE="\033[1;34m"
BOLD="\033[1m"
RESET="\033[0m"

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --check)
            MODE="check"
            shift
            ;;
        --apply)
            MODE="apply"
            shift
            ;;
        --interactive|-i)
            MODE="interactive"
            shift
            ;;
        --set)
            MODE="set"
            TARGET_LANG="$2"
            shift 2
            ;;
        --help|-h)
            echo "Usage: $0 [OPTION]"
            echo ""
            echo "Options:"
            echo "  --check          Inspect and display the detected region and language without modifying files."
            echo "  --apply          Automatically apply the detected language to the configuration."
            echo "  --interactive    Show an interactive terminal menu to choose the language."
            echo "  --set <es|en>    Directly set the specified language."
            echo "  --help, -h       Show this help message."
            echo ""
            exit 0
            ;;
        *)
            echo "Unknown option: $1 (use --help to see available options)"
            exit 1
            ;;
    esac
done

# 1. Detect system environment variables
SYS_LOCALE="${LC_ALL:-${LC_MESSAGES:-${LANG:-${LANGUAGE:-unknown}}}}"
SYS_LOCALE_CLEAN="$(echo "${SYS_LOCALE}" | tr '[:upper:]' '[:lower:]')"

DETECTED_LANG="en"
REGION_DESC="International / Non-Spanish (English)"

if [[ "${SYS_LOCALE_CLEAN}" == es* ]]; then
    DETECTED_LANG="es"
    REGION_DESC="Spanish-speaking Community (Español)"
fi

# 2. Read current preference if it exists
CURRENT_PREF="none (first run)"
if [[ -f "${CONFIG_FILE}" ]]; then
    CURRENT_PREF="$(python3 -c "
import json
try:
    with open('${CONFIG_FILE}', 'r') as f:
        print(json.load(f).get('language', 'unknown'))
except Exception:
    print('read_error')
" 2>/dev/null || echo "unknown")"
fi

# 3. Display diagnostic summary
echo -e "${BOLD}======================================================${RESET}"
echo -e "${CYAN}🖱️  G502 Profile Manager — Regional Language Detection${RESET}"
echo -e "${BOLD}======================================================${RESET}"
echo -e "• System variable (\$LANG / \$LC_*): ${BOLD}${SYS_LOCALE}${RESET}"
echo -e "• Detected region / profile:       ${BOLD}${REGION_DESC}${RESET}"
echo -e "• Suggested app language:          ${GREEN}${DETECTED_LANG}${RESET}"
echo -e "• Current preference on disk:      ${YELLOW}${CURRENT_PREF}${RESET}"
echo -e "${BOLD}------------------------------------------------------${RESET}"

# Atomically persist preference to JSON
save_preference() {
    local lang_to_save="$1"
    python3 -c "
import json, os
from pathlib import Path

pref_file = Path('${CONFIG_FILE}').expanduser()
pref_file.parent.mkdir(parents=True, exist_ok=True)

data = {}
if pref_file.exists():
    try:
        with open(pref_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        data = {}

data['language'] = '${lang_to_save}'

tmp_file = pref_file.with_suffix(f'.tmp.{os.getpid()}')
with open(tmp_file, 'w', encoding='utf-8') as f:
    json.dump(data, f, indent=4, ensure_ascii=False)
tmp_file.replace(pref_file)
"
    echo -e "${GREEN}✓ Preference saved successfully:${RESET} language = '${lang_to_save}' in ${CONFIG_FILE}"
}

# 4. Process according to mode
case "${MODE}" in
    check)
        echo "Diagnostic mode: No changes were applied."
        ;;
    set)
        if [[ "${TARGET_LANG}" != "es" && "${TARGET_LANG}" != "en" ]]; then
            echo "Error: Invalid language '${TARGET_LANG}'. Use 'es' or 'en'."
            exit 1
        fi
        save_preference "${TARGET_LANG}"
        ;;
    interactive)
        echo -e "${BOLD}Select the interface language:${RESET}"
        echo "  1) 🇪🇸 Español (Spanish)"
        echo "  2) 🇺🇸 English (English)"
        read -r -p "Option [1-2, Enter for auto (${DETECTED_LANG})]: " choice
        case "${choice}" in
            1) save_preference "es" ;;
            2) save_preference "en" ;;
            *) save_preference "${DETECTED_LANG}" ;;
        esac
        ;;
    auto|apply)
        save_preference "${DETECTED_LANG}"
        ;;
esac

echo ""
