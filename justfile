uv := `if [ -x .tools/uv/uv ]; then echo ./.tools/uv/uv; else echo uv; fi`

# Show the available commands.
default:
    @just --list

# Install the pinned Python runtime and locked dependencies.
setup:
    @sh setup.sh

# Start the dashboard at http://127.0.0.1:4173.
ui:
    @exec "{{uv}}" run --locked --directory app app --server.address 127.0.0.1 --server.port 4173

# Start the API at http://127.0.0.1:8000/docs.
api:
    @exec "{{uv}}" run --locked --directory backend fastapi dev
