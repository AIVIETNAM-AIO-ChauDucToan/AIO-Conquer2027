from importlib import import_module

# Preprocessing callers can import the tokenizer without loading the model stack.
_EXPORTS = {
    "ModelInfo": "ai.schemas",
    "ModelManager": "ai.manager",
    "ModelNotFoundError": "ai.manager",
    "ModelNotPrewarmedError": "ai.manager",
    "PredictionResult": "ai.schemas",
    "create_app": "ai.api",
}
__all__ = list(_EXPORTS)


def __getattr__(name: str):
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | _EXPORTS.keys())
