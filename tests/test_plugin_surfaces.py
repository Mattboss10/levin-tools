"""What agents and marketplaces read says the same thing everywhere: the checkers the plugin
serves (CBMC, JBMC and Kani, as README.md, action.yml and bin/ already say), a command for each
in the skill, the MCP server's four tools in the plugin's README (as the live server listed
them on 2026-12-24), and the length of the script the README promises.

Run: uv run --with pytest==9.1.1 --with pyyaml pytest tests -q"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "levin-certified-checks"
SKILL = PLUGIN / "skills" / "levin" / "SKILL.md"
CHECKERS = ("CBMC", "JBMC", "Kani")
TOOLS = ("levin_try", "levin_bug_hunt", "levin_setup", "levin_job")
# Claude's plugin directory refuses a plugin that prepares, signs or sends a cryptocurrency
# transaction, even after the user's OK (it refused 0.4.2 on 2026-12-23 for levin-sat-pay).
CRYPTO = ("usdc", "wallet", "x402", "levin-sat-pay", "levin_wallet_key", "eth_account",
          "private key", "transferwithauthorization", "blockchain")


def skill_description() -> str:
    front = SKILL.read_text().split("---\n", 2)[1]
    return next(line for line in front.splitlines() if line.startswith("description: "))


def step(number: int) -> str:
    text = SKILL.read_text()
    return text.split(f"\n{number}. ", 1)[1].split(f"\n{number + 1}. ", 1)[0]


def test_every_description_names_each_checker() -> None:
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    texts = {
        "the skill's description": skill_description(),
        "the skill's title": SKILL.read_text().split("\n# ", 1)[1].splitlines()[0],
        "marketplace.json": marketplace["description"],
        "marketplace.json, the plugin": marketplace["plugins"][0]["description"],
        "plugin.json": plugin["description"],
        "the plugin's README": (PLUGIN / "README.md").read_text().split("\n## ", 1)[0],
        "README.md": (ROOT / "README.md").read_text().split("## In Claude Code", 1)[1],
    }
    for name, text in texts.items():
        for checker in CHECKERS:
            assert checker in text, f"{name} does not name {checker}"


def test_the_keywords_name_each_checker() -> None:
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    plugin = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    for words in (marketplace["plugins"][0]["tags"], plugin["keywords"]):
        assert {"cbmc", "jbmc", "kani"} <= set(words), words


def test_the_skills_description_fits_the_listing() -> None:
    # Claude Code's skill listing cuts description and when_to_use at 1,536 characters
    # (code.claude.com/docs/en/skills, read 2026-12-24): the use case must come first.
    description = skill_description()
    assert len(description) < 1536
    assert description.startswith("description: Use when a CBMC")


def test_the_skill_gives_a_command_for_each_checker() -> None:
    first, again = step(1), step(4)
    for command in ("timeout 5 cbmc <args>", "timeout 5 jbmc <args>", "timeout 5 cargo kani"):
        assert command in " ".join(first.split()), command
    assert "`cbmc <args> --trace --external-sat-solver ./levin-sat`" in again
    assert "`jbmc <args> --trace --external-sat-solver ./levin-sat`" in again
    assert "--solver bin=<folder>/levin-sat" in again


def test_the_skill_says_where_the_reason_for_no_answer_is() -> None:
    no_answer = " ".join(step(5).split())
    assert "the last line of `./levin.log` says why" in no_answer
    assert "over the free allowance" in no_answer


def test_the_readmes_name_the_servers_tools_and_the_free_try() -> None:
    readme = (PLUGIN / "README.md").read_text()
    assert "with four tools" in readme
    for tool in TOOLS:
        assert f"`{tool}`" in readme, tool
    assert "call the `levin_try` tool" in (ROOT / "README.md").read_text()


def test_the_readme_gives_the_scripts_length() -> None:
    block = SKILL.read_text().split("```sh\n", 1)[1].split("```", 1)[0]
    lines = len(block.splitlines())
    assert f"{lines}-line shell script" in (PLUGIN / "README.md").read_text()


def test_the_plugin_never_handles_cryptocurrency() -> None:
    """Credits are bought on Levin's own page; the plugin only passes the user's key on, and
    has no step that prepares, signs or sends a payment."""
    for path in sorted(PLUGIN.rglob("*")):
        if path.is_file():
            text = path.read_text(errors="replace").lower()
            for word in CRYPTO:
                assert word not in text, f"{path.relative_to(ROOT)} mentions {word!r}"


def test_the_plugin_text_holds_only_the_commands_it_needs() -> None:
    """Claude's plugin directory refuses plugin text with install steps, shell commands,
    variables or character codes unless the plugin needs them (0.5.0, 2026-12-24). The checks
    need the checker commands and levin-sat; nothing else in the plugin carries commands."""
    readme = (PLUGIN / "README.md").read_text()
    assert "```" not in readme and "claude plugin" not in readme
    assert "export " not in (PLUGIN / "skills" / "levin" / "paying.md").read_text()
    script = SKILL.read_text().split("```sh\n", 1)[1].split("```", 1)[0]
    assert "printf" not in script and "\\n" not in script  # no character codes
