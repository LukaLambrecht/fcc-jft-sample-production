"""
Fast tests without generators: python3 -m pytest tests (after 'source setup.sh').
"""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jftprod import cards, config, status  # noqa: E402
from jftprod.tools import lhe  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


# --- tests for cards ---

def test_patches():
    """Replace/prepend/append patches work, and bad patches are refused."""
    text = "a = 1\nb = 2\n"
    out = cards.apply_patches(text=text, patches={"replace": [{"old": "b = 2", "new": "b = 3"}],
                                                  "prepend": "x", "append": ["y"]})
    assert out == "x\na = 1\nb = 3\ny\n"
    with pytest.raises(cards.CardError):
        cards.apply_patches(text=text, patches={"replace": [{"old": "c", "new": "d"}]})
    with pytest.raises(cards.CardError):
        cards.apply_patches(text=text, patches={"typo": []})


def test_delphes_seed():
    """The Delphes seed is replaced, or added if the card has none."""
    assert "set RandomSeed 42" in cards.delphes_seed("set RandomSeed 123\nfoo\n", 42)
    assert "123" not in cards.delphes_seed("set RandomSeed 123\n", 42)
    assert cards.delphes_seed("foo\n", 7).startswith("set RandomSeed 7\n")


def test_whizard_card():
    """Generation cards set the job seed before integrate, and can still reuse the integration grids."""
    card = "model = SM\nintegrate (proc) { iterations = 1:100 }\nsimulate (proc) { checkpoint = 100 }\n"
    integ = cards.whizard_card(text=card, integration_seed=100)
    assert "simulate" not in integ and "seed = 100" in integ
    gen = cards.whizard_card(text=card, integration_seed=100, n_events=5, event_seed=101, sample="events",
                             formats=["stdhep"])
    head, tail = cards.whizard_split(gen)
    # the job seed comes before 'integrate' (Whizard ignores seeds set later for the events),
    # with the grid MD5 check off so that the grids made with the integration seed are reused
    assert head.index("seed = 101") < head.index("integrate")
    assert "?check_grid_file = false" in head and "seed = 100" not in head
    assert integ.split("seed = 100\n", 1)[1] in head   # the rest of the integration part is unchanged
    assert "n_events = 5" in head and '$sample = "events"' in head
    assert tail.startswith("simulate")
    with pytest.raises(cards.CardError):
        cards.whizard_split("model = SM\n")


def test_local_card():
    """
    Local card references resolve relative to the repository;
    missing files and unknown aliases fail.
    """
    r = cards.resolve("cards/pythia8/p8_ee_nunuH_{channel}_ecm240.cmd", channel="Hbb")
    assert r.path == REPO / "cards/pythia8/p8_ee_nunuH_Hbb_ecm240.cmd"
    with pytest.raises(cards.CardError):
        cards.resolve("cards/does_not_exist.cmd")
    with pytest.raises(cards.CardError):
        cards.resolve("nosuchalias@main:file")


# --- tests for the production config ---

def write(tmp_path, text):
    """Write a production config into tmp_path and return its path."""
    p = tmp_path / "prod.yaml"
    p.write_text(text)
    return p


def test_config_expansion(tmp_path):
    """Channels expand into samples, with correct chunking, defaults and distinct seeds."""
    prod = config.load(write(tmp_path, """
production: t
key4hep_release: 2026-04-08
defaults: {events_per_job: 300}
samples:
  s_{channel}:
    workflow: pythia8
    channels: [A, B]
    n_events: 1000
    cards: {pythia8: "cards/{channel}.cmd"}
"""))
    assert prod.key4hep_release == "2026-04-08"
    a, b = prod.samples
    assert (a.name, a.cards["pythia8"], a.channel) == ("s_A", "cards/A.cmd", "A")
    assert a.n_chunks == 4 and [a.chunk_events(c) for c in range(4)] == [300, 300, 300, 100]
    assert a.simulation["type"] == "delphes"          # built-in default
    assert a.chunk_seed(0) != b.chunk_seed(0)
    assert len({a.chunk_seed(c) for c in range(4)} | {a.integration_seed}) == 5
    assert max(a.chunk_seed(3), b.chunk_seed(3)) < 900_000_000   # Pythia8 limit
    assert [s.name for s in prod.select(["*B"])] == ["s_B"]


@pytest.mark.parametrize("bad", [
    "samples: {s: {workflow: pythia8, n_events: 1, cards: {}, typo: 1}}",                 # unknown key
    "samples: {s: {workflow: pythia8, channels: [A], n_events: 1, cards: {}}}",          # no {channel}
    "samples: {s: {workflow: pythia8, cards: {}}}",                                        # no n_events
    "samples: {a: {workflow: x, n_events: 1, cards: {}, seed_offset: 5}, "
    "b: {workflow: x, n_events: 1, cards: {}, seed_offset: 5}}",                          # same seeds
    "defaults: {typo: 1}\nsamples: {s: {workflow: x, n_events: 1, cards: {}}}",           # typo in defaults
    "condor: {flavor: x}\nsamples: {s: {workflow: x, n_events: 1, cards: {}}}",           # typo in condor
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {crad: x}}}",          # typo in simulation
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {type: nosuchsim}}}",  # unknown type
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {type: fullsim}}}",    # no detector
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {type: fullsim, detector: XYZ}}}",
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {type: fullsim, detector: CLD}}}",  # no --cms
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: "
    "{type: fullsim, detector: CLD, reconstruction_args: [--cms, '240', --compactFile, x]}}}",  # reserved option
    "samples: {s: {workflow: x, n_events: 1, cards: {}, simulation: {type: fullsim, card: x}}}",  # Delphes key
    "samples: {s: {workflow: x, n_events: 0, cards: {}}}",                                 # no events
    "samples: {s: {workflow: x, n_events: 1, cards: {}, keep: logs}}",                     # keep not a list
    "samples: {'s_{channel}': {workflow: x, n_events: 1, cards: {}, channels: A}}",        # channels not a list
    "samples: {}",                                                                          # no samples
    "defaults: {patches: {delphes_crad: {append: x}}}\n"
    "samples: {s: {workflow: x, n_events: 1, cards: {}}}",                                 # patch role typo
    # same_events_as: unknown sample, itself, a chain, in defaults; settings it takes from the other sample
    "samples: {b: {workflow: x, n_events: 1, cards: {}, same_events_as: a}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {}, same_events_as: a}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {}}, b: {same_events_as: a}, c: {same_events_as: b}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {}}, b: {same_events_as: a, seed_offset: 7}}",
    "defaults: {same_events_as: a}\nsamples: {a: {workflow: x, n_events: 1, cards: {}}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {}}, b: {workflow: x, same_events_as: a}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {p: c}}, b: {cards: {p: c}, same_events_as: a}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {p: c}}, b: {patches: {p: {append: x}}, same_events_as: a}}",
    "samples: {a: {workflow: x, n_events: 1, cards: {}}, b: {events_per_job: 5, same_events_as: a}}",
])
def test_config_errors(tmp_path, bad):
    """Invalid configs are refused with a ConfigError."""
    with pytest.raises(config.ConfigError):
        config.load(write(tmp_path, "production: t\nkey4hep_release: x\n" + bad))


def test_same_events_as(tmp_path):
    """
    A sample with same_events_as takes the generator settings and seeds of the other sample, also
    with channels and with another simulation, number of events and simulation card patches.
    """
    prod = config.load(write(tmp_path, """
production: t
key4hep_release: x
defaults: {events_per_job: 100}
samples:
  s_{channel}:
    workflow: pythia8
    channels: [A, B]
    n_events: 1000
    cards: {pythia8: "cards/{channel}.cmd"}
    patches: {pythia8: {append: "Higgs:useBSM = off"}}
  s_{channel}_CLD:
    channels: [A, B]
    n_events: 300
    same_events_as: s_{channel}
    simulation: {type: fullsim, detector: CLD, reconstruction_args: [--cms, "240"]}
    patches: {ddsim_steering: {append: x}}
"""))
    s = {x.name: x for x in prod.samples}
    assert list(s) == ["s_A", "s_B", "s_A_CLD", "s_B_CLD"]   # the order of the config
    assert s["s_A_CLD"].same_events_as == "s_A" and s["s_A"].same_events_as is None
    a, b = s["s_A"], s["s_A_CLD"]
    assert (b.workflow, b.cards, b.events_per_job, b.n_events) == (a.workflow, a.cards, 100, 300)
    assert b.patches == a.patches | {"ddsim_steering": {"append": "x"}}
    assert [s["s_A_CLD"].chunk_seed(c) for c in range(3)] == [s["s_A"].chunk_seed(c) for c in range(3)]
    assert s["s_B_CLD"].seed_offset == s["s_B"].seed_offset != s["s_A"].seed_offset


REFERENCE = REPO / "docs" / "production-config.md"


def test_config_reference_is_complete():
    """
    docs/production-config.md mentions every accepted key, workflow, simulation type, detector,
    card role and keep entry.
    """
    from jftprod import simulation, workflows
    from jftprod.simulation import detectors
    doc = REFERENCE.read_text()
    names = (config.TOP_LEVEL_KEYS | config.SAMPLE_KEYS | set(config.CONDOR_DEFAULTS)
             | {"replace", "prepend", "append", "old", "new"} | set(detectors.DETECTORS))
    for name, wf in workflows.WORKFLOWS.items():
        names |= {name, *wf.card_roles, *wf.keepable}
    for name, sim in simulation.SIMULATIONS.items():
        names |= {name, *sim().defaults, *sim.card_keys.values()}
        for kind in sim.reads:
            names |= set(sim().keepable(kind))
    missing = sorted(n for n in names if f"`{n}`" not in doc)
    assert not missing, f"not documented in {REFERENCE.name}: {missing}"
    for alias in cards.ALIASES:
        assert f"`{alias}@" in doc


def test_config_reference_example_is_valid(tmp_path):
    """The 'Complete example' of docs/production-config.md loads and fits its workflows."""
    from jftprod import jobs
    text = REFERENCE.read_text().split("## Complete example", 1)[1]
    example = text.split("```yaml\n", 1)[1].split("```", 1)[0]
    prod = config.load(write(tmp_path, example))
    for s in prod.samples:
        jobs.check_sample(s)


def test_example_production_loads():
    """All production configs in production-configs/ load."""
    for path in (REPO / "production-configs").glob("*.yaml"):
        prod = config.load(path)
        assert prod.samples


# --- tests for status / chunk ranges ---

def test_ranges():
    """Chunk ranges are formatted and parsed correctly."""
    assert status.ranges([0, 1, 2, 5, 7, 8]) == "0-2,5,7-8"
    assert status.parse_ranges("0-2,5", 10) == [0, 1, 2, 5]
    assert status.parse_ranges("all", 3) == [0, 1, 2]
    with pytest.raises(ValueError):
        status.parse_ranges("9-10", 10)


# --- tests for LHE events ---

LHE_EVENT = """<event>
 6 1 1.0 240. 0.0078 0.118
 11 -9 0 0 0 0 0. 0. 120.0 120.0 0.000511 0. 9.
 -11 -9 0 0 0 0 0. 0. -119.0 119.0 0.000511 0. 9.
 22 1 1 0 0 0 0. 0. -1.0 1.0 0. 0. 9.
 22 1 1 0 0 0 0. 0. 0.0000001 0.0000001 0. 0. 9.
 14 1 1 2 0 0 10. 0. 50. 50.990195 0. 0. 9.
 25 1 1 2 0 0 -10. 0. 70. 120.0 125. 0. 9.
</event>
"""


def test_fix_lhe(tmp_path):
    """fix_lhe adds collinear beams that balance the outgoing momenta, and drops soft photons."""
    fin, fout = tmp_path / "in.lhe", tmp_path / "out.lhe"
    fin.write_text("<LesHouchesEvents>\n" + LHE_EVENT + LHE_EVENT + "</LesHouchesEvents>\n")
    assert lhe.fix_lhe(fin, fout) == 2
    block = fout.read_text().split("<event>")[1].split("</event>")[0].split("\n")
    lines = [line.split() for line in block if line.strip()]
    assert lines[0][0] == "5"                                  # 2 beams + 3 outgoing (soft photon dropped)
    assert [p[1] for p in lines[1:]] == ["-1", "-1", "1", "1", "1"]
    energy = sum(float(p[9]) for p in lines[3:])
    pz = sum(float(p[8]) for p in lines[3:])
    assert float(lines[1][9]) + float(lines[2][9]) == pytest.approx(energy)
    assert float(lines[1][8]) + float(lines[2][8]) == pytest.approx(pz)


def test_simulation_settings(tmp_path):
    """
    A sample switching to another simulation type does not inherit the settings of the default
    type; the detector defaults are filled in; what can be kept depends on the simulation.
    """
    from jftprod import jobs
    prod = config.load(write(tmp_path, """
production: t
key4hep_release: x
defaults:
  simulation: {card: my_card.tcl}
  patches: {delphes_card: {append: x}}
samples:
  fast: {workflow: pythia8, n_events: 1, cards: {pythia8: x}}
  full:
    workflow: pythia8
    n_events: 1
    cards: {pythia8: x}
    simulation: {type: fullsim, detector: CLD, reconstruction_args: [--cms, "240"]}
    keep: [hepmc, sim]
"""))
    fast, full = prod.samples
    assert fast.simulation["card"] == "my_card.tcl" and "delphes_card" in fast.patches
    assert "delphes_card" not in full.patches        # default patch for a card the sample does not have
    assert "card" not in full.simulation and full.simulation["geometry"].endswith("CLD_o2_v07.xml")
    assert full.all_cards()["ddsim_steering"] == "$CLDCONFIG/share/CLDConfig/cld_steer.py"
    jobs.check_sample(full)
    with pytest.raises(config.ConfigError):        # Delphes cannot keep ddsim output
        jobs.check_sample(prod.samples[0].__class__(**{**fast.__dict__, "keep": ["sim"]}))


# --- tests for output metadata ---

def test_metadata(tmp_path):
    """Metadata records cards and per-job settings, and refuses outputs made with other settings."""
    from jftprod import jobs, metadata
    (tmp_path / "p8.cmd").write_text("Beams:eCM = 240.\n")
    (tmp_path / "delphes.tcl").write_text("set RandomSeed 123\nset ExecutionPath {}\n")
    (tmp_path / "out.tcl").write_text("module EDM4HepOutput EDM4HepOutput {}\n")
    text = f"""
production: t
key4hep_release: "2026-04-08"
defaults:
  simulation: {{card: {tmp_path}/delphes.tcl, output_config: {tmp_path}/out.tcl}}
samples:
  s:
    workflow: pythia8
    n_events: 100
    events_per_job: 50
    cards: {{pythia8: {tmp_path}/p8.cmd}}
    patches: {{pythia8: {{append: ["Beams:eCM = 91.2"]}}}}
"""
    out = tmp_path / "output"

    def write_once(config_text, overwrite=False):
        """Load the config, prepare its sample, and write the metadata into the same output."""
        prod = config.load(write(tmp_path, config_text))
        sample_dir = tmp_path / "prep" / str(len(list(tmp_path.glob("prep/*"))))
        jobs.prepare_sample(production=prod, sample=prod.samples[0], sample_dir=sample_dir, output_dir=out)
        return metadata.write(production=prod, sample_dirs={"s": sample_dir}, chunks={"s": [0, 1]}, output=out,
                              mode="local run", overwrite=overwrite)

    write_once(text)
    meta = yaml.safe_load((out / "metadata" / "metadata.yaml").read_text())
    entry = meta["samples"]["s"]
    assert entry["per_job_settings"]["pythia8"] == [
        "Main:numberOfEvents = <events in the chunk>", "Random:setSeed = on", "Random:seed = <seed of the chunk>"]
    assert entry["per_job_settings"]["delphes_card"] == ["set RandomSeed <seed of the chunk>"]
    assert entry["cards"]["pythia8"]["patched"] and (out / "metadata" / entry["cards"]["pythia8"]["original_file"]).is_file()
    assert "Beams:eCM = 91.2" in (out / "metadata" / entry["cards"]["pythia8"]["file"]).read_text()
    assert (out / "metadata" / entry["production_config"]).read_text() == text
    write_once(text)                                          # same settings: accepted, one more run logged
    assert len(yaml.safe_load((out / "metadata" / "metadata.yaml").read_text())["runs"]) == 2
    changed = text.replace("91.2", "125")
    with pytest.raises(config.ConfigError):                   # other card: refused
        write_once(changed)
    write_once(changed, overwrite=True)


def test_metadata_fullsim(tmp_path):
    """The per-job ddsim settings and the simulation settings are recorded for full simulation."""
    from jftprod import jobs, metadata
    (tmp_path / "p8.cmd").write_text("Beams:eCM = 240.\n")
    (tmp_path / "steer.py").write_text("SIM = DD4hepSimulation()\n")
    (tmp_path / "geometry.xml").write_text("<lccdd/>\n")
    (tmp_path / "reco").mkdir()
    prod = config.load(write(tmp_path, f"""
production: t
key4hep_release: "2026-04-08"
samples:
  s:
    workflow: pythia8
    n_events: 100
    events_per_job: 50
    cards: {{pythia8: {tmp_path}/p8.cmd}}
    simulation:
      type: fullsim
      detector: CLD
      geometry: {tmp_path}/geometry.xml
      steering: {tmp_path}/steer.py
      reconstruction: {tmp_path}/reco
      reconstruction_args: [--cms, "240"]
"""))
    out = tmp_path / "output"
    jobs.prepare_sample(production=prod, sample=prod.samples[0], sample_dir=tmp_path / "prep", output_dir=out)
    metadata.write(production=prod, sample_dirs={"s": tmp_path / "prep"}, chunks={"s": [0, 1]}, output=out,
                   mode="local run")
    entry = yaml.safe_load((out / "metadata" / "metadata.yaml").read_text())["samples"]["s"]
    assert entry["per_job_settings"]["ddsim_steering"][:3] == [
        "SIM.numberOfEvents = <events in the chunk>", "SIM.random.seed = <seed of the chunk>",
        "SIM.meta.eventNumberOffset = <chunk * events_per_job>"]
    assert entry["simulation"]["settings"]["reconstruction_args"] == ["--cms", "240"]
    assert any("pythiaRunner" in step for step in entry["simulation"]["steps"])
