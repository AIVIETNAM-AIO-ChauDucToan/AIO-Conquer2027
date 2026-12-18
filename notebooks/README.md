# Structure

This directory holds experiments and model exploration. Reusable preprocessing and model code belongs in [`ai/`](../ai/README.md).

| Path | Purpose |
| --- | --- |
| `pipeline.ipynb` | NLP pipeline for student feedback: preprocessing, features, models and evaluation |
| `model_comparison.ipynb` | Every feature and model combination with parameter tuning; run `pipeline.ipynb` first |
| `feedback_text.py` | Text preprocessing and `load_predictor`, shared by the notebook and the app |
| `keyword_baseline.py` | Baseline classifier that learns its keywords from the training data with chi-square |
| `tests/` | Tests for `feedback_text.py` and `keyword_baseline.py` |
| `data/` | Inputs the notebook reads, committed to the repository |
| `outputs/` | Everything the notebook writes, ignored by Git |

`pipeline.ipynb` reads only `data/` and writes only `outputs/`:

| Input | Contents |
| --- | --- |
| `data/aug_verifier_raw.jsonl` | Saved AI Verifier decisions on Vietnamese–English rewrites of training sentences |
| `data/pilot_50.csv` | 50 AI-generated code-switching sentences with unverified labels, used only as a reference test |
| `data/vietnamese-stopwords.txt` | Public Vietnamese stop word list from [stopwords/vietnamese-stopwords](https://github.com/stopwords/vietnamese-stopwords) |

The UIT-VSFC dataset is downloaded from Hugging Face on the first run and cached in `outputs/cache/`.

| Output | Contents |
| --- | --- |
| `outputs/dataset/` | Preprocessed CSV splits |
| `outputs/artifacts/` | Cross-validation results, leaderboards, final scores and predictions |
| `outputs/models/` | Final models and the resources `preprocess_text` needs |
| `outputs/artifacts_full/` | Results of `model_comparison.ipynb` |

## Preprocessing shared with the app

`feedback_text.py` is the source of the preprocessing logic. [`ai/src/ai/preprocessing`](../ai/src/ai/preprocessing) copies it so the app can run without the notebook, and must give exactly the same tokens, or the models see words they never learned. When you change cleaning, tokenizing, English plurals or stop words here:

1. Make the same change in `ai/src/ai/preprocessing`.
2. Run `pipeline.ipynb` and copy `outputs/dataset/preprocessing_parity_sample.csv` to `ai/tests/data/preprocessing_parity.csv`.
3. From the repository root, run `.tools/uv/uv run --locked --directory ai pytest`. `ai/tests/test_parity.py` lists every sentence where the two copies differ.

# Setup

From this directory, install the locked environment and register it as a Jupyter kernel:

```sh
../.tools/uv/uv sync --locked
../.tools/uv/uv run python -m ipykernel install --user \
    --name aio-notebooks --display-name "AIO notebooks (3.14.9)"
```

On macOS, PyTorch, scikit-learn and LightGBM each load their own OpenMP runtime, which crashes the kernel. Install one shared runtime with `brew install libomp`, then add it to the kernel's `env` in `~/Library/Jupyter/kernels/aio-notebooks/kernel.json`:

```json
"env": {"DYLD_LIBRARY_PATH": "/opt/homebrew/opt/libomp/lib"}
```

Open `pipeline.ipynb`, choose the **AIO notebooks (3.14.9)** Jupyter kernel and run all cells. The first run needs an internet connection to download UIT-VSFC.

Run the tests from this directory with `../.tools/uv/uv run --locked pytest`.

On Colab, the first code cell clones the repository and switches to its `notebooks/` directory, so the notebook runs there without Google Drive.
