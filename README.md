# Structure

AIO-Conquer2027 is a demo project for a model built from scratch with NumPy. The planned flow is Streamlit → FastAPI → NumPy model, with FastAPI writing logs to PostgreSQL.

| Directory | Purpose |
| --- | --- |
| [`app/`](app/README.md) | Streamlit demo and HTTP client |
| [`backend/`](backend/README.md) | FastAPI service and routes |
| [`ai/`](ai/README.md) | NumPy model package |
| [`db/`](db/README.md) | PostgreSQL schema |
| [`notebooks/`](notebooks/README.md) | Experiments and exploration |

# Setup

Install [just](https://just.systems/man/en/packages.html) once. On macOS with Homebrew, run `brew install just`. On Linux, use the install instructions for your distribution. On Windows, use [Ubuntu in WSL](https://learn.microsoft.com/windows/wsl/install) and install the Linux version of `just` inside Ubuntu. Run the commands below in that same terminal.

Start Docker and put the approved `train.csv`, `validation.csv`, and `test.csv`
in `dataset/raw_split`. The CSVs are supplied separately from the repository.
For another location, set `DEMO_DATASET_DIR` to the absolute path in your
shell or your local `.env`.

Run `just run` from the project folder. The command builds the Docker images,
starts PostgreSQL, applies migrations, loads the historical feedback, and starts
FastAPI and Streamlit, each in its own container. Open
<http://127.0.0.1:4173/> for the dashboard or <http://127.0.0.1:8000/docs>
for the API docs. Keep the terminal open and press Ctrl+C to stop the containers.
Set `API_PORT` or `UI_PORT` in `.env` to publish them on other ports. For
hot-reload development without containers, use `just api` and `just ui`.

The first run needs OpenSSL and an internet connection. If `.env` is absent,
`just run` creates it with private database and demo member passwords. Sign in as
`admin@example.com` with `admin1234`, or `user@example.com` with `user1234`.
Share [`.env.example`](.env.example)
for configuration. See the [database setup guide](db/README.md#setup) for manual
configuration.

| Command | When to use it |
| --- | --- |
| `just` | List available commands |
| `just setup` | Set up a new checkout or install dependency changes after pulling |
| `just run` | Build and start PostgreSQL, migrations, the feedback seed, FastAPI, and Streamlit in Docker |
| `just ui` | Start the Streamlit dashboard only |
| `just api` | Start FastAPI only |
| `just db` / `just db-down` | Start local PostgreSQL, or stop all Docker services |
| `just migrate` / `just migrate-status` | Apply pending Alembic migrations or check the current revision |
| `just seed` | Start PostgreSQL, apply migrations, and [load historical feedback](backend/README.md#demo-feedback-seed) |
| `just test` / `just lint` / `just format` | Run backend tests, lint checks, or formatting |
| `just test-ui` | Run the Streamlit test suite, or use `just test-ui -p 'test_login.py'` for login tests only |

Recipes load the root `.env` automatically; existing shell variables take precedence. Setup uses the uv version in `.uv-version` (downloading uv into `.tools/uv/` if needed), and each module pins Python in `.python-version` and its dependencies in `uv.lock`. See the [migration instructions](backend/README.md#database-migrations) before rolling back with `just migrate-down`.

# Rules

See [RULES.md](RULES.md) for commit message conventions and the review process. Changes reach `main` through a pull request approved by another contributor or a repository maintainer.

# Acknowledgements

Thanks to AIO-ChauDucToan and to all project authors, contributors, and reviewers for their work on AIO-Conquer2027.

# License

This project is licensed under the GNU Affero General Public License version 3 (AGPLv3). See [LICENSE](LICENSE) for the full text.
