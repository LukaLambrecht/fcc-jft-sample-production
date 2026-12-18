# Tests

Fast unit tests of the code in `jftprod/`.
They run no generators and need no network or EOS, and finish in about a second.

## When to run them

- After every change to the code, the production configs or `docs/production-config.md`,
  (preferably before committing...).
- After pulling changes from others.

They are intended to catch mistakes that might otherwise take a long time to notice, for example:

- random seeds that repeat between chunks or samples,
  or a Whizard seed that does not reach the event generation step;
- samples with `same_events_as` that could get other generated events than the sample they name
  (other generator settings or seeds);
- card patches that are applied wrongly or silently do nothing;
- invalid or mistyped production configs that are no longer refused;
- simulation settings that mix between types (e.g. Delphes defaults ending up in a full
  simulation sample), or `keep` entries that the simulation cannot produce;
- wrong LHE rewriting (`fix_lhe`);
- metadata that no longer accurately reflect the settings,
  or that allows samples made with different settings to mix in one output directory;
- `docs/production-config.md` falling out of sync with the code.

## How to run them

From the repository root:

```bash
source setup.sh
python3 -m pytest tests            # all tests
python3 -m pytest tests -k seed    # only tests whose name contains 'seed'
python3 -m pytest tests -x -v      # stop at the first failure, show each test
```

## What they do not cover

Running Whizard, Pythia8, Delphes, ddsim and the reconstruction, and HTCondor. Check those with a short interactive run
of the samples concerned before a production, and look at the result:

```bash
python3 jftprod.py run <config> -o /tmp/$USER/jft-check -s '<samples>' -c 0-1 -n 200 -j 4
python3 validation/validate_edm4hep.py /tmp/$USER/jft-check/*/*.root
```

Running two chunks (`-c 0-1`) also shows whether different chunks really contain different events.

## Adding tests

Add a `test_<what>` function, with a docstring saying what it checks, to `test_basics.py`
(or to a new `test_<topic>.py` file).
Keep the tests fast and independent of generators, network and EOS.
When you fix a bug, add a test that would have caught it.
