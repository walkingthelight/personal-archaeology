"""One small module per batch pass, each exposing `SPEC` (a pa.batch.spec.PassSpec).

A pass whose output doesn't fit the runner's one-response-one-record shape also defines its own
`fetch(...)` and/or `retry(...)` (built from the runner's primitives); the CLI calls those
when present.

Project: Personal Archaeology shared layer (pa/)
Status: active
Needs: ANTHROPIC_API_KEY
"""
import importlib


def module(name):
    return importlib.import_module(f"pa.passes.{name}")


def get(name):
    return module(name).SPEC
