#!/bin/sh
# Quartz Calibrator for Mac and Linux (and the Steam Deck in Desktop Mode). Double-click to start.
# The first time, it sets itself up inside this folder: nothing is installed anywhere else, and
# deleting the folder removes all of it.

cd "$(dirname "$0")" || exit 1
HERE="$PWD"
export UV_INSTALL_DIR="$HERE/.tools" UV_NO_MODIFY_PATH=1
export UV_PYTHON_INSTALL_DIR="$HERE/.tools/python" UV_CACHE_DIR="$HERE/.tools/cache"

find_uv() {
  for c in "$HERE/.tools/uv" "$HERE/.tools/bin/uv"; do
    if [ -x "$c" ]; then echo "$c"; return; fi
  done
}

UV=$(find_uv)
if [ -z "$UV" ]; then
  echo "Setting up Quartz Calibrator. This happens once and takes a few minutes."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    wget -qO- https://astral.sh/uv/install.sh | sh
  fi
  UV=$(find_uv)
fi
if [ -z "$UV" ]; then
  echo "Couldn't download the setup tool. Check the internet connection and try again."
  exit 1
fi

# Installs the first time, and again whenever the list of parts changes.
if [ ! -x "$HERE/.venv/bin/python" ] || ! cmp -s "$HERE/requirements.txt" "$HERE/.venv/requirements.installed"; then
  echo "Getting Python and Calibrator's parts..."
  "$UV" venv --quiet --allow-existing --python "${CALIBRATOR_PYTHON:-3.12}" "$HERE/.venv" || exit 1
  "$UV" pip install --quiet --python "$HERE/.venv/bin/python" -r "$HERE/requirements.txt" || exit 1
  cp "$HERE/requirements.txt" "$HERE/.venv/requirements.installed"
fi

exec "$HERE/.venv/bin/python" -m calibrator.app "$@"
