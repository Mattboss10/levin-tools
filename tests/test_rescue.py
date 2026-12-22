"""levin-rescue and levin-sat: checks that finish here never reach Levin; checks that run out
of time are re-run with Levin as their SAT solver, labelled with where they came from; when
Levin has no answer, the check runs here again with no limit, so Levin never leaves it worse
off; an interrupt stops the check; and real CBMC gets its answer through levin-sat. A
stand-in Levin answers here, with kissat or with fixed replies, and refuses comment lines as
the real one does. Real Levin and real Kani are tested on the VM.

Run: uv run --with pytest==9.1.1 --with pyyaml pytest tests -q
(CBMC and kissat: on PATH, or LEVIN_TEST_CBMC and LEVIN_TEST_KISSAT; tests that need them
are skipped without them)."""

import hashlib
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"
RESCUE = BIN / "levin-rescue"
SAT = BIN / "levin-sat"
CBMC = os.environ.get("LEVIN_TEST_CBMC") or shutil.which("cbmc")
KISSAT = os.environ.get("LEVIN_TEST_KISSAT") or shutil.which("kissat")

FAKE_CHECKER = '''#!/usr/bin/env python3
"""A stand-in checker: slow here, fast when given an external SAT solver."""
import os, subprocess, sys, tempfile, time
args = sys.argv[1:]
if os.environ.get("FAKE_ARGS_FILE"):
    with open(os.environ["FAKE_ARGS_FILE"], "a") as f:
        f.write(" ".join(args) + "\\n")
if os.environ.get("FAKE_PID_FILE"):
    with open(os.environ["FAKE_PID_FILE"], "w") as f:
        f.write(str(os.getpid()))
solver = None
if "--external-sat-solver" in args:
    solver = args[args.index("--external-sat-solver") + 1]
elif "--solver" in args:
    solver = args[args.index("--solver") + 1].removeprefix("bin=")
if solver is None:
    time.sleep(float(os.environ.get("FAKE_SECONDS_HERE", "0")))
    print("VERIFICATION SUCCESSFUL (solved here)")
    sys.exit(int(os.environ.get("FAKE_EXIT_HERE", "0")))
if os.environ.get("FAKE_FAIL_WITH_SOLVER"):
    print("ERROR: this option cannot be used with an external SAT solver")
    sys.exit(6)
fd, path = tempfile.mkstemp(suffix=".cnf")
with os.fdopen(fd, "w") as f:
    f.write("p cnf 1 2\\n1 0\\n-1 0\\n")
out = subprocess.run([solver, path], capture_output=True, text=True)
os.unlink(path)
if out.returncode not in (0, 10, 20):
    print("ERROR: the external SAT solver failed")
    sys.exit(6)
if "s UNSATISFIABLE" in out.stdout.splitlines():
    print("VERIFICATION SUCCESSFUL (solved by the external solver)")
    sys.exit(0)
print("VERIFICATION FAILED")
sys.exit(10)
'''


KEY = "lvn_" + "k" * 43  # the key the stand-in Levin's paid door knows (mode "credits")


class FakeLevin:
    """POST /v1/solve, answering as Levin does: a job line, then the solver's answer. In mode
    "credits" the free door is over its allowance and /v1/solve/paid answers for KEY."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.requests: list[tuple[str, int]] = []  # (X-Levin-Client label, formula bytes)
        self.calls: list[tuple[str, str | None]] = []  # (path, Authorization header)

    def answer(
        self, formula: bytes, path: str = "/v1/solve", authorization: str | None = None
    ) -> tuple[int, str]:
        if any(line.startswith(b"c") for line in formula.splitlines()):
            return 400, "c comment lines are not accepted: they can name your variables\n"
        job = hashlib.sha256(formula).hexdigest()
        if self.mode == "credits":
            if path == "/v1/solve":
                return 429, "c over the free allowance of 30 jobs per hour\n"
            if path == "/v1/solve/paid" and authorization == f"Bearer {KEY}":
                return 200, f"c levin job {job} unsat in 0.1 s\ns UNSATISFIABLE\n"
            return 402, "c unknown key; buy credits at https://mcp.commandersolver.com/pay\n"
        if self.mode == "busy":
            return 503, "c Levin is busy; solve locally or retry shortly\n"
        if self.mode == "allowance":
            return 429, "c over the free allowance of 30 jobs per hour\n"
        if self.mode == "unknown":
            return 200, f"c levin job {job} unknown in 1.0 s\ns UNKNOWN\n"
        if self.mode == "unsat":
            return 200, f"c levin job {job} unsat in 0.1 s\ns UNSATISFIABLE\n"
        assert KISSAT, "kissat mode needs kissat"
        path = Path(f"/tmp/fake-levin-{job}.cnf")
        path.write_bytes(formula)
        out = subprocess.run([KISSAT, "-q", str(path)], check=False, capture_output=True, text=True)
        path.unlink()
        lines = [line for line in out.stdout.splitlines() if line[:2] in ("s ", "v ")]
        outcome = {10: "sat", 20: "unsat"}.get(out.returncode, "unknown")
        return 200, f"c levin job {job} {outcome} in 0.1 s\n" + "\n".join(lines) + "\n"


@pytest.fixture
def levin(request: pytest.FixtureRequest) -> Iterator[tuple[str, FakeLevin]]:
    fake = FakeLevin(getattr(request, "param", "unsat"))

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            fake.requests.append((self.headers.get("X-Levin-Client", ""), len(body)))
            fake.calls.append((self.path, self.headers.get("Authorization")))
            status, text = fake.answer(body, self.path, self.headers.get("Authorization"))
            data = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", fake
    finally:
        server.shutdown()


@pytest.fixture
def checkers(tmp_path: Path) -> Path:
    """A folder of stand-in checkers: cbmc, jbmc, kani, cargo and cargo-kani."""
    folder = tmp_path / "checkers"
    folder.mkdir()
    for name in ("cbmc", "jbmc", "kani", "cargo", "cargo-kani"):
        path = folder / name
        path.write_text(FAKE_CHECKER)
        path.chmod(0o755)
    return folder


def no_timeout_path(tmp_path: Path) -> str:
    """A PATH with the tools the scripts use but no `timeout`, as on macOS."""
    tools = tmp_path / "tools"
    tools.mkdir()
    names = ("perl", "dirname", "basename", "mktemp", "grep", "sed", "rm", "curl", "head", "cat")
    for name in (*names, "python3"):
        found = shutil.which(name)
        assert found, name
        (tools / name).symlink_to(found)
    return str(tools)


def environment(url: str, path: str | None = None, **env: str) -> dict[str, str]:
    """This process's environment without any LEVIN_ settings, plus the given ones."""
    result = {k: v for k, v in os.environ.items() if not k.startswith("LEVIN_")}
    result.update(LEVIN_URL=url, **env)
    if path is not None:
        result["PATH"] = path
    return result


def rescue(
    tmp_path: Path, url: str, *args: str, path: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(RESCUE), *args],
        check=False,
        cwd=tmp_path,
        env=environment(url, path, **env),
        capture_output=True,
        text=True,
        timeout=120,
    )


def levin_sat(tmp_path: Path, url: str, **env: str) -> subprocess.CompletedProcess[str]:
    formula = tmp_path / "f.cnf"
    formula.write_text("p cnf 1 2\n1 0\n-1 0\n")
    return subprocess.run(
        [str(SAT), str(formula)],
        check=False,
        cwd=tmp_path,
        env=environment(url, **env),
        capture_output=True,
        text=True,
        timeout=60,
    )


def labels(fake: FakeLevin) -> list[str]:
    return [label for label, _ in fake.requests]


def test_a_check_that_finishes_here_never_reaches_levin(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    done = rescue(tmp_path, url, "--limit", "5", str(checkers / "cbmc"), "proof.c")
    assert done.returncode == 0
    assert "solved here" in done.stdout
    assert fake.requests == []


def test_the_exit_status_is_the_checks_own(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    done = rescue(tmp_path, url, "--limit", "5", str(checkers / "cbmc"), "p.c", FAKE_EXIT_HERE="10")
    assert done.returncode == 10
    assert fake.requests == []


def test_a_check_that_runs_out_of_time_is_rescued_and_labelled(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    started = time.monotonic()
    done = rescue(
        tmp_path,
        url,
        "--limit",
        "1",
        str(checkers / "cbmc"),
        "proof.c",
        FAKE_SECONDS_HERE="30",
        LEVIN_CLIENT="github-action",
    )
    assert done.returncode == 0
    assert "solved by the external solver" in done.stdout
    assert "no answer here within 1 s; asking Levin" in done.stderr
    assert "answered through Levin (1 formula" in done.stderr
    assert labels(fake) == ["github-action"]
    assert time.monotonic() - started < 25  # the slow run was stopped at the limit
    assert (tmp_path / "levin.log").read_text().startswith("c levin job ")


@pytest.mark.parametrize(
    ("levin", "reason"),
    [
        ("unknown", "unknown in 1.0 s"),
        ("busy", "Levin is busy"),
        ("allowance", "over the free allowance"),
    ],
    indirect=["levin"],
)
def test_without_an_answer_from_levin_the_check_runs_here_with_no_limit(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path, reason: str
) -> None:
    url, fake = levin
    done = rescue(
        tmp_path, url, "--limit", "1", str(checkers / "cbmc"), "p.c", FAKE_SECONDS_HERE="3"
    )
    assert done.returncode == 0, done.stderr
    assert "Levin had no answer (" in done.stderr
    assert reason in done.stderr
    assert "running the check here with no time limit" in done.stderr
    assert done.stdout.strip().endswith("solved here)")
    assert len(fake.requests) == 1


def test_an_unreachable_levin_leaves_the_check_to_run_here(tmp_path: Path, checkers: Path) -> None:
    url = closed_address()
    done = rescue(
        tmp_path, url, "--limit", "1", str(checkers / "jbmc"), "Main", FAKE_SECONDS_HERE="3"
    )
    assert done.returncode == 0, done.stderr
    assert f"no reply from {url}" in done.stderr
    assert done.stdout.strip().endswith("solved here)")


def test_a_check_that_fails_with_levin_before_any_answer_runs_here(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    done = rescue(
        tmp_path,
        url,
        "--limit",
        "1",
        str(checkers / "cbmc"),
        "p.c",
        FAKE_SECONDS_HERE="3",
        FAKE_FAIL_WITH_SOLVER="1",
    )
    assert done.returncode == 0, done.stderr
    assert "before Levin answered" in done.stderr
    assert fake.requests == []


def test_limit_zero_goes_straight_to_levin(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    done = rescue(
        tmp_path, url, "--limit", "0", str(checkers / "cbmc"), "p.c", FAKE_SECONDS_HERE="30"
    )
    assert done.returncode == 0
    assert "asking Levin" not in done.stderr
    assert labels(fake) == ["levin-rescue"]  # the default label


def test_the_limit_can_come_from_the_environment(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    done = rescue(
        tmp_path, url, str(checkers / "cbmc"), "p.c", FAKE_SECONDS_HERE="30", LEVIN_LIMIT="1"
    )
    assert done.returncode == 0
    assert "within 1 s" in done.stderr
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (["cargo", "kani", "--harness", "h", "--", "-x"], ["kani", "--harness", "h", "--solver"]),
        (["cargo-kani", "--harness", "h"], ["--harness", "h", "--solver"]),
        (["kani", "f.rs"], ["f.rs", "--solver"]),
        (["jbmc", "Main"], ["Main", "--external-sat-solver"]),
    ],
)
def test_each_checker_gets_its_own_solver_option(
    tmp_path: Path,
    levin: tuple[str, FakeLevin],
    checkers: Path,
    command: list[str],
    expected: list[str],
) -> None:
    url, _ = levin
    record = tmp_path / "args.txt"
    program, *args = command
    done = rescue(
        tmp_path, url, "--limit", "0", str(checkers / program), *args, FAKE_ARGS_FILE=str(record)
    )
    assert done.returncode == 0, done.stderr
    solver = f"bin={SAT}" if "--solver" in expected else str(SAT)
    tail = ["--", "-x"] if "--" in args else []
    assert record.read_text().split() == [*expected, solver, *tail]


def test_a_command_that_names_its_solver_runs_unchanged(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    mine = tmp_path / "my-solver"
    mine.write_text("#!/bin/sh\necho 's UNSATISFIABLE'\nexit 20\n")
    mine.chmod(0o755)
    record = tmp_path / "args.txt"
    done = rescue(
        tmp_path,
        url,
        str(checkers / "kani"),
        "f.rs",
        "--solver",
        f"bin={mine}",
        FAKE_ARGS_FILE=str(record),
    )
    assert done.returncode == 0, done.stdout
    assert "running it unchanged" in done.stderr
    assert record.read_text().split() == ["f.rs", "--solver", f"bin={mine}"]
    assert fake.requests == []


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--limit"],
        ["--limit", "soon", "cbmc"],
        ["--limit", "-1", "cbmc"],
        ["ls", "-la"],
        ["cargo", "build"],
    ],
)
def test_anything_else_is_refused(tmp_path: Path, args: list[str]) -> None:
    done = rescue(tmp_path, "http://127.0.0.1:9", *args)
    assert done.returncode == 2


def test_without_timeout_perl_keeps_the_limit(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path
) -> None:
    url, fake = levin
    started = time.monotonic()
    done = rescue(
        tmp_path,
        url,
        "--limit",
        "1",
        str(checkers / "cbmc"),
        "p.c",
        path=no_timeout_path(tmp_path),
        FAKE_SECONDS_HERE="30",
    )
    assert done.returncode == 0, done.stderr
    assert "asking Levin" in done.stderr
    assert len(fake.requests) == 1
    assert time.monotonic() - started < 25


@pytest.mark.parametrize("with_timeout", [True, False], ids=["timeout", "perl"])
def test_an_interrupt_stops_the_check_here(
    tmp_path: Path, levin: tuple[str, FakeLevin], checkers: Path, with_timeout: bool
) -> None:
    """Ctrl-C reaches every process in the terminal's foreground group; the check runs in
    its own group (so the limit can stop all of it), and must stop as well."""
    url, fake = levin
    pid_file = tmp_path / "checker.pid"
    path = None if with_timeout else no_timeout_path(tmp_path)
    env = environment(url, path, FAKE_SECONDS_HERE="60", FAKE_PID_FILE=str(pid_file))
    proc = subprocess.Popen(
        [str(RESCUE), "--limit", "60", str(checkers / "cbmc"), "p.c"],
        cwd=tmp_path,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,  # a stand-in for the terminal's foreground group
    )
    deadline = time.monotonic() + 20
    while not pid_file.exists() or not pid_file.read_text():
        assert time.monotonic() < deadline, "the checker did not start"
        time.sleep(0.05)
    checker = int(pid_file.read_text())
    os.killpg(proc.pid, signal.SIGINT)
    proc.wait(timeout=20)
    assert proc.returncode == 130
    deadline = time.monotonic() + 15
    while running(checker):
        assert time.monotonic() < deadline, "the check is still running"
        time.sleep(0.05)
    assert fake.requests == []


def test_levin_sat_alone_labels_logs_and_prints(
    tmp_path: Path, levin: tuple[str, FakeLevin]
) -> None:
    url, fake = levin
    done = levin_sat(tmp_path, url)
    assert done.returncode == 0
    assert done.stdout.splitlines()[1] == "s UNSATISFIABLE"
    assert done.stderr.startswith("levin-sat: levin job ")
    assert labels(fake) == ["cli"]
    assert (tmp_path / "levin.log").read_text().startswith("c levin job ")
    assert not list(tmp_path.glob("*.answer"))


@pytest.mark.parametrize("levin", ["busy"], indirect=True)
def test_levin_sat_without_an_answer_says_why(tmp_path: Path, levin: tuple[str, FakeLevin]) -> None:
    url, _ = levin
    status = tmp_path / "status"
    done = levin_sat(tmp_path, url, LEVIN_STATUS_FILE=str(status))
    assert done.returncode == 1
    assert done.stdout == ""  # nothing the checker could mistake for an answer
    assert "no answer from Levin: Levin is busy" in done.stderr
    assert status.read_text() == "no answer: Levin is busy; solve locally or retry shortly\n"
    assert not list(tmp_path.glob("*.answer"))
    assert subprocess.run([str(SAT)], check=False, capture_output=True).returncode == 2


PROOF = """
void harness(void) {
  int x;
  __CPROVER_assume(x > -1000 && x < 1000);
  int y = x * x;
  __CPROVER_assert(y >= 0, "a square is not negative");
#ifdef BUG
  __CPROVER_assert(y < 500000, "a planted wrong claim");
#endif
}
"""


@pytest.mark.skipif(not (CBMC and KISSAT), reason="needs cbmc and kissat")
@pytest.mark.parametrize("levin", ["kissat"], indirect=True)
@pytest.mark.parametrize(
    ("define", "expected", "status"),
    [([], "VERIFICATION SUCCESSFUL", 0), (["-DBUG"], "VERIFICATION FAILED", 10)],
)
def test_real_cbmc_gets_its_answer_through_levin_sat(
    tmp_path: Path, levin: tuple[str, FakeLevin], define: list[str], expected: str, status: int
) -> None:
    assert CBMC
    url, fake = levin
    (tmp_path / "proof.c").write_text(PROOF)
    done = rescue(tmp_path, url, "--limit", "0", CBMC, "proof.c", "--function", "harness", *define)
    assert expected in done.stdout, done.stdout + done.stderr
    assert done.returncode == status
    assert "answered through Levin" in done.stderr
    assert len(fake.requests) >= 1
    assert all(label == "levin-rescue" and size > 0 for label, size in fake.requests)


def test_the_action_puts_both_scripts_on_path() -> None:
    action = yaml.safe_load((ROOT / "action.yml").read_text())
    assert action["runs"]["using"] == "composite"
    script = action["runs"]["steps"][0]["run"]
    assert "$GITHUB_ACTION_PATH/bin" in script
    assert "LEVIN_CLIENT=github-action" in script
    assert "${{" not in script  # inputs reach the script through env, not pasted into it
    assert os.access(SAT, os.X_OK) and os.access(RESCUE, os.X_OK)


def closed_address() -> str:
    """A local address where nothing listens."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def running(pid: int) -> bool:
    """Whether a process exists and is not a zombie (a container may never reap it)."""
    ps = ["ps", "-o", "stat=", "-p", str(pid)]
    state = subprocess.run(ps, check=False, capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")
