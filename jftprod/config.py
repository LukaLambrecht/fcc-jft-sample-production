"""
Production configuration: a YAML file describing which samples to make.
See the production-configs/ folder for examples.

MAINTENANCE: docs/production-config.md documents the full syntax of production configs.
Any change to the accepted keys, defaults, allowed values or their meaning (here, in cards.py,
in the workflows' card_roles/keepable, or in the simulation types and detectors) must be reflected
there in the same change.
tests/test_basics.py::test_config_reference_is_complete checks that every key is documented.
"""

import copy
import fnmatch
import math
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import simulation

# Built-in defaults.
# Any of these can be overridden in the 'defaults' block of a production config, or per sample.
DEFAULTS = {
    "events_per_job": 10000,
    "simulation": {"type": "delphes"},   # the other settings of each type: see jftprod/simulation/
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
               "keep", "channels", "seed_offset", "same_events_as"}
# Maximum number of chunks (jobs) per sample, set by the seed scheme.
# Each sample owns a block of 100k seeds, from seed_offset * 100k to seed_offset * 100k + (100k - 1):
#   - the Whizard integration uses the first seed of the block, seed_offset * 100k;
#   - chunk c (counting from 0) uses seed_offset * 100000 + c + 1.
# With at most 99999 chunks, the last chunk seed is seed_offset * 100000 + 99999, still inside
# the sample's own block, so different samples never share a seed (except samples with
# 'same_events_as', which take the seeds of another sample on purpose).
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
    same_events_as: str = None   # name of the sample whose generated events (seeds) this one reuses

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
        sim = simulation.get(self.simulation["type"])
        return dict(self.cards) | {role: self.simulation[key] for key, role in sim.card_keys.items()}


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


def _merge_settings(base, override):
    """
    Merge sample settings (override wins), like _merge, except for the 'simulation' block when
    override switches to another simulation type: then the settings of the base are not used,
    since they belong to the other type.
    """
    out = _merge(base, override)
    sim = (override or {}).get("simulation")
    base_type = base.get("simulation", {}).get("type")
    if isinstance(sim, dict) and sim.get("type", base_type) != base_type:
        out["simulation"] = copy.deepcopy(sim)
    return out


def _simulation_settings(settings, where):
    """Check the simulation block of a sample and fill in the defaults of its type."""
    if not isinstance(settings, dict) or settings.get("type") not in simulation.SIMULATIONS:
        raise ConfigError(f"{where}: 'type' must be one of {sorted(simulation.SIMULATIONS)}")
    sim = simulation.get(settings["type"])
    _check_keys(mapping=settings, allowed={"type"} | set(sim.defaults), where=where)
    settings = {"type": sim.name, **sim.complete({k: v for k, v in settings.items() if k != "type"})}
    problems = sim.check(settings)
    if problems:
        raise ConfigError(f"{where}: " + "; ".join(problems))
    return settings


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


# Settings that determine the generated events: a sample with 'same_events_as' takes them from the
# other sample (and the seeds). Each chunk has its own seed, so events_per_job must be the same too.
EVENT_KEYS = ("workflow", "cards", "events_per_job")


def _take_event_settings(c, *, own, samples, where):
    """
    For a sample with 'same_events_as' (settings c, own block own): take the workflow, generator
    cards, their patches, events per job and seeds of the sample it names (from samples, the ones
    made so far), and n_events too unless given. Giving any of these in the sample is refused, so
    that the generated events cannot differ by mistake.
    """
    other = next((s for s in samples if s.name == c["same_events_as"] and not s.same_events_as), None)
    if other is None:
        raise ConfigError(f"{where}: same_events_as {c['same_events_as']}: no such sample in this config "
                          "(it must be a sample without same_events_as itself)")
    given = [k for k in (*EVENT_KEYS, "seed_offset") if k in own]
    given += [f"patches of the generator card '{r}'" for r in own.get("patches") or {} if r in other.cards]
    if given:
        raise ConfigError(f"{where}: cannot be given with same_events_as (taken from {other.name}): "
                          f"{', '.join(given)}")
    c.update(workflow=other.workflow, cards=copy.deepcopy(other.cards), events_per_job=other.events_per_job,
             seed_offset=other.seed_offset)
    c.setdefault("n_events", other.n_events)
    c["patches"] = ({r: p for r, p in c["patches"].items() if r not in other.cards}
                    | {r: copy.deepcopy(p) for r, p in other.patches.items() if r in other.cards})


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
    _check_keys(mapping=raw.get("defaults") or {}, allowed=SAMPLE_KEYS - {"same_events_as"}, where="defaults")
    _check_keys(mapping=raw.get("condor") or {}, allowed=set(CONDOR_DEFAULTS), where="condor")
    defaults = _merge_settings(DEFAULTS, raw.get("defaults"))
    condor = _merge(CONDOR_DEFAULTS, raw.get("condor"))

    # loop over samples
    samples = []
    position = {}   # sample name -> place in the config, to keep that order in the end
    default_patch_roles = set((raw.get("defaults") or {}).get("patches") or {})
    used_default_patch_roles = set()
    # (samples with 'same_events_as' last, since they take settings from the sample they name)
    for template, cfg in sorted(raw["samples"].items(), key=lambda item: "same_events_as" in (item[1] or {})):
        cfg = cfg or {}

        # override defaults with custom settings for this sample
        _check_keys(mapping=cfg, allowed=SAMPLE_KEYS, where=f"sample {template}")
        own = cfg
        own_patch_roles = set(cfg.get("patches") or {})
        cfg = _merge_settings(defaults, cfg)

        # check simulation settings
        cfg["simulation"] = _simulation_settings(cfg["simulation"], where=f"sample {template}: simulation")

        # check channels
        channels = cfg.pop("channels", None)
        if channels is not None and (not isinstance(channels, list) or not channels):
            raise ConfigError(f"sample {template}: 'channels' must be a non-empty list")
        if channels is not None and "{channel}" not in template:
            raise ConfigError(f"sample {template}: 'channels' given but the name has no {{channel}} placeholder")

        # loop over channels
        # (dummy single-iteration loop if no channels are set)
        for i_channel, channel in enumerate(channels if channels is not None else [None]):
            fmt = {"channel": channel} if channel is not None else {}
            c = _fill(cfg, **fmt)
            name = fill(template, **fmt)
            if c.get("same_events_as"):
                _take_event_settings(c, own=own, samples=samples, where=f"sample {name}")
            for key in ("workflow", "n_events", "cards"):
                if key not in c:
                    raise ConfigError(f"sample {name}: missing '{key}'")

            # make the sample
            s = Sample(name=name, workflow=c["workflow"], n_events=int(c["n_events"]),
                       events_per_job=int(c["events_per_job"]), cards=c["cards"], patches=c["patches"],
                       simulation=c["simulation"], keep=c["keep"],
                       seed_offset=int(c.get("seed_offset") or default_seed_offset(name)), channel=channel,
                       same_events_as=c.get("same_events_as"))

            # do some more checks
            if s.n_events < 1 or s.events_per_job < 1:
                raise ConfigError(f"sample {name}: n_events and events_per_job must be positive")
            if not isinstance(s.keep, list) or not isinstance(s.cards, dict) or not isinstance(s.patches, dict):
                raise ConfigError(f"sample {name}: 'keep' must be a list, 'cards' and 'patches' mappings")
            if s.n_chunks > MAX_CHUNKS:
                raise ConfigError(f"sample {name}: too many chunks ({s.n_chunks} > {MAX_CHUNKS})")
            if not 1 <= s.seed_offset <= 8999:
                raise ConfigError(f"sample {name}: seed_offset must be in 1..8999")

            # patches from 'defaults' only apply to samples that have the card role (e.g. a Delphes
            # card patch is skipped for full simulation samples); the sample's own patches always do
            roles = set(s.all_cards())
            s.patches = {r: patch for r, patch in s.patches.items() if r in roles or r in own_patch_roles}
            used_default_patch_roles |= default_patch_roles & roles

            # add sample to list
            samples.append(s)
            position[s.name] = (list(raw["samples"]).index(template), i_channel)

    # check that each patch in 'defaults' is used by at least one sample (catches typos in roles)
    unused = default_patch_roles - used_default_patch_roles
    if unused:
        raise ConfigError(f"defaults: patches for card roles that no sample has: {sorted(unused)}")

    # check for duplicates
    samples.sort(key=lambda s: position[s.name])
    names = [s.name for s in samples]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ConfigError(f"duplicate sample names: {sorted(dupes)}")

    # check that samples have their own seeds (except those that share events on purpose)
    offsets = {}
    for s in samples:
        if s.same_events_as:
            continue
        if s.seed_offset in offsets:
            raise ConfigError(f"samples {offsets[s.seed_offset]} and {s.name} have the same seed_offset "
                              f"{s.seed_offset}; set 'seed_offset' explicitly for one of them")
        offsets[s.seed_offset] = s.name

    # return a production object 
    production = Production(name=raw["production"], key4hep_release=str(raw["key4hep_release"]),
                      output=raw.get("output"), samples=samples, condor=condor, source=path)
    return production
