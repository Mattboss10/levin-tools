# levin-tools

Levin gives fast, certified answers to CBMC (C, C++), JBMC (Java) and Kani (Rust) checks that
are too slow for one machine. It splits the check's SAT formula across many machines, checks
every piece's answer, and returns a certified answer; your checker then prints its own
result. Only the numbered SAT formula is sent: no source code, file names or variable names.

This repository has two ways to use it. (Running AI agents rather than code checkers? See
[levin-guard](https://github.com/Mattboss10/levin-guard): proof-checked rules for agents' tool
calls, on the same proof engine.)

- **In CI: `levin-rescue`**, a GitHub Action and a small script. Checks run on your runner
  first; only a check that runs out of time is run again with Levin as its SAT solver.
- **In Claude Code: the levin-certified-checks plugin** (below).

## In CI: levin-rescue

`levin-rescue` wraps one check:

```
levin-rescue [--limit SECONDS] cbmc|jbmc|kani|cargo kani|cargo-kani ARGS...
```

1. It runs the check on this machine for up to `--limit` seconds (default 300; the action's
   default is 600). A check that finishes is done, and nothing leaves the machine.
2. A check that runs out of time is run again with `levin-sat` as its SAT solver
   (`--external-sat-solver` for CBMC and JBMC, `--solver bin=` for Kani). `levin-sat` sends
   each SAT formula to Levin and hands the answer back to the checker.
3. If Levin has no answer (busy, over the free allowance, "unknown", unreachable), the check
   runs on this machine again with no time limit, as it would have without Levin. Levin never
   leaves a check worse off; at worst it costs the limit plus Levin's time.

The exit status is always the checker's own. Wrap one check at a time (one harness, one
proof): when the limit runs out, the whole command runs again through Levin. `--limit 0`
sends a check straight to Levin. A command that already names a SAT solver runs unchanged.

### GitHub Actions

Kani, with Kani's own action (its `command` input sets what it runs):

```yaml
    steps:
      - uses: actions/checkout@v4
      - uses: Mattboss10/levin-tools@<commit>   # puts levin-rescue and levin-sat on PATH
        with:
          limit: 600                            # seconds on the runner before Levin
      - uses: model-checking/kani-github-action@v1   # the version you already use
        with:
          command: levin-rescue cargo-kani
          args: --harness my_slow_harness
```

CBMC, or any step that runs a checker itself:

```yaml
      - uses: Mattboss10/levin-tools@<commit>
      - run: levin-rescue cbmc proof.c --function harness --unwind 20
```

Pin `<commit>` to a full commit id. The scripts need `curl`, and `timeout` or `perl` (macOS
has no `timeout`; perl then keeps the limit). Their tests run on GitHub's Linux and macOS
runners on every push (`.github/workflows/test.yml`).

### What it sends, and where

Only checks that run out of time send anything. For those, `levin-sat` POSTs each numbered
SAT formula file the checker writes to `https://mcp.commandersolver.com/v1/solve` (the
action's `levin-url` input, or `LEVIN_URL`, changes the address), with one label saying
where it came from (`github-action`, `levin-rescue` or `cli`). Nothing else: no repository
name, code or names. The first line of each answer (Levin's job id and outcome) is kept in
`levin.log` in the folder the check runs from. Free within 10 checks a day per address;
beyond it, `levin-sat` goes on only with a key with credits in `LEVIN_KEY` (for a workflow, from
a repository secret), sent in an `Authorization` header to `/v1/solve/paid`.
Privacy policy: https://mcp.commandersolver.com/privacy.

## In Claude Code: the levin-certified-checks plugin

A Claude Code plugin marketplace with one plugin, **levin-certified-checks**: fast, certified
answers for CBMC (C, C++), JBMC (Java) and Kani (Rust) checks that are too slow for one
machine. The plugin sends only the numbered SAT formula your checker produces to Levin. See
[plugins/levin-certified-checks/README.md](plugins/levin-certified-checks/README.md) for what
it adds, what it sends and where, and its privacy policy. The plugin does not include the
scripts in `bin/`. Beyond the free allowance, paying is optional: credits from
https://mcp.commandersolver.com/pay in `LEVIN_KEY`, or per check (x402), both in USDC on Base:
see the plugin's README.

```
claude plugin marketplace add Mattboss10/levin-tools
claude plugin install levin-certified-checks@levin-tools
```

Then ask Claude to call the `levin_try` tool: a real certified check in 20 to 40 seconds, with
nothing to install and nothing of yours sent.

## Tests

```
uv run --with pytest==9.1.1 --with pyyaml --with httpx==0.29.0 pytest tests -q
```

A stand-in Levin answers the tests; tests that need CBMC, JBMC (with javac) or kissat are
skipped without them. GitHub's Linux runner installs CBMC and JBMC 6.11.0 for them.

MIT licensed.
