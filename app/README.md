# Streamlit demo

The dashboard, CSV imports and learner feedback use FastAPI. The Streamlit server holds the API tokens and uses an opaque HttpOnly cookie to restore the browser session for fifteen minutes. Use one Streamlit process for the demo. Restarting it requires users to sign in again. The "Ghi nhớ đăng nhập" checkbox controls whether the cookie persists after the browser closes within that fifteen-minute window.

## Run

From the repository root, complete the [team setup](../README.md#setup) and run:

```sh
just run
```

Then open <http://127.0.0.1:4173/>. To run just the UI against an already running API:

```sh
API_BASE_URL=http://127.0.0.1:8000 just ui
```

Both recipes use the app's Streamlit launcher, which serves the dashboard and cookie exchange from the same origin. For another port, use `uv run --locked --directory app app --server.address 127.0.0.1 --server.port 4174`.

Run the UI suite with `just test-ui`.
