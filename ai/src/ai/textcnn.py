from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight
from torch import nn
from torch.utils.data import DataLoader, TensorDataset


def resolve_torch_device(preferred: str | None = None) -> str:
    """Resolve PyTorch device, preferring CUDA, then MPS, then CPU."""
    if preferred is not None:
        return preferred
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def build_vocab(texts: list[str], min_freq: int = 2) -> dict[str, int]:
    counts = Counter(w for s in texts for w in str(s).split())
    vocab = {"<pad>": 0, "<unk>": 1}
    for word, count in counts.items():
        if count >= min_freq:
            vocab[word] = len(vocab)
    return vocab


def encode_texts(texts: list[str], vocab: dict[str, int], max_len: int) -> torch.Tensor:
    arr = np.zeros((len(texts), max_len), dtype=np.int64)
    for i, sentence in enumerate(texts):
        ids = [vocab.get(w, 1) for w in str(sentence).split()[:max_len]]
        arr[i, : len(ids)] = ids
    return torch.from_numpy(arr)


class _TextCNNNet(nn.Module):
    def __init__(
        self,
        vocab_size: int,
        num_classes: int,
        embed_dim: int = 100,
        num_filters: int = 100,
        kernels: tuple[int, ...] = (2, 3, 4),
        dropout: float = 0.3,
    ) -> None:
        super().__init__()
        self.emb = nn.Embedding(vocab_size, embed_dim, padding_idx=0)
        self.convs = nn.ModuleList([nn.Conv1d(embed_dim, num_filters, k) for k in kernels])
        self.drop = nn.Dropout(dropout)
        self.fc = nn.Linear(num_filters * len(kernels), num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        emb = self.emb(x).transpose(1, 2)
        pooled = [F.relu(conv(emb)).max(dim=2).values for conv in self.convs]
        return self.fc(self.drop(torch.cat(pooled, dim=1)))


class TextCNNClassifier(BaseEstimator, ClassifierMixin):
    """PyTorch TextCNN classifier with scikit-learn estimator interface and torch.save/load."""

    def __init__(
        self,
        embed_dim: int = 100,
        num_filters: int = 100,
        kernels: tuple[int, ...] = (2, 3, 4),
        dropout: float = 0.3,
        min_freq: int = 2,
        batch_size: int = 64,
        epochs: int = 15,
        lr: float = 1e-3,
        patience: int = 3,
        val_ratio: float = 0.1,
        class_weight: str | None = "balanced",
        random_state: int = 42,
        device: str | None = None,
    ) -> None:
        self.embed_dim = embed_dim
        self.num_filters = num_filters
        self.kernels = kernels
        self.dropout = dropout
        self.min_freq = min_freq
        self.batch_size = batch_size
        self.epochs = epochs
        self.lr = lr
        self.patience = patience
        self.val_ratio = val_ratio
        self.class_weight = class_weight
        self.random_state = random_state
        self.device = device

    def fit(self, X, y):
        torch.manual_seed(self.random_state)
        texts = [str(item) for item in X]
        y_list = [str(label) for label in y]
        classes_list = sorted(set(y_list))
        self.classes_ = np.array(classes_list)
        label2id = {c: i for i, c in enumerate(classes_list)}
        y_ids = np.array([label2id[c] for c in y_list], dtype=np.int64)

        val_size = max(round(len(texts) * self.val_ratio), len(classes_list))
        class_counts = Counter(y_ids.tolist())
        can_split = (
            len(texts) >= 2 * len(classes_list)
            and val_size < len(texts)
            and all(count >= 2 for count in class_counts.values())
        )
        if can_split:
            tr_texts, va_texts, tr_y, va_y = train_test_split(
                texts,
                y_ids,
                test_size=val_size,
                stratify=y_ids,
                random_state=self.random_state,
            )
        else:
            tr_texts, va_texts, tr_y, va_y = texts, texts, y_ids, y_ids

        self.vocab_ = build_vocab(tr_texts, min_freq=self.min_freq)
        lengths = [len(s.split()) for s in tr_texts] or [1]
        self.max_len_ = max(int(np.quantile(lengths, 0.99)), max(self.kernels), 8)
        self.device_ = resolve_torch_device(self.device)
        torch_device = torch.device(self.device_)

        tr_loader = DataLoader(
            TensorDataset(encode_texts(tr_texts, self.vocab_, self.max_len_), torch.from_numpy(tr_y)),
            batch_size=self.batch_size,
            shuffle=True,
        )
        va_loader = DataLoader(
            TensorDataset(encode_texts(va_texts, self.vocab_, self.max_len_), torch.from_numpy(va_y)),
            batch_size=self.batch_size,
            shuffle=False,
        )

        weight_tensor = None
        if self.class_weight == "balanced":
            present_classes = np.arange(len(classes_list))
            w = compute_class_weight("balanced", classes=present_classes, y=tr_y)
            weight_tensor = torch.tensor(w, dtype=torch.float32, device=torch_device)

        self.model_ = _TextCNNNet(
            len(self.vocab_),
            len(classes_list),
            embed_dim=self.embed_dim,
            num_filters=self.num_filters,
            kernels=tuple(self.kernels),
            dropout=self.dropout,
        ).to(torch_device)
        optimizer = torch.optim.AdamW(self.model_.parameters(), lr=self.lr, weight_decay=1e-4)

        best_f1 = -1.0
        best_state = {k: v.detach().cpu().clone() for k, v in self.model_.state_dict().items()}
        wait = 0
        for _ in range(self.epochs):
            self.model_.train()
            for xb, yb in tr_loader:
                xb, yb = xb.to(torch_device), yb.to(torch_device)
                optimizer.zero_grad()
                loss = F.cross_entropy(self.model_(xb), yb, weight=weight_tensor)
                loss.backward()
                optimizer.step()

            self.model_.eval()
            va_preds, va_golds = [], []
            with torch.no_grad():
                for xb, yb in va_loader:
                    va_preds.append(self.model_(xb.to(torch_device)).argmax(1).cpu().numpy())
                    va_golds.append(yb.numpy())
            va_f1 = f1_score(
                np.concatenate(va_golds),
                np.concatenate(va_preds),
                average="macro",
                zero_division=0,
            )
            if va_f1 > best_f1:
                best_f1 = va_f1
                wait = 0
                best_state = {k: v.detach().cpu().clone() for k, v in self.model_.state_dict().items()}
            else:
                wait += 1
                if wait >= self.patience:
                    break

        self.model_.load_state_dict(best_state)
        self.model_.to(torch_device).eval()
        return self

    def predict_proba(self, X) -> np.ndarray:
        self.model_.eval()
        torch_device = torch.device(self.device_)
        texts = [str(item) for item in X]
        loader = DataLoader(
            TensorDataset(encode_texts(texts, self.vocab_, self.max_len_)),
            batch_size=self.batch_size,
            shuffle=False,
        )
        probs = []
        with torch.no_grad():
            for (xb,) in loader:
                logits = self.model_(xb.to(torch_device))
                probs.append(torch.softmax(logits, dim=1).cpu().numpy())
        return np.concatenate(probs, axis=0)

    def predict(self, X) -> np.ndarray:
        return self.classes_[self.predict_proba(X).argmax(axis=1)]

    def to(self, device: str) -> TextCNNClassifier:
        self.device_ = device
        self.model_.to(torch.device(device))
        return self

    def token_weights(self, processed_text: str) -> list[tuple[str, float]]:
        """Return unique in-vocab token embedding L2 norms for keyword extraction."""
        seen: set[str] = set()
        weights: list[tuple[str, float]] = []
        emb_weight = self.model_.emb.weight.detach()
        for tok in str(processed_text).split():
            if tok in seen:
                continue
            seen.add(tok)
            idx = self.vocab_.get(tok)
            if idx is None or idx < 2:
                continue
            score = float(torch.linalg.vector_norm(emb_weight[idx]).item())
            if score > 0:
                weights.append((tok, score))
        return weights

    def save(self, path: Path | str) -> Path:
        """Persist model weights and config using torch.save."""
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = {
            "state_dict": {k: v.detach().cpu() for k, v in self.model_.state_dict().items()},
            "config": {
                "embed_dim": int(self.embed_dim),
                "num_filters": int(self.num_filters),
                "kernels": [int(k) for k in self.kernels],
                "dropout": float(self.dropout),
                "min_freq": int(self.min_freq),
                "batch_size": int(self.batch_size),
                "epochs": int(self.epochs),
                "lr": float(self.lr),
                "patience": int(self.patience),
                "val_ratio": float(self.val_ratio),
                "class_weight": self.class_weight,
                "random_state": int(self.random_state),
            },
            "vocab": {str(k): int(v) for k, v in self.vocab_.items()},
            "classes": [str(c) for c in self.classes_.tolist()],
            "max_len": int(self.max_len_),
        }
        torch.save(checkpoint, out_path)
        return out_path

    @classmethod
    def load(cls, path: Path | str, device: str | None = None) -> TextCNNClassifier:
        """Load model weights and config using torch.load(weights_only=True)."""
        target_device = resolve_torch_device(device)
        checkpoint = torch.load(Path(path), map_location=target_device, weights_only=True)
        cfg = checkpoint["config"]
        instance = cls(
            embed_dim=int(cfg["embed_dim"]),
            num_filters=int(cfg["num_filters"]),
            kernels=tuple(int(k) for k in cfg["kernels"]),
            dropout=float(cfg["dropout"]),
            min_freq=int(cfg["min_freq"]),
            batch_size=int(cfg["batch_size"]),
            epochs=int(cfg["epochs"]),
            lr=float(cfg["lr"]),
            patience=int(cfg["patience"]),
            val_ratio=float(cfg["val_ratio"]),
            class_weight=cfg["class_weight"],
            random_state=int(cfg["random_state"]),
            device=target_device,
        )
        instance.vocab_ = {str(k): int(v) for k, v in checkpoint["vocab"].items()}
        instance.classes_ = np.array([str(c) for c in checkpoint["classes"]])
        instance.max_len_ = int(checkpoint["max_len"])
        instance.device_ = target_device
        instance.model_ = _TextCNNNet(
            len(instance.vocab_),
            len(instance.classes_),
            embed_dim=instance.embed_dim,
            num_filters=instance.num_filters,
            kernels=tuple(instance.kernels),
            dropout=instance.dropout,
        ).to(torch.device(target_device))
        instance.model_.load_state_dict(checkpoint["state_dict"])
        instance.model_.eval()
        return instance
