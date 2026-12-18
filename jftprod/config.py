"""
Production configuration: a YAML file describing which samples to make.
See the production-configs/ folder for examples.

MAINTENANCE: docs/production-config.md documents the full syntax of production configs.
Any change to the accepted keys, defaults, allowed values or their meaning (here, in cards.py,
or in the workflows' card_roles/keepable) must be reflected there in the same change.
tests/test_basics.py::test_config_reference_is_complete checks that every key is documented.
"""

import copy
import fnmatch
import math
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

# Built-in defaults.
# Any of these can be overridden in the 'defaults' block of a production config, or per sample.
DEFAULTS = {
    "events_per_job": 10000,
    "simulation": {      # any Delphes card + matching EDM4HEP output config; default: IDEA
        "type": "delphes",
        "card": "fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl",
        "output_config": "fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl",
    },
    "keep": [],          # intermediate outputs to keep (see each workflow), and/or 'logs'
    "patches": {},       # role -> patch (see cards.apply_patches)
}
CONDOR_DEFAULTS = {
    "flavour": "workday",              # +JobFlavour of the event generation jobs
    "integration_flavour": "workday",  # +JobFlavour of the Whizard integration jobs
    "max_retries": 2,
    "request_memory": None,            # e.g. "4 GB"
    "accounting_group": None,
    "extra": {},                       # extra submit-file lines, key: value
}
TOP_LEVEL_KEYS = {"production", "key4hep_release", "output", "defaults", "condor", "samples"}
SAMPLE_KEYS = {"workflow", "n_events", "events_per_job", "cards", "patches", "simulation",
               "keep", "channels", "seed_offset"}
SIMULATION_KEYS = {"type", "card", "output_config"}
SIMULATION_TYPES = {"delphes"}
# Maximum number of chunks (jobs) per sample, set by the seed scheme.
# Each sample owns a block of 100k seeds, from seed_offset * 100k to seed_offset * 100k + (100k - 1):
#   - the Whizard integration uses the first seed of the block, seed_offset * 100k;
#   - chunk c (counting from 0) uses seed_offset * 100000 + c + 1.
# With at most 99999 chunks, the last chunk seed is seed_offset * 100000 + 99999, still inside
# the sample's own block, so different samples never share a seed.
MAX_CHUNKS = 99_999


class ConfigError(Exception):
    """
    The production config is invalid (unknown or missing keys, bad values, colliding seeds, ...).
    """


@dataclass(eq=False)
class Sample:
    """
    One sample of a production, with all defaults applied and placeholders filled.
    """
    name: str
    workflow: str
    n_events: int
    events_per_job: int
    cards: dict                # role -> card reference (placeholders already filled)
    patches: dict              # role -> patch dict
    simulation: dict
    keep: list
    seed_offset: int
    channel: str = None

    @property
    def n_chunks(self):
        """Number of jobs (chunks) needed for n_events."""
        return math.ceil(self.n_events / self.events_per_job)

    def chunk_events(self, chunk):
        """
        Number of events in a chunk: events_per_job, except possibly fewer in the last chunk.
        """
        if not 0 <= chunk < self.n_chunks:
            raise ConfigError(f"{self.name}: chunk {chunk} out of range (0..{self.n_chunks - 1})")
        return min(self.events_per_job, self.n_events - chunk * self.events_per_job)

    def chunk_seed(self, chunk):
        """Random seed of a chunk; unique within the production and reproducible."""
        return self.seed_offset * 100_000 + chunk + 1

    @property
    def integration_seed(self):
        """
        Random seed of the Whizard integration; the same for all chunks, so they can share its grids.
        """
        return self.seed_offset * 100_000

    def all_cards(self):
        """Generator cards plus the simulation cards, as role -> reference."""
        cards = dict(self.cards)
        if self.simulation["type"] == "delphes":
            cards["delphes_card"] = self.simulation["card"]
            cards["delphes_output_config"] = self.simulation["output_config"]
        return cards


@dataclass
class Production:
    """
    A production config: its name, key4hep release, optional output directory,
    samples and condor settings.
    """
    name: str
    key4hep_release: str
    output: str
    samples: list
    condor: dict = field(default_factory=dict)
    source: Path = None

    def select(self, patterns=None):
        """
        Return the samples matching any of the glob patterns (all samples if none are given).
        """
        if not patterns:
            return list(self.samples)
        out = [s for s in self.samples if any(fnmatch.fnmatchcase(s.name, p) for p in patterns)]
        if not out:
            raise ConfigError(f"no sample matches {patterns}; available: {[s.name for s in self.samples]}")
        return out

    def sample(self, name):
        """Return the sample with this exact name."""
        for s in self.samples:
            if s.name == name:
                return s
        raise ConfigError(f"no sample {name} in production {self.name}")


def _merge(base, override):
    """Recursive dict merge (override wins); lists are replaced, not merged."""
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def fill(text, **fmt):
    """Replace {key} placeholders (only the given keys: other braces, e.g. in Delphes or Whizard cards, stay)."""
    for k, v in fmt.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def _fill(obj, **fmt):
    """Fill placeholders in all strings of a nested structure."""
    if isinstance(obj, str):
        return fill(obj, **fmt)
    if isinstance(obj, dict):
        return {k: _fill(v, **fmt) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_fill(v, **fmt) for v in obj]
    return obj


def _check_keys(*, mapping, allowed, where):
    """Refuse unknown keys, so that typos fail loudly instead of being ignored."""
    if not isinstance(mapping, dict):
        raise ConfigError(f"{where}: expected a mapping, got {type(mapping).__name__}")
    unknown = set(mapping) - set(allowed)
    if unknown:
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)} (allowed: {sorted(allowed)})")


def default_seed_offset(name):
    """
    Derive a seed offset (1..8999) from the sample name, so seeds are stable without configuring them.
    """
    return zlib.crc32(name.encode()) % 8999 + 1   # 1..8999, so seeds stay below Pythia8's limit 900000000


def load(path):
    """
    Read a production config (YAML), apply defaults, expand channels and check everything.
    Returns a Production.
    """
    
    # read the file
    path = Path(path)
    with open(path) as f:
        raw = yaml.safe_load(f) or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: not a YAML mapping")

    # check top level keys
    _check_keys(mapping=raw, allowed=TOP_LEVEL_KEYS, where=f"{path}: top level")
    for key in ("production", "key4hep_release", "samples"):
        if key not in raw:
            raise ConfigError(f"{path}: missing '{key}'")
    if not isinstance(raw["samples"], dict) or not raw["samples"]:
        raise ConfigError(f"{path}: 'samples' must be a non-empty mapping of sample name -> settings")

    # check default and condor settings
    _check_keys(mapping=raw.get("defaults") or {}, allowed=SAMPLE_KEYS, where="defaults")
    _check_keys(mapping=raw.get("condor") or {}, allowed=set(CONDOR_DEFAULTS), where="condor")
    defaults = _merge(DEFAULTS, raw.get("defaults"))
    condor = _merge(CONDOR_DEFAULTS, raw.get("condor"))

    # loop over samples
    samples = []
    for template, cfg in raw["samples"].items():
        cfg = cfg or {}

        # override defaults with custom settings for this sample
        _check_keys(mapping=cfg, allowed=SAMPLE_KEYS, where=f"sample {template}")
        cfg = _merge(defaults, cfg)

        # check simulation settings
        _check_keys(mapping=cfg["simulation"], allowed=SIMULATION_KEYS, where=f"sample {template}: simulation")
        if cfg["simulation"].get("type") not in SIMULATION_TYPES:
            raise ConfigError(f"sample {template}: simulation type must be one of {sorted(SIMULATION_TYPES)}")

        # check channels
        channels = cfg.pop("channels", None)
        if channels is not None and (not isinstance(channels, list) or not channels):
            raise ConfigError(f"sample {template}: 'channels' must be a non-empty list")
        if channels is not None and "{channel}" not in template:
            raise ConfigError(f"sample {template}: 'channels' given but the name has no {{channel}} placeholder")

        # loop over channels
        # (dummy single-iteration loop if no channels are set)
        for channel in (channels if channels is not None else [None]):
            fmt = {"channel": channel} if channel is not None else {}
            c = _fill(cfg, **fmt)
            name = fill(template, **fmt)
            for key in ("workflow", "n_events", "cards"):
                if key not in c:
                    raise ConfigError(f"sample {name}: missing '{key}'")

            # make the sample
            s = Sample(name=name, workflow=c["workflow"], n_events=int(c["n_events"]),
                       events_per_job=int(c["events_per_job"]), cards=c["cards"], patches=c["patches"],
                       simulation=c["simulation"], keep=c["keep"],
                       seed_offset=int(c.get("seed_offset") or default_seed_offset(name)), channel=channel)

            # do some more checks
            if s.n_events < 1 or s.events_per_job < 1:
                raise ConfigError(f"sample {name}: n_events and events_per_job must be positive")
            if not isinstance(s.keep, list) or not isinstance(s.cards, dict) or not isinstance(s.patches, dict):
                raise ConfigError(f"sample {name}: 'keep' must be a list, 'cards' and 'patches' mappings")
            if s.n_chunks > MAX_CHUNKS:
                raise ConfigError(f"sample {name}: too many chunks ({s.n_chunks} > {MAX_CHUNKS})")
            if not 1 <= s.seed_offset <= 8999:
                raise ConfigError(f"sample {name}: seed_offset must be in 1..8999")

            # add sample to list
            samples.append(s)

    # check for duplicates
    names = [s.name for s in samples]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ConfigError(f"duplicate sample names: {sorted(dupes)}")

    # set seed offsets
    offsets = {}
    for s in samples:
        if s.seed_offset in offsets:
            raise ConfigError(f"samples {offsets[s.seed_offset]} and {s.name} have the same seed_offset "
                              f"{s.seed_offset}; set 'seed_offset' explicitly for one of them")
        offsets[s.seed_offset] = s.name

    # return a production object 
    production = Production(name=raw["production"], key4hep_release=str(raw["key4hep_release"]),
                      output=raw.get("output"), samples=samples, condor=condor, source=path)
    return production
