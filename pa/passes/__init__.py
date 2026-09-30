"""One small module per batch pass, each exposing `SPEC` (a pa.batch.spec.PassSpec)."""
import importlib


def get(name):
    return importlib.import_module(f"pa.passes.{name}").SPEC
