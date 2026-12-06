# Structure

- `src/ai/` is the package for model code written from scratch. Training and inference are not implemented yet.
- `pyproject.toml` lists NumPy as the only runtime dependency.

The [backend](../backend/README.md) installs this package from the same checkout. It does not run as a separate service.

# Setup

Run `just setup` from the repository root. This creates the standalone AI environment and installs the local AI package into the backend environment.
