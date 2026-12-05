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

Open a terminal in the project folder and run:

```sh
just setup
just ui
```

The first setup needs an internet connection. When the dashboard starts, open <http://127.0.0.1:4173/>. Keep the terminal open and press Ctrl+C to stop it.

| Command | When to use it |
| --- | --- |
| `just` | List available commands |
| `just setup` | Set up a new checkout or install dependency changes after pulling |
| `just ui` | Start the Streamlit dashboard |
| `just api` | Start FastAPI and open its [docs](http://127.0.0.1:8000/docs) in your browser |

Setup uses the uv version in `.uv-version`. If needed, it downloads uv from Astral into `.tools/uv/`. Each module pins Python in `.python-version` and its dependencies in `uv.lock`. Setup and launch commands use `--locked` so a mismatch stops the command instead of rewriting a lockfile.

# Rules

See [RULES.md](RULES.md) for commit message conventions and the review process. Changes reach `main` through a pull request approved by another contributor or a repository maintainer.

# Acknowledgements

Thanks to AIO-ChauDucToan and to all project authors, contributors, and reviewers for their work on AIO-Conquer2027.

# License

This project is licensed under the GNU Affero General Public License version 3 (AGPLv3). See [LICENSE](LICENSE) for the full text.
