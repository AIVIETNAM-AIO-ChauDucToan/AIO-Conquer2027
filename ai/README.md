# Structure

- `src/ai/data.py` downloads `uitnlp/vietnamese_students_feedback` and caches it as parquet (`data/raw/uit_vsfc_raw.parquet`), loading via `pd.read_parquet`, and loads `notebooks/data/pilot_50.csv` via `load_pilot_feedback`.
- `src/ai/preprocessing/` cleans, tokenizes and filters student feedback. Use `preprocess_dataset` for training data and `preprocess_text` for a new sentence.
  - Each row needs `split` (`train`, `validation`, `test` or `pilot_unverified`), `text_raw`, `sentiment` (0-2) and `topic` (0-3). `id` is optional and must be unique. Bad input raises `ValueError`.
  - Sentences with no words left are dropped from `train` and raise `ValueError` in any other split.
  - Train sentences that look identical after tokenizing but have different labels are all dropped.
  - The longest 0.1% of train sentences are cut only when there are at least 1,000 of them.
  - `pilot_unverified` rows never remove real rows. Pilot rows that repeat a real row are dropped.
  - `tests/test_parity.py` checks 300 sentences exported by [`notebooks/pipeline.ipynb`](../notebooks/README.md#preprocessing-shared-with-the-app) (`tests/data/preprocessing_parity.csv`) so `preprocess_text` stays identical to `notebooks/feedback_text.py`.
- `src/ai/augmentation.py` performs in-place Vietnamese–English code-switching augmentation on training rows (combining curated rules with `notebooks/data/aug_verifier_raw.jsonl`) and prevents leakage into evaluation splits.
- `src/ai/models.py` registers `scikit-learn` pipelines (`tfidf_linear_svc`, `bow_linear_svc`, `tfidf_logreg`, `bow_logreg`, `tfidf_naive_bayes`, `bow_naive_bayes`, `tfidf_random_forest`, `lsa_logreg`, `lsa_linear_svc`, `tfidf_ridge`, `wc_ridge`, `tfidf_rbf_svc`, `bow_rbf_svc`, `ensemble_soft`) and PyTorch `textcnn` (`src/ai/textcnn.py`).
- `src/ai/training.py` trains 4 artifacts per model bundle (`uit_vsfc` and `augmented` x `sentiment` and `topic`) in parallel via `joblib.Parallel` (`.joblib` for sklearn, `.pt` via `torch.save`/`torch.load` for `textcnn`), with optional 5-fold `StratifiedGroupKFold` CV (`--run-cv`).
- `src/ai/manager.py` manages `unloaded` / `loaded` lifecycle, GPU detection with CPU + RAM fallback, and inference with per-review keyword extraction.
- `src/ai/api.py` exposes FastAPI `/v1/` endpoints (`GET /v1/models`, `GET /v1/models/{model_name}`, `POST /v1/prewarm`, `DELETE /v1/models/{model_name}`, `POST /v1/predict`, `POST /v1/predict/batch`).

# Setup & Usage

Run `just setup` from the repository root, or `uv sync` inside `ai/`.

Train model bundles (optionally with 5-fold CV):
```sh
uv run python -m ai.training --models tfidf_linear_svc tfidf_logreg --run-cv
```

Run the AI service:
```sh
uv run uvicorn ai.api:app --host 127.0.0.1 --port 8001
```

# Docker & Full Pipeline

From the repository root, start the full pipeline (`db` → `migrate` + `ai` → `api` → `ui`):
```sh
docker compose up --build
```
- `ui`: `http://127.0.0.1:4173`
- `api`: `http://127.0.0.1:8000`
- `ai`: `http://127.0.0.1:8001`
- `db`: `127.0.0.1:5433`

Or start only the AI service:
```sh
docker compose up --build ai
```

## Train `.joblib` / `.pt` artifacts inside the `ai` container

Open a shell inside the running `ai` container and run the training CLI:
```sh
docker compose exec -it ai sh
# Inside the container:
python -m ai.training --models tfidf_linear_svc tfidf_logreg
```

Useful options:
- Run 5-fold cross-validation before final training: `python -m ai.training --models tfidf_linear_svc tfidf_logreg --run-cv`
- Train PyTorch `textcnn` (`.pt` files): `python -m ai.training --models textcnn`
- Train only the six notebook combinations (BoW/TF-IDF x Naive Bayes/Linear SVC/Random Forest, no keyword baseline): `python -m ai.training --notebook-models`
- Train all registered models: `python -m ai.training`

Trained bundles are persisted in the `ai_artifacts` Docker volume (`/app/ai/artifacts`), and `notebooks/data` (`aug_verifier_raw.jsonl`, `pilot_50.csv`) is mounted read-only at `/app/notebooks/data`. The running `ai` API discovers new bundles immediately without restarting the container:
```sh
curl http://127.0.0.1:8001/v1/models
curl -X POST http://127.0.0.1:8001/v1/prewarm -H "Content-Type: application/json" -d '{"model_name":"tfidf_linear_svc"}'
curl -X POST http://127.0.0.1:8001/v1/predict -H "Content-Type: application/json" -d '{"model_name":"tfidf_linear_svc","text":"Thầy dạy hay nhưng deadline gấp quá"}'
curl -X DELETE http://127.0.0.1:8001/v1/models/tfidf_linear_svc
```

## Backup & restore artifacts (`.tar.gz`)

Export all trained model bundles from the running `ai` container into a compressed `.tar.gz` archive on your local machine (e.g. for Google Drive backup):
```sh
docker exec aio-conquer2027-ai-1 tar -czf - -C /app/ai artifacts > ~/ai-artifacts-ml.tar.gz
```

Restore the archive back into a new `ai` container:
```sh
docker cp ~/ai-artifacts-ml.tar.gz aio-conquer2027-ai-1:/tmp/ && docker exec aio-conquer2027-ai-1 tar -xzf /tmp/ai-artifacts-ml.tar.gz -C /app/ai
```
