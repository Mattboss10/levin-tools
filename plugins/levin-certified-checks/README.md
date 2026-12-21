# Levin Certified Checks for Claude Code

Levin gives fast, certified answers to formal-verification checks that are too slow for one
machine. CBMC (C, C++) and Kani (Rust) turn a check into a SAT formula; Levin splits that
formula across many machines that solve the pieces at once, checks every piece's answer (a
bug directly, and a "no bug" proof with a formally verified proof checker), and returns a
certified answer. Your checker then prints its own result, as it would with a local solver.

## What this plugin adds

- **The `levin` MCP server** at `https://mcp.commandersolver.com/mcp`, with two tools:
  `levin_setup` (how to use Levin with your checker) and `levin_job` (a job's record: time,
  number of pieces, fingerprints of the checked proofs).
- **A skill** that tells Claude when and how to use Levin: only after a 5-second local try,
  and only after you agree to send the formula. The skill contains, written out in full, a
  9-line shell script, `levin-sat`, that Claude saves in your project folder (and shows you)
  for your checker to call as its external SAT solver. Claude never runs anything the server
  sends back; the server's replies are answers to read.
- **Paying per check, only if you choose it** (`paying.md`, next to the skill): once the free
  allowance is used up, Claude can save `levin-sat-pay`, a Python script also written out in
  full, in place of `levin-sat`. It asks you first, and never handles your wallet's key.

The plugin itself contains no scripts or programs: only the MCP server's address, the
skill (two text files), this README and the licence.

## What it sends, and where

`levin-sat` sends **only the numbered SAT formula file** that your checker hands it, by
HTTPS POST to `https://mcp.commandersolver.com/v1/solve`, and prints the answer for the
checker. CBMC and Kani give an external solver only numbered clauses: no source code, file
names or variable names. Formulas with comment lines are refused, so names cannot leak by
accident. The script also appends the answer's first line (the job id and outcome) to
`levin.log` in the folder you run the check from. Nothing else is read, sent or stored on
your machine. Privacy policy: https://mcp.commandersolver.com/privacy. Usage figures:
https://mcp.commandersolver.com/stats.

Free within an hourly allowance per client (30 checks an hour). If Levin is busy or has no
answer in time, the skill has Claude run the check locally instead.

## Paying per check (optional)

Beyond the free allowance, a check can be paid for: 0.10 USD in USDC per check that Levin
answers (sat or unsat), with the x402 protocol. Nothing is charged for "unknown", busy, a
refused formula or one over the size limit, and `levin-sat-pay` never signs more than
`LEVIN_MAX_PRICE` (default 0.25 USD) for one check. **For now this runs on Base Sepolia,
Base's test network, with test USDC, which has no value** (free at https://faucet.circle.com);
real USDC on Base will replace it, and this README will say so first.

What paying sends and keeps: `levin-sat-pay` sends the same numbered formula, first to
`/v1/solve`; once the free allowance is used up, to
`https://mcp.commandersolver.com/v1/solve/paid` with a payment signed by your wallet. The
wallet's key stays on your machine, in `LEVIN_WALLET_KEY`, which you set yourself; only the
signature is sent. Levin then sees the wallet's public address, and keeps, for each paid check,
the job id, the wallet's address, the amount and the transaction. The payment is also public on
the blockchain. It identifies the wallet, not you. Use a wallet only for this, holding only a few
dollars.

## Requirements

CBMC or Kani installed on your machine, and `curl`. To pay per check: uv
(https://docs.astral.sh/uv/) and a wallet (for now holding test USDC on Base Sepolia).

## Install

```
claude plugin marketplace add Mattboss10/levin-tools
claude plugin install levin-certified-checks@levin-tools
```

## License

MIT, see [LICENSE](LICENSE).
