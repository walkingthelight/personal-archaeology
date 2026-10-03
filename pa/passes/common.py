"""Helpers shared by several pass modules.

Project: Personal Archaeology shared layer (pa/)
Status: active
Needs: stdlib only
"""
import json

from pa import paths

TREASUREMAP_REQUESTS = paths.EXCAVATION_TOOLS / "treasure_map" / "treasuremap_requests.json"


def treasuremap_sources():
    """custom_id -> the source post text the model was shown (from the treasure-map request
    file). The drafting passes quote-check their output against this."""
    requests = json.loads(TREASUREMAP_REQUESTS.read_text(encoding="utf-8"))
    return {r["custom_id"]: r["params"]["messages"][0]["content"] for r in requests}
