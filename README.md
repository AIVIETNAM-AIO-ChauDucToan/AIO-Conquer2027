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

Open a terminal in the project folder with Docker running:

```sh
just setup
cp .env.example .env  # First setup only
```

In the ignored `.env` file, set a private `POSTGRES_PASSWORD`, a matching `DATABASE_URL`,
and separate private `DEFAULT_ADMIN_PASSWORD` and `DEFAULT_USER_PASSWORD` values.
The [database setup guide](db/README.md#setup) describes the URL and optional test database.

The first setup needs an internet connection. Run `just run` to start PostgreSQL on
loopback, apply migrations, and start FastAPI and Streamlit together.
Open <http://127.0.0.1:4173/> for the dashboard or <http://127.0.0.1:8000/docs>
for the API docs. Keep the terminal open and press Ctrl+C to stop the app processes.

| Command | When to use it |
| --- | --- |
| `just` | List available commands |
| `just setup` | Set up a new checkout or install dependency changes after pulling |
| `just run` | Start PostgreSQL, run migrations, and launch FastAPI and Streamlit together |
| `just ui` | Start the Streamlit dashboard only |
| `just api` | Start FastAPI only |
| `just db` / `just db-down` | Start or stop local PostgreSQL via Docker Compose |
| `just migrate` / `just migrate-status` | Apply pending Alembic migrations or check the current revision |
| `just test` / `just lint` / `just format` | Run backend tests, lint checks, or formatting |
| `just test-ui` | Run the Streamlit test suite, or use `just test-ui -p 'test_login.py'` for login tests only |

Recipes load the root `.env` automatically; existing shell variables take precedence. Setup uses the uv version in `.uv-version` (downloading uv into `.tools/uv/` if needed), and each module pins Python in `.python-version` and its dependencies in `uv.lock`. See the [migration instructions](backend/README.md#database-migrations) before rolling back with `just migrate-down`.

# Rules

See [RULES.md](RULES.md) for commit message conventions and the review process. Changes reach `main` through a pull request approved by another contributor or a repository maintainer.

# Acknowledgements

Thanks to AIO-ChauDucToan and to all project authors, contributors, and reviewers for their work on AIO-Conquer2027.

# License

This project is licensed under the GNU Affero General Public License version 3 (AGPLv3). See [LICENSE](LICENSE) for the full text.
