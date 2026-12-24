"""One contract for both copies of Levin's client: bin/levin-sat and the levin-sat the skill
writes out (SKILL.md). For each reply of the stand-in Levin:

1. stdout holds Levin's answer (with its `s` line) or nothing: never an error the checker
   could read as solver output;
2. the exit status is 0 only when stdout holds an answer;
3. without a sat or unsat answer, the reason is in the checker's output (stderr) or, for an
   "unknown" answer, at least in levin.log;
4. after a sat or unsat answer, levin.log ends with the job's line;
5. the skill's copy also leaves the reason as the last line of levin.log, where step 5 of the
   skill tells the agent to look.

Allowed differences: only bin/levin-sat sends a client label, reads LEVIN_URL and writes a
status file (for levin-rescue); bin/levin-sat counts "unknown" as no answer.

Run: uv run --with pytest==9.1.1 --with pyyaml pytest tests -q"""

import subprocess
from pathlib import Path

import pytest
from test_keys import skill_script
from test_rescue import KEY, SAT, FakeLevin, closed_address, environment, levin  # noqa: F401

CLIENTS = ("bin", "skill")
REASONS = {
    "unknown": "unknown",
    "busy": "Levin is busy",
    "allowance": "over the free allowance",
    "unknown-key": "unknown key",
    "unreachable": "Levin",
}
MODES = ("unsat", "unknown", "busy", "allowance", "credits", "unknown-key", "unreachable")
FAKE_MODE = {"unknown-key": "credits", "unreachable": "unsat"}


def run_client(
    tmp_path: Path, client: str, url: str, **env: str
) -> subprocess.CompletedProcess[str]:
    formula = tmp_path / "f.cnf"
    formula.write_text("p cnf 1 2\n1 0\n-1 0\n")
    if client == "bin":
        argv = [str(SAT), str(formula)]
    else:
        saved = tmp_path / "levin-sat"
        saved.write_text(skill_script(url))
        saved.chmod(0o755)
        argv = [str(saved), str(formula)]
    return subprocess.run(
        argv,
        check=False,
        cwd=tmp_path,
        env=environment(url, **env),
        capture_output=True,
        text=True,
        timeout=60,
    )


def cases() -> list[object]:
    return [
        pytest.param(client, mode, FAKE_MODE.get(mode, mode), id=f"{client}-{mode}")
        for client in CLIENTS
        for mode in MODES
    ]


@pytest.mark.parametrize(("client", "mode", "levin"), cases(), indirect=["levin"])
def test_every_client_keeps_the_contract(
    tmp_path: Path, levin: tuple[str, FakeLevin], client: str, mode: str
) -> None:
    url, _ = levin
    env = {}
    if mode == "credits":
        env["LEVIN_KEY"] = KEY
    if mode == "unknown-key":
        env["LEVIN_KEY"] = "lvn_" + "x" * 43
    if mode == "unreachable":
        url = closed_address()
    done = run_client(tmp_path, client, url, **env)
    log_file = tmp_path / "levin.log"
    log = log_file.read_text().splitlines() if log_file.exists() else []
    s_lines = [line for line in done.stdout.splitlines() if line.startswith("s ")]

    # 1 and 2: stdout is an answer or nothing; exit 0 only with an answer.
    assert done.stdout == "" or s_lines, done.stdout
    assert (done.returncode == 0) == bool(s_lines), (done.returncode, done.stdout, done.stderr)

    answered = s_lines in (["s SATISFIABLE"], ["s UNSATISFIABLE"])
    if mode in ("unsat", "credits"):
        # 4: an answer, with the job's line last in levin.log.
        assert answered, done.stdout + done.stderr
        assert log and log[-1].startswith("c levin job "), log
        return

    # 3: no sat or unsat answer, and the reason is visible.
    assert not answered
    reason = REASONS[mode]
    if mode == "unknown":
        assert reason in done.stderr or (log and reason in log[-1]), (done.stderr, log)
    else:
        assert reason in done.stderr, done.stderr

    # 5: the skill's copy leaves the reason last in levin.log.
    if client == "skill":
        assert log and reason in log[-1], log
    assert not list(tmp_path.glob("*.answer"))
