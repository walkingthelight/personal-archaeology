"""Description of one batch pass: where its files live and how to parse its output.

A pass supplies data (paths, field list) and one function, `parse`. Everything else —
submitting, polling, collecting parsed/flagged/errors/missing, writing results — is the
runner's job (runner.py). Prompts and request-building stay in the pass's own
`*_build_requests` script: they are the Reasoning step and are reviewed separately.

Status: active

Project: Personal Archaeology shared layer (pa/)
Needs: stdlib only
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional


@dataclass(frozen=True)
class PassSpec:
    name: str
    data_dir: Path
    # parse(text) -> (record | None, problems). record None = unusable (counted as a
    # parse_failed error with the raw text kept); problems with a record = flagged.
    parse: Optional[Callable[..., tuple]] = None
    # Optional verification against the text the model was shown:
    #   load_context() -> context object, read once before polling (fail fast if missing)
    #   postcheck(custom_id, record, context) -> list of extra problems (e.g. quote check)
    load_context: Optional[Callable[[], object]] = None
    postcheck: Optional[Callable[[str, dict, object], list]] = None
    flagged_style: str = "tuples"           # how "First few flagged" prints: "tuples" | "lines"
    # parse(text, meta): when True the parser also gets that custom_id's manifest entry
    # (e.g. DTC's per-request `track`). A result whose id is not in the manifest is then
    # reported as an error of type "not_in_manifest" instead of crashing.
    parse_needs_meta: bool = False
    poll_interval: int = 60                 # default seconds between status checks
    status_sep: str = "—"                   # the original scripts print the dash two ways
    retry_max_tokens: Optional[int] = None  # token budget for real-time retries (default: the request's own)
    requests_file: Optional[str] = None     # defaults below follow the <name>_*.json convention
    state_file: Optional[str] = None
    manifest_file: Optional[str] = None
    parsed_file: Optional[str] = None

    @property
    def requests_path(self):
        return self.data_dir / (self.requests_file or f"{self.name}_requests.json")

    @property
    def state_path(self):
        return self.data_dir / (self.state_file or f"{self.name}_batch_state.json")

    @property
    def manifest_path(self):
        return self.data_dir / (self.manifest_file or f"{self.name}_manifest.json")

    @property
    def parsed_path(self):
        return self.data_dir / (self.parsed_file or f"{self.name}_parsed.json")
