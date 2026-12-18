"""
Tools for handling generator and simulation cards.

Tools include:
- Resolve references to local or remote cards.
- Apply patches.

A card reference is one of:

    cards/pythia8/my_card.cmd                       path relative to the repository (or absolute)
    $FCCCONFIG/Delphes/card_IDEA.tcl                environment variables are expanded
    fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl
                                                    file in github.com/HEP-FCC/FCC-config at a branch, tag or commit
    github:<org>/<repo>@<ref>:<path>                same, for any github repository

Remote cards are downloaded once into a cache (default ~/.cache/fcc-jft-sample-production,
override with $JFT_CACHE), keyed by commit hash. A branch is resolved to its current commit
when the card is resolved, and the commit is recorded, so that every sample can be traced
back to the exact cards that were used.

MAINTENANCE: the reference syntax and the patch keys are documented in docs/production-config.md;
keep it in sync with any change here.
"""

import os
import re
import subprocess
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
ALIASES = {"fccconfig": "HEP-FCC/FCC-config"}
_REMOTE_RE = re.compile(r"^(?:github:(?P<repo>[\w.-]+/[\w.-]+)|(?P<alias>\w+))@(?P<ref>[^:]+):(?P<path>.+)$")
_commit_cache = {}


class CardError(Exception):
    """A card reference cannot be resolved, or a patch cannot be applied."""


@dataclass
class ResolvedCard:
    """
    A card reference resolved to a local file,
    with its provenance (repository and commit for remote cards).
    """
    ref: str            # the original reference as written by the user
    path: Path          # local file
    origin: dict = field(default_factory=dict)  # provenance (repo, ref, commit) for remote cards


def cache_dir():
    """
    Directory where remote cards are cached.
    Modifiable by the environment variable $JFT_CACHE
    (default ~/.cache/fcc-jft-sample-production).
    """
    return Path(os.environ.get("JFT_CACHE", Path.home() / ".cache" / "fcc-jft-sample-production"))


def _resolve_commit(repo, ref):
    """Branch/tag/commit -> full commit hash (via git ls-remote, no clone needed)."""
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    key = (repo, ref)
    if key not in _commit_cache:
        url = f"https://github.com/{repo}.git"
        try:
            out = subprocess.run(["git", "ls-remote", url, ref, f"refs/heads/{ref}", f"refs/tags/{ref}"],
                                 capture_output=True, text=True, check=True, timeout=60).stdout
        except (subprocess.SubprocessError, OSError) as e:
            raise CardError(f"could not resolve {repo}@{ref}: {e}") from e
        commits = {line.split()[0] for line in out.splitlines() if line.strip()}
        if len(commits) != 1:
            raise CardError(f"{repo}@{ref} resolves to {len(commits)} commits; use a branch, tag or full commit hash")
        _commit_cache[key] = commits.pop()
    return _commit_cache[key]


def _fetch(*, repo, commit, path):
    """
    Download one file of a GitHub repository at a given commit into the cache (once),
    and return its local path.
    """
    target = cache_dir() / repo.replace("/", "__") / commit / path
    if not target.exists():
        url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
        except Exception as e:  # noqa: BLE001 (urllib raises many kinds)
            raise CardError(f"could not download {url}: {e}") from e
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(data)
        tmp.rename(target)
    return target


def resolve(ref, **fmt):
    """Resolve a card reference to a local file. fmt fills placeholders such as {channel}."""
    ref_filled = ref
    for k, v in fmt.items():
        ref_filled = ref_filled.replace("{" + k + "}", str(v))
    m = _REMOTE_RE.match(ref_filled)
    if m and (m["repo"] or m["alias"] in ALIASES):
        repo = m["repo"] or ALIASES[m["alias"]]
        commit = _resolve_commit(repo, m["ref"])
        path = _fetch(repo=repo, commit=commit, path=m["path"])
        return ResolvedCard(ref_filled, path, {"repo": repo, "git_ref": m["ref"], "commit": commit, "path": m["path"]})
    if m:
        raise CardError(f"unknown card alias '{m['alias']}' in {ref_filled} (known: {', '.join(ALIASES)})")
    path = Path(os.path.expandvars(os.path.expanduser(ref_filled)))
    if "$" in str(path):
        raise CardError(f"undefined environment variable in card reference {ref_filled}")
    if not path.is_absolute():
        path = REPO_DIR / path
    if not path.is_file():
        raise CardError(f"card not found: {path} (from reference {ref_filled})")
    return ResolvedCard(ref_filled, path, {"path": str(path)})


def apply_patches(*, text, patches, name="card"):
    """
    User-level patches from the production config.

    patches: dict with optional keys
      replace: list of {old: ..., new: ...}; each 'old' must occur exactly once
      prepend: list of lines (or one string) put at the top
      append:  list of lines (or one string) put at the end
    """
    if not patches:
        return text
    unknown = set(patches) - {"replace", "prepend", "append"}
    if unknown:
        raise CardError(f"unknown patch keys for {name}: {sorted(unknown)}")
    for rep in patches.get("replace", []):
        n = text.count(rep["old"])
        if n != 1:
            raise CardError(f"patch for {name}: text to replace occurs {n} times (must be exactly once): {rep['old']!r}")
        text = text.replace(rep["old"], rep["new"])
    pre, post = _lines(patches.get("prepend")), _lines(patches.get("append"))
    if pre:
        text = "\n".join(pre) + "\n" + text
    if post:
        text = text.rstrip("\n") + "\n" + "\n".join(post) + "\n"
    return text


def _lines(x):
    """Normalize a patch value (None, one string, or a list of lines) to a list of lines."""
    if x is None:
        return []
    return x.splitlines() if isinstance(x, str) else list(x)


def pythia8_settings(text, settings):
    """Append Pythia8 settings; later settings override earlier ones in Pythia8."""
    lines = [f"{k} = {v}" for k, v in settings.items()]
    return text.rstrip("\n") + "\n\n! ---- set by fcc-jft-sample-production ----\n" + "\n".join(lines) + "\n"


def delphes_seed(text, seed):
    """Set the Delphes random seed (FCC-config cards hard-code 'set RandomSeed 123')."""
    new, n = re.subn(r"(?m)^\s*set\s+RandomSeed\s+\S+", f"set RandomSeed {seed}", text)
    return new if n else f"set RandomSeed {seed}\n" + text


_SIMULATE_RE = re.compile(r"(?m)^[ \t]*simulate\s*\(")


def whizard_split(text):
    """Split a Whizard card into (everything before the first 'simulate', the rest)."""
    m = _SIMULATE_RE.search(text)
    if not m:
        raise CardError("Whizard card has no 'simulate (...)' command")
    return text[:m.start()], text[m.start():]


def whizard_has_integrate(text):
    """
    True if the Whizard card has an explicit 'integrate' command,
    i.e. its integration can be done once and reused.
    """
    return re.search(r"(?m)^[ \t]*integrate\s*\(", text) is not None


def whizard_card(*, text, integration_seed, n_events=None, event_seed=None, sample=None, formats=None):
    """
    Prepare a Whizard card, for the integration only (n_events=None) or for event generation.
    Modes:
    - Integration mode: the integration seed is set at the top, and the 'simulate' part is dropped.
    - Event generation: note that the job's seed must be set at the top, before 'integrate';
      Whizard ignores a seed set later (every job would then repeat the same events).
      Because the seed is part of the grid file's MD5 check, that check is switched off
      (?check_grid_file = false), so the grids of the integration job are still reused. This is
      safe because the grids always come from the same card (see tools/whizard.integration_key).
      n_events, the sample name and the formats are set just before 'simulate'.
    """
    head, tail = whizard_split(text)
    if n_events is None:
        return f"# ---- set by fcc-jft-sample-production ----\nseed = {integration_seed}\n\n" + head
    out = (f"# ---- set by fcc-jft-sample-production ----\nseed = {event_seed}\n"
           "?check_grid_file = false   # grids were made with the integration seed\n\n" + head)
    out += "# ---- set by fcc-jft-sample-production ----\n"
    out += f"n_events = {n_events}\n$sample = \"{sample}\"\n"
    if formats:
        out += "sample_format = " + ", ".join(formats) + "\n"
        if "stdhep" in formats:
            out += '$extension_stdhep = "stdhep"\n'
    return out + "\n" + tail
