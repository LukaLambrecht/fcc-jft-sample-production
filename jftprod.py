#!/usr/bin/env python3

"""
fcc-jft-sample-production: generate EDM4HEP samples for FCC-ee jet flavour tagging.

Commands (run 'python3 jftprod.py <command> -h' for the options of each):

  inspect  CONFIG               see the details of a production configuration
  card     REF                  resolve a reference to a central generator or delphes card and print it
  run      CONFIG -o OUTPUT     run jobs interactively (default: first chunk of every sample in the config)
  submit   CONFIG -o OUTPUT     submit jobs to HTCondor as a DAG (default: all chunks of every sample in the config)
  status   CONFIG -o OUTPUT     show which chunks are done; 'submit --missing' submits the rest

Set up the environment first with 'source setup.sh'.
"""

import argparse
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from jftprod import config, cards, jobs, simulation, status  # noqa: E402


# --- generic helper functions ---

def check_environment(release=None, fatal=True):
    """
    Check that key4hep is set up (exit if not, when fatal), and warn if its release differs from
    the provided one (optional, e.g. the one set in the production config).
    """
    stack = os.environ.get("KEY4HEP_STACK", "")
    if not stack:
        msg = "Key4hep is not set up; run 'source setup.sh' first."
        if fatal: sys.exit(msg)
        print(f"WARNING: {msg}")
        return
    m = re.search(r"/releases/(\d{4}-\d{2}-\d{2})/", stack)
    if release and m and m[1] != release:
        print(f"WARNING: the production asks for key4hep release {release}, but {m[1]} is set up.")


def output_of(args, prod):
    """
    Return the output directory: either -o/--output provided as argument,
    or else the default 'output:' from the production config.
    Local paths are made absolute.
    """
    out = args.output or prod.output
    if not out:
        msg = "No output directory: give -o/--output (or 'output:' in the production config)."
        sys.exit(msg)
    if not out.startswith("root://"):
        out = str(Path(out).expanduser().resolve())
    return out


def chunk_selection(*, prod, args, default):
    """
    Return {Sample: [chunks]} for the samples selected with -s and the chunks given with -c
    (or the default, if not explicitly provided).
    """
    samples = prod.select(args.sample)
    spec = args.chunks or default
    try:
        return {s: status.parse_ranges(spec, s.n_chunks) for s in samples}
    except ValueError as e:
        sys.exit(f"--chunks: {e}")


# --- commands ---

def cmd_inspect(args):
    """
    'inspect': print a production configuration, with samples, chunks, seeds, and cards.
    """
    prod = config.load(args.config)
    print(f"Production {prod.name}, key4hep {prod.key4hep_release}, output {prod.output or '(give with -o)'}\n")
    for s in prod.select(args.sample):
        print(f"{s.name}\n    workflow {s.workflow}, {s.n_events} events = {s.n_chunks} chunks of "
              f"{s.events_per_job}, seeds {s.chunk_seed(0)}..{s.chunk_seed(s.n_chunks - 1)}"
              + (f", keep {s.keep}" if s.keep else "")
              + (f"\n    same generated events as {s.same_events_as}" if s.same_events_as else ""))
        sim = simulation.get(s.simulation["type"])
        other = [f"{k} {v}" for k, v in s.simulation.items() if k != "type" and k not in sim.card_keys]
        print(f"    simulation {sim.name}" + (": " + ", ".join(other) if other else ""))
        for role, ref in s.all_cards().items():
            print(f"    {role:22s} {ref}" + ("   (patched)" if role in s.patches else ""))
        if args.cards:
            with tempfile.TemporaryDirectory() as tmp:
                info = jobs.prepare_sample(production=prod, sample=s, sample_dir=tmp, output_dir="/dev/null")
                for role, f in info["cards"].items():
                    if role in args.cards or "all" in args.cards:
                        origin = info["card_provenance"][role]
                        print(f"\n---------------- {role}: {origin}\n" + (Path(tmp) / "cards" / f).read_text())
        print()


def cmd_card(args):
    """
    'card': resolve one card reference and print where it comes from and its content.
    """
    r = cards.resolve(args.ref)
    print(f"# {r.origin}\n# local file: {r.path}\n")
    print(r.path.read_text())


def cmd_run(args):
    """
    'run': run the selected jobs on this machine, in local scratch.
    """
    from jftprod import local
    prod = config.load(args.config)
    check_environment(prod.key4hep_release)
    out = output_of(args, prod)
    chunks = chunk_selection(prod=prod, args=args, default="0")
    scratch = Path(args.workdir or jobs.scratch_root()).resolve() / prod.name
    workroot = scratch / time.strftime("%Y%m%d-%H%M%S")
    if str(workroot).startswith("/eos/"):
        sys.exit(f"work directory {workroot} is on EOS; use local disk (see --workdir)")
    ok = local.run(production=prod, chunks=chunks, output=out, workroot=workroot, events=args.events,
                   n_parallel=args.jobs, keep_workdir=args.keep_workdir, integration_cache=scratch / "integrations",
                   overwrite_metadata=args.overwrite_metadata)
    print(f"output: {out}")
    sys.exit(0 if ok else 1)


def cmd_submit(args):
    """
    'submit': prepare a submission directory and submit the selected (or missing) jobs to
    HTCondor as a DAG.
    """
    from jftprod import condor
    prod = config.load(args.config)
    out = output_of(args, prod)
    if args.missing:
        if args.chunks:
            sys.exit("--missing and --chunks cannot be combined")
        if out.startswith("root://"):
            sys.exit("--missing needs the output as a local (/eos/...) path")
        chunks = status.report(production=prod, samples=prod.select(args.sample), output=out, check_events=args.check)
        if not chunks:
            print("nothing to submit: all chunks are done")
            return
    else:
        chunks = chunk_selection(prod=prod, args=args, default="all")
    submit_dir = args.submit_dir or Path(os.environ.get("JFT_SUBMIT_DIR", Path.home() / "jft-submissions")) \
        / prod.name / time.strftime("%Y%m%d-%H%M%S")
    condor.submit(production=prod, chunks=chunks, output=out, submit_dir=submit_dir, dry_run=args.dry_run,
                  max_idle=args.max_idle, overwrite_metadata=args.overwrite_metadata)


def cmd_status(args):
    """
    'status': print which chunks of each sample exist in the output directory.
    """
    prod = config.load(args.config)
    out = output_of(args, prod)
    if out.startswith("root://"):
        sys.exit("status needs the output as a local (/eos/...) path")
    status.report(production=prod, samples=prod.select(args.sample), output=out, check_events=args.check)


def cmd_job(args):
    """
    Internal: run one job (used by condor; also handy to rerun a job by hand).
    """
    check_environment()
    workdir = Path(args.workdir or "work").resolve()
    jobs.run_job(sample_dir=args.sample_dir, chunk=args.chunk, workdir=workdir, use_xrootd=args.xrootd)
    jobs.clean(workdir)


def cmd_integrate(args):
    """
    Internal: do the integration grid once for a sample (used by condor).
    """
    check_environment()
    workdir = Path(args.workdir or "work_integration").resolve()
    jobs.run_integration(sample_dir=args.sample_dir, workdir=workdir, tarball=Path(args.output).resolve())
    jobs.clean(workdir)


def main():
    """
    Parse the command line and run the chosen command.
    """
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, output=True):
        """
        Add the arguments shared by most commands: the config, sample selection and (optionally)
        the output.
        """
        sp.add_argument("config", help="production config (YAML), e.g. production-configs/example_nunuH_ecm240.yaml")
        sp.add_argument("-s", "--sample", nargs="+", help="sample names or glob patterns (default: all)")
        if output:
            sp.add_argument("-o", "--output", help="output directory; files go to <output>/<sample>/<sample>_<chunk>.root")

    sp = sub.add_parser("inspect", help="list samples, chunks, seeds and cards")
    common(sp, output=False)
    sp.add_argument("--cards", nargs="+", metavar="ROLE",
                    help="also print the final cards of these roles (or 'all'), as jobs get them (before per-job settings)")
    sp.set_defaults(func=cmd_inspect)

    sp = sub.add_parser("card", help="resolve a card reference and print the card")
    sp.add_argument("ref", help="e.g. fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl")
    sp.set_defaults(func=cmd_card)

    sp = sub.add_parser("run", help="run jobs interactively")
    common(sp)
    sp.add_argument("-c", "--chunks", help="chunks to run, e.g. '0', '0-9,12' or 'all' (default: 0)")
    sp.add_argument("-n", "--events", type=int, help="override the number of events per job (for quick tests)")
    sp.add_argument("-j", "--jobs", type=int, default=1, help="number of jobs to run in parallel (default 1)")
    sp.add_argument("--workdir", help="scratch directory (default: $JFT_WORKDIR, $TMPDIR or /tmp/$USER)")
    sp.add_argument("--keep-workdir", action="store_true", help="keep the work directory of successful jobs")
    sp.add_argument("--overwrite-metadata", action="store_true",
                    help="write even if the output already has these samples made with other settings")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("submit", help="submit jobs to HTCondor")
    common(sp)
    sp.add_argument("-c", "--chunks", help="chunks to submit, e.g. '0-99' (default: all)")
    sp.add_argument("--missing", action="store_true", help="only submit chunks that are not in the output yet")
    sp.add_argument("--check", action="store_true", help="with --missing: also resubmit files with the wrong number of events")
    sp.add_argument("--submit-dir", help="submission directory, not on EOS (default: ~/jft-submissions/<production>/<time>, "
                                         "or under $JFT_SUBMIT_DIR)")
    sp.add_argument("--max-idle", type=int, help="maximum number of idle jobs DAGMan keeps in the queue")
    sp.add_argument("--dry-run", action="store_true", help="write everything, but do not submit")
    sp.add_argument("--overwrite-metadata", action="store_true",
                    help="write even if the output already has these samples made with other settings")
    sp.set_defaults(func=cmd_submit)

    sp = sub.add_parser("status", help="show which chunks are done")
    common(sp)
    sp.add_argument("--check", action="store_true", help="open each file and check its number of events (slower)")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("job", help=argparse.SUPPRESS)
    sp.add_argument("sample_dir")
    sp.add_argument("--chunk", type=int, required=True)
    sp.add_argument("--xrootd", action="store_true", help="copy outputs with xrdcp")
    sp.add_argument("--workdir")
    sp.set_defaults(func=cmd_job)

    sp = sub.add_parser("integrate", help=argparse.SUPPRESS)
    sp.add_argument("sample_dir")
    sp.add_argument("--output", required=True)
    sp.add_argument("--workdir")
    sp.set_defaults(func=cmd_integrate)

    args = p.parse_args()
    try:
        args.func(args)
    except (config.ConfigError, cards.CardError) as e:
        sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
