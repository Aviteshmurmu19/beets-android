#!/usr/bin/env bash
# Headless Colab setup: lightweight CLI/lint/test tools only (see AGENTS.md).
# Never installs JDK, Android SDK/NDK, or Gradle here.
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
# Drive FUSE rejects uv temp-file renames; keep caches/venv off the Drive mount.
export UV_CACHE_DIR="${UV_CACHE_DIR:-/tmp/opencode/uv-cache}"
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-/tmp/opencode/beets-android-venv}"

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

SUDO=""
if [[ "$(id -u)" -ne 0 ]] && command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
fi

install_apt_packages() {
    local packages=("$@")
    if [[ "${#packages[@]}" -eq 0 ]]; then
        return 0
    fi
    if [[ -n "$SUDO" ]]; then
        "$SUDO" apt-get update -qq
        "$SUDO" apt-get install -y --no-install-recommends "${packages[@]}"
    elif command -v apt-get >/dev/null 2>&1; then
        apt-get update -qq
        apt-get install -y --no-install-recommends "${packages[@]}"
    else
        echo "Warning: apt-get unavailable; cannot install: ${packages[*]}" >&2
    fi
}

apt_packages=()
command -v gh >/dev/null 2>&1 || apt_packages+=(gh)
command -v shellcheck >/dev/null 2>&1 || apt_packages+=(shellcheck)
command -v yamllint >/dev/null 2>&1 || apt_packages+=(yamllint)
if [[ "${#apt_packages[@]}" -gt 0 ]]; then
    echo "Installing apt packages: ${apt_packages[*]}"
    install_apt_packages "${apt_packages[@]}"
fi

if ! command -v actionlint >/dev/null 2>&1; then
    echo "Installing actionlint 1.7.12..."
    actionlint_dir="$(mktemp -d)"
    curl -sSfL "https://raw.githubusercontent.com/rhysd/actionlint/main/scripts/download-actionlint.bash" \
        -o "$actionlint_dir/download-actionlint.bash"
    bash "$actionlint_dir/download-actionlint.bash" 1.7.12 "$actionlint_dir"
    mkdir -p "$HOME/.local/bin"
    install -m 0755 "$actionlint_dir/actionlint" "$HOME/.local/bin/actionlint"
    rm -rf "$actionlint_dir"
fi

echo "Syncing Python project (uv sync --extra dev)..."
uv sync --extra dev

# Boolean-only secret check: never print the token value.
if [[ -z "${GH_TOKEN:-}" ]]; then
    echo "Warning: GH_TOKEN is not set; GitHub CLI commands will be unauthenticated." >&2
else
    echo "GH_TOKEN is set."
fi

echo "Bootstrap complete."
uv --version
uv run ruff --version
