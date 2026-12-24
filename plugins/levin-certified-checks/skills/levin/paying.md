# Credits (optional)

Read this only when Levin's free allowance is used up and the user wants to keep using Levin
rather than run the check here. The allowance is 10 checks a day per address; beyond it Levin
answers "over the free allowance", the checker reports an error about its SAT solver, and the
last line of `levin.log` reads `c no answer from Levin: over the free allowance ...`. Credits
are never needed: without them, run the check here, as step 5 of the skill says.

## How credits work

- The user buys a key with credits (`lvn_...`) themselves at https://mcp.commandersolver.com/pay,
  which shows the prices and how to pay. This plugin never buys, pays or signs anything.
- The user puts the key, themselves, in the environment Claude Code runs in as `LEVIN_KEY` (for
  example `export LEVIN_KEY=...` in their own terminal before starting Claude Code).
- Nothing else to install: `levin-sat` (step 3 of the skill) uses the key by itself, and only
  once the free allowance is used up. Each check Levin answers (sat or unsat) uses one credit;
  "unknown", busy or a refused formula cost nothing. `levin.log` then shows
  `c paid with one credit from LEVIN_KEY` just before the job's line. The page shows a key's
  credits left.

## Tell the user first, and ask for their OK

- A credit pays for one check Levin answers, at the price the page shows (0.10 USD a check in
  packs of 50 or 200), never for "unknown", busy, a refused formula or one over the size limit.
- Levin keeps a fingerprint of the key, never the key itself. The formula goes exactly as
  without a key: only the numbered formula.

## The key is the user's

Never ask for the key, print it, write it to a file or put it in a command. If the user pastes
it into the chat, tell them: anyone who sees a credits key can spend its credits.
