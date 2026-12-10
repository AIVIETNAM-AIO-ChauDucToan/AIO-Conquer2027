#!/bin/sh
set -eu
cd "$(dirname "$0")"

version=$(cat .uv-version)
local_uv="$PWD/.tools/uv/uv"
if [ -x "$local_uv" ]; then
    uv_bin=$local_uv
else
    uv_bin=uv
fi
case "$("$uv_bin" --version 2>/dev/null || true) " in
    "uv $version "*) ;;
    *)
        echo "Installing uv $version for this project..."
        installer=$(mktemp)
        trap 'rm -f "$installer"' EXIT
        curl -fsSL "https://astral.sh/uv/$version/install.sh" -o "$installer"
        UV_UNMANAGED_INSTALL="$PWD/.tools/uv" sh "$installer"
        uv_bin=$local_uv
        ;;
esac

for project in ai backend app; do
    echo "Setting up $project..."
    "$uv_bin" sync --locked --directory "$project"
done
echo "Setup complete. Run just ui to open the dashboard."
