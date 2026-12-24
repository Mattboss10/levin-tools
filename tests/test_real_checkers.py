"""The levin-sat the skill writes out, with real checkers, exactly as step 4 of the skill runs
them: CBMC and JBMC take its answer, and when Levin has no answer the reason shows in the
checker's own output and as the last line of levin.log (step 5). The stand-in Levin's fixed
replies stand for Levin's engine, so no solver is needed. Skipped without the checkers;
GitHub's Linux runner installs CBMC and JBMC 6.11.0 (.github/workflows/test.yml).

Run: uv run --with pytest==9.1.1 --with pyyaml --with httpx==0.29.0 pytest tests -q"""

import shutil
import subprocess
from pathlib import Path

import pytest
from test_keys import skill_script
from test_rescue import PROOF, FakeLevin, environment, levin  # noqa: F401 (levin is a fixture)

CBMC = shutil.which("cbmc")
JBMC = shutil.which("jbmc")
JAVAC = shutil.which("javac")
NEEDS_CBMC = pytest.mark.skipif(not CBMC, reason="needs cbmc")
NEEDS_JBMC = pytest.mark.skipif(not (JBMC and JAVAC), reason="needs jbmc and javac")
NO_ANSWER = [("allowance", "over the free allowance"), ("busy", "Levin is busy")]

JAVA = """public class Square {
  public static void check(int x) {
    if (x > -1000 && x < 1000) {
      int y = x * x;
      assert y >= 0 : "a square is not negative";
    }
  }
}
"""


def check(tmp_path: Path, url: str, checker: str) -> subprocess.CompletedProcess[str]:
    """The skill's levin-sat saved next to the check, then step 4's command."""
    saved = tmp_path / "levin-sat"
    saved.write_text(skill_script(url))
    saved.chmod(0o755)
    if checker == "cbmc":
        (tmp_path / "proof.c").write_text(PROOF)
        argv = [str(CBMC), "proof.c", "--function", "harness"]
    else:
        (tmp_path / "Square.java").write_text(JAVA)
        subprocess.run([str(JAVAC), "-g", "Square.java"], cwd=tmp_path, check=True, timeout=120)
        argv = [str(JBMC), "Square.check:(I)V"]
    return subprocess.run(
        [*argv, "--trace", "--external-sat-solver", "./levin-sat"],
        check=False,
        cwd=tmp_path,
        env=environment(url),
        capture_output=True,
        text=True,
        timeout=300,
    )


def last_log_line(tmp_path: Path) -> str:
    return (tmp_path / "levin.log").read_text().splitlines()[-1]


@NEEDS_CBMC
@pytest.mark.parametrize("levin", ["unsat"], indirect=True)
def test_real_cbmc_takes_the_answer(tmp_path: Path, levin: tuple[str, FakeLevin]) -> None:
    url, fake = levin
    done = check(tmp_path, url, "cbmc")
    assert "VERIFICATION SUCCESSFUL" in done.stdout, done.stdout + done.stderr
    assert done.returncode == 0
    assert last_log_line(tmp_path).startswith("c levin job ")
    assert fake.requests  # CBMC asked Levin


@NEEDS_CBMC
@pytest.mark.parametrize(("levin", "reason"), NO_ANSWER, indirect=["levin"])
def test_real_cbmc_shows_why_levin_had_no_answer(
    tmp_path: Path, levin: tuple[str, FakeLevin], reason: str
) -> None:
    url, _ = levin
    done = check(tmp_path, url, "cbmc")
    assert "VERIFICATION SUCCESSFUL" not in done.stdout
    assert done.returncode != 0
    assert reason in done.stdout + done.stderr  # in the checker's own output
    assert reason in last_log_line(tmp_path)  # where step 5 of the skill looks


@NEEDS_JBMC
@pytest.mark.parametrize("levin", ["unsat"], indirect=True)
def test_real_jbmc_takes_the_answer(tmp_path: Path, levin: tuple[str, FakeLevin]) -> None:
    url, fake = levin
    done = check(tmp_path, url, "jbmc")
    assert "VERIFICATION SUCCESSFUL" in done.stdout, done.stdout + done.stderr
    assert done.returncode == 0
    assert last_log_line(tmp_path).startswith("c levin job ")
    assert fake.requests  # JBMC asked Levin


@NEEDS_JBMC
@pytest.mark.parametrize(("levin", "reason"), NO_ANSWER, indirect=["levin"])
def test_real_jbmc_shows_why_levin_had_no_answer(
    tmp_path: Path, levin: tuple[str, FakeLevin], reason: str
) -> None:
    url, _ = levin
    done = check(tmp_path, url, "jbmc")
    assert "VERIFICATION SUCCESSFUL" not in done.stdout
    assert reason in done.stdout + done.stderr
    assert reason in last_log_line(tmp_path)
