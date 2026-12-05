# Streamlit demo

`src/app/streamlit_app.py` contains the AIO feedback dashboard UI and sample data. The demo does not call the API or connect to PostgreSQL yet.

## Run

From the repository root, install [uv](https://docs.astral.sh/uv/) and run:

```sh
uv sync --directory app
uv run --directory app app --server.address 127.0.0.1 --server.port 4173
```

Then open <http://127.0.0.1:4173/>. The root `run-local.bat` does these steps for Windows.
