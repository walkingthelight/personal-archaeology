#!/usr/bin/env bash
# Project: Environment
# setup_env.sh — create or update the repo's Python virtual environment (./.venv, gitignored).
#
# Usage (from anywhere):
#   _shell scripts/setup_env.sh            # create .venv if missing, install/upgrade requirements.txt
#   _shell scripts/setup_env.sh --all      # also install requirements-optional.txt (photos, torch, python-docx)
#   _shell scripts/setup_env.sh --fresh    # delete and recreate .venv first (combine with --all if wanted)
#
# Needs: python3 (3.14, python.org build) on PATH. External programs and services (ffprobe, Ollama, Audiveris, ...)
# are not pip packages — see "Environment" in README.md.
# Status: active

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$REPO_DIR/.venv"
INSTALL_OPTIONAL=0
FRESH=0

for arg in "$@"; do
    case "$arg" in
        --all) INSTALL_OPTIONAL=1 ;;
        --fresh) FRESH=1 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [[ "$FRESH" == 1 ]]; then
    echo "Removing existing venv at $VENV_DIR ..."
    rm -rf "$VENV_DIR"
fi

if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment at $VENV_DIR ..."
    python3 -m venv "$VENV_DIR"
else
    echo "Virtual environment already exists at $VENV_DIR."
fi

echo ""
echo "Upgrading pip ..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip

echo "Installing/upgrading packages from requirements.txt ..."
"$VENV_DIR/bin/pip" install --upgrade -r "$REPO_DIR/requirements.txt"

if [[ "$INSTALL_OPTIONAL" == 1 ]]; then
    echo "Installing optional packages from requirements-optional.txt ..."
    "$VENV_DIR/bin/pip" install --upgrade -r "$REPO_DIR/requirements-optional.txt"
fi

echo ""
echo "Done. Activate with:   source \"$VENV_DIR/bin/activate\""
echo "Or run a script directly:   \"$VENV_DIR/bin/python\" \"$REPO_DIR/py scripts/<script>.py\""
echo "Check it with:   \"$VENV_DIR/bin/python\" -m unittest discover -s \"$REPO_DIR/tests\""
