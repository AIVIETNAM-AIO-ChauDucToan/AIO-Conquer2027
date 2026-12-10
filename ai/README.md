# Structure

- `src/ai/` is the package for model code written from scratch. Training and inference are not implemented yet.
- `src/ai/preprocessing/` cleans, tokenizes and filters student feedback. Use `preprocess_dataset` for training data and `preprocess_text` for a new sentence.
  - Each row needs `split` (`train`, `validation`, `test` or `pilot_unverified`), `text_raw`, `sentiment` (0-2) and `topic` (0-3). `id` is optional and must be unique. Bad input raises `ValueError`.
  - Sentences with no words left are dropped from `train` and raise `ValueError` in any other split.
  - Train sentences that look identical after tokenizing but have different labels are all dropped.
  - The longest 0.1% of train sentences are cut only when there are at least 1,000 of them.
  - `pilot_unverified` rows never remove real rows. Pilot rows that repeat a real row are dropped.
  - The models are trained in [`notebooks/pipeline.ipynb`](../notebooks/README.md#preprocessing-shared-with-the-app), whose `feedback_text.py` is the source of this logic. `preprocess_text` must return exactly the notebook's tokens; `tests/test_parity.py` checks 300 sentences the notebook exported to `tests/data/preprocessing_parity.csv`. Change the notebook first, then copy the change here.
- `pyproject.toml` lists the runtime dependencies: NumPy, and Underthesea for Vietnamese word segmentation.

The [backend](../backend/README.md) installs this package from the same checkout. It does not run as a separate service.

# Setup

Run `just setup` from the repository root. This creates the standalone AI environment and installs the local AI package into the backend environment.
