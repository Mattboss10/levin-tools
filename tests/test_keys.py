"""Credits: levin-sat (the repository's script and the one the skill writes out) uses a key in
LEVIN_KEY only once the free allowance is used up, at Levin's paid door, with the key in an
Authorization header that curl reads from its standard input, never from a command line; a
check paid with a credit is marked in levin.log just before the job's line, which stays last.

Run: uv run --with pytest==9.1.1 --with pyyaml --with httpx==0.29.0 pytest tests -q"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from test_rescue import (  # noqa: F401 (levin is a fixture)
    KEY,
    SAT,
    FakeLevin,
    closed_address,
    environment,
    levin,
    levin_sat,
)

SKILL = Path(__file__).resolve().parents[1] / "plugins" / "levin-certified-checks" / "skills"
PAID = ("/v1/solve/paid", f"Bearer {KEY}")
FREE = ("/v1/solve", None)


def skill_script(url: str) -> str:
    """levin-sat exactly as the skill writes it out, pointed at the stand-in Levin."""
    text = (SKILL / "levin" / "SKILL.md").read_text()
    block = text.split("```sh\n", 1)[1].split("```", 1)[0]
    lines = [line.removeprefix("   ") for line in block.splitlines()]
    source = "\n".join(lines) + "\n"
    assert source.count("https://mcp.commandersolver.com") == 1
    return source.replace("https://mcp.commandersolver.com", url)


def spying_curl(tmp_path: Path) -> tuple[str, Path]:
    """A PATH whose curl writes its command line to a file, then runs the real curl."""
    real = shutil.which("curl")
    assert real
    folder = tmp_path / "spy"
    folder.mkdir()
    seen = tmp_path / "curl-command-lines"
    spy = folder / "curl"
    spy.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{seen}"\nexec "{real}" "$@"\n')
    spy.chmod(0o755)
    return f"{folder}{os.pathsep}{os.environ['PATH']}", seen


def run_skill_script(
    tmp_path: Path, url: str, path: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    script = tmp_path / "levin-sat"
    script.write_text(skill_script(url))
    script.chmod(0o755)
    formula = tmp_path / "f.cnf"
    formula.write_text("p cnf 1 2\n1 0\n-1 0\n")
    return subprocess.run(
        [str(script), str(formula)],
        check=False,
        cwd=tmp_path,
        env=environment(url, path, **env),
        capture_output=True,
        text=True,
        timeout=60,
    )


def log_lines(tmp_path: Path) -> list[str]:
    return (tmp_path / "levin.log").read_text().splitlines()


@pytest.mark.parametrize("levin", ["credits"], indirect=True)
def test_over_the_allowance_a_key_pays_one_credit(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = levin_sat(tmp_path, url, LEVIN_KEY=KEY)
    assert done.returncode == 0, done.stderr
    assert "s UNSATISFIABLE" in done.stdout.splitlines()
    assert fake.calls == [FREE, PAID]
    log = log_lines(tmp_path)
    assert log[-2] == "c paid with one credit from LEVIN_KEY"
    assert log[-1].startswith("c levin job ")  # the job's line stays last
    assert KEY not in (tmp_path / "levin.log").read_text() + done.stderr + done.stdout


def test_while_the_free_door_answers_the_key_is_never_sent(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = levin_sat(tmp_path, url, LEVIN_KEY=KEY)
    assert done.returncode == 0
    assert fake.calls == [FREE]
    assert "paid" not in (tmp_path / "levin.log").read_text()


@pytest.mark.parametrize("levin", ["credits"], indirect=True)
def test_an_unknown_key_gets_no_answer_and_says_why(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    other = "lvn_" + "x" * 43
    done = levin_sat(tmp_path, url, LEVIN_KEY=other)
    assert done.returncode == 1
    assert done.stdout == ""  # nothing the checker could mistake for an answer
    assert "no answer from Levin: unknown key; buy credits at" in done.stderr
    assert fake.calls == [FREE, ("/v1/solve/paid", f"Bearer {other}")]
    assert not (tmp_path / "levin.log").exists()
    assert not list(tmp_path.glob("*.answer"))


@pytest.mark.parametrize("levin", ["allowance"], indirect=True)
def test_over_the_allowance_without_a_key_it_says_where_credits_are(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = levin_sat(tmp_path, url)
    assert done.returncode == 1
    assert f"a key with credits from {url}/pay in LEVIN_KEY" in done.stderr
    assert fake.calls == [FREE]


@pytest.mark.parametrize("levin", ["credits"], indirect=True)
def test_the_key_is_never_on_a_command_line(tmp_path: Path, levin: tuple[str, FakeLevin]) -> None:
    url, fake = levin
    path, seen = spying_curl(tmp_path)
    formula = tmp_path / "f.cnf"
    formula.write_text("p cnf 1 2\n1 0\n-1 0\n")
    done = subprocess.run(
        [str(SAT), str(formula)],
        check=False,
        cwd=tmp_path,
        env=environment(url, path, LEVIN_KEY=KEY),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert fake.calls == [FREE, PAID]
    assert len(seen.read_text().splitlines()) == 2
    assert KEY not in seen.read_text()
    (tmp_path / "levin.log").unlink()
    seen.unlink()
    fake.calls.clear()
    done = run_skill_script(tmp_path, url, path, LEVIN_KEY=KEY)
    assert done.returncode == 0, done.stderr
    assert fake.calls == [FREE, PAID]
    assert KEY not in seen.read_text()


@pytest.mark.parametrize("levin", ["credits"], indirect=True)
def test_the_skills_levin_sat_pays_with_a_key_over_the_allowance(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = run_skill_script(tmp_path, url, LEVIN_KEY=KEY)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[1] == "s UNSATISFIABLE"
    assert fake.calls == [FREE, PAID]
    log = log_lines(tmp_path)
    assert log[-2:-1] == ["c paid with one credit from LEVIN_KEY"]
    assert log[-1].startswith("c levin job ")
    assert not list(tmp_path.glob("*.answer"))


def test_the_skills_levin_sat_keeps_the_key_while_the_free_door_answers(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = run_skill_script(tmp_path, url, LEVIN_KEY=KEY)
    assert done.returncode == 0
    assert fake.calls == [FREE]
    assert log_lines(tmp_path) == [done.stdout.splitlines()[0]]


@pytest.mark.parametrize(
    ("levin", "reason", "hint"),
    [
        ("allowance", "over the free allowance of 10 jobs per day", True),
        ("busy", "Levin is busy; solve locally or retry shortly", False),
    ],
    indirect=["levin"],
)
def test_the_skills_levin_sat_without_an_answer_says_why(
    tmp_path: Path, levin: tuple[str, FakeLevin], reason: str, hint: bool
) -> None:
    """The agent reads the reason where step 5 of the skill sends it (the last line of
    levin.log) and in the checker's output (stderr); the checker reads nothing on stdout."""
    url, fake = levin
    done = run_skill_script(tmp_path, url)
    assert done.returncode == 1
    assert done.stdout == ""  # nothing the checker could mistake for an answer
    assert fake.calls == [FREE]
    line = f"c no answer from Levin: {reason}"
    assert log_lines(tmp_path) == [line]
    assert line in done.stderr.splitlines()
    assert (f"a key with credits from {url}/pay in LEVIN_KEY" in done.stderr) is hint
    assert not list(tmp_path.glob("*.answer"))


@pytest.mark.parametrize("levin", ["credits"], indirect=True)
def test_the_skills_levin_sat_with_an_unknown_key_says_why(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = run_skill_script(tmp_path, url, LEVIN_KEY="lvn_" + "x" * 43)
    assert done.returncode == 1
    assert done.stdout == ""
    assert log_lines(tmp_path)[-1].startswith("c no answer from Levin: unknown key")
    assert "paid with one credit" not in (tmp_path / "levin.log").read_text()
    assert "a key with credits from" not in done.stderr  # the user already has a key


def test_the_skills_levin_sat_without_a_reply_says_so(tmp_path: Path) -> None:
    url = closed_address()
    done = run_skill_script(tmp_path, url)
    assert done.returncode == 1
    assert done.stdout == ""
    assert log_lines(tmp_path) == ["c no answer from Levin: no reply (HTTP 000)"]


def test_agents_are_told_to_leave_keys_to_the_user() -> None:
    paying = (SKILL / "levin" / "paying.md").read_text()
    assert "https://mcp.commandersolver.com/pay" in paying
    assert "Never ask for either key, print it, write it to a file or put it in a command" in paying
    assert "LEVIN_KEY" in (SKILL / "levin" / "SKILL.md").read_text()
