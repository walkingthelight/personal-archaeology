#!/usr/bin/env bash
# setup_env.sh — Create or update the shared Python virtual environment.
#
# Usage:
#   ./setup_env.sh          # create venv if missing, then install/upgrade all deps
#   ./setup_env.sh --fresh  # delete and recreate the venv from scratch

set -euo pipefail

VENV_DIR="/Users/carlosdeleon/_Python Working Folder/.venv"
REQUIREMENTS="/Users/carlosdeleon/_Python Working Folder/requirements.txt"

# --fresh flag: nuke and recreate
if [[ "${1:-}" == "--fresh" ]]; then
    echo "Removing existing venv at $VENV_DIR ..."
    rm -rf "$VENV_DIR"
fi

# Create venv if it doesn't exist
if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating virtual environment at $VENV_DIR ..."
    python3 -m venv "$VENV_DIR"
    echo "Virtual environment created."
else
    echo "Virtual environment already exists at $VENV_DIR."
fi

# Activate and upgrade pip
echo ""
echo "Upgrading pip ..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip

# Install / upgrade all requirements
echo "Installing/upgrading packages from requirements.txt ..."
"$VENV_DIR/bin/pip" install --upgrade -r "$REQUIREMENTS"

echo ""
echo "Done. To activate manually:"
echo "  source \"$VENV_DIR/bin/activate\""
echo ""
echo "To run a script directly without activating:"
echo "  \"$VENV_DIR/bin/python\" Scripts/your_script.py"
