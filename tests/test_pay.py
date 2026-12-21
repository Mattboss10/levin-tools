"""levin-sat-pay, exactly as the plugin's paying.md writes it out: the text is one whole
script; from a stand-in Levin it takes a free answer and pays nothing; over the free allowance
without a wallet it says how to pay, and pays nothing. Payments themselves are tested where the
paid door is built, and against the real one on Base's test network.

Run: uv run --with pytest==9.1.1 --with pyyaml --with httpx==0.29.0 pytest tests -q"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from test_rescue import FakeLevin, environment, levin  # noqa: F401 (levin is a fixture)

SKILL = Path(__file__).resolve().parents[1] / "plugins" / "levin-certified-checks" / "skills"
NEEDS_HTTPX = pytest.mark.skipif(importlib.util.find_spec("httpx") is None, reason="needs httpx")


def script() -> str:
    text = (SKILL / "levin" / "paying.md").read_text()
    return text.split("```python\n", 1)[1].split("\n```", 1)[0] + "\n"


def run(tmp_path: Path, url: str) -> subprocess.CompletedProcess[str]:
    saved = tmp_path / "levin-sat-pay"
    saved.write_text(script())
    formula = tmp_path / "f.cnf"
    formula.write_text("p cnf 1 2\n1 0\n-1 0\n")
    return subprocess.run(
        [sys.executable, str(saved), str(formula)],
        check=False,
        cwd=tmp_path,
        env=environment(url),  # no LEVIN_ settings: no wallet key
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_the_skill_points_to_one_whole_script() -> None:
    assert "[paying.md](paying.md)" in (SKILL / "levin" / "SKILL.md").read_text()
    source = script()
    assert source.startswith("#!/usr/bin/env -S uv run --quiet --script\n# /// script\n")
    assert 'dependencies = ["x402[httpx,evm]==2.29.0"]' in source
    compile(source, "levin-sat-pay", "exec")


@NEEDS_HTTPX
def test_a_free_answer_costs_nothing(tmp_path: Path, levin: tuple[str, FakeLevin]) -> None:
    url, fake = levin
    done = run(tmp_path, url)
    assert done.returncode == 0, done.stderr
    assert "s UNSATISFIABLE" in done.stdout.splitlines()
    assert (tmp_path / "levin.log").read_text().startswith("c levin job ")
    assert len(fake.requests) == 1


@NEEDS_HTTPX
@pytest.mark.parametrize("levin", ["allowance"], indirect=True)
def test_over_the_allowance_without_a_wallet_it_says_how_and_pays_nothing(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = run(tmp_path, url)
    assert done.returncode == 1
    assert done.stdout == ""  # the checker reads nothing as an answer
    assert "LEVIN_WALLET_KEY" in done.stderr
    assert len(fake.requests) == 1  # only the free door was asked
