from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from finsight import dashboard, parser
from finsight.config import env_truthy, load_dotenv, parse_dotenv_text, parse_env_paths
from finsight.models import Transaction
from finsight.parsers import BatchParseResult, collect_pdf_files_from_dirs

REPO_ROOT = Path(__file__).resolve().parent.parent


def _clear_finsight_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("FINSIGHT_") and key != "FINSIGHT_DISABLE_DOTENV":
            monkeypatch.delenv(key, raising=False)


def test_parse_dotenv_text_handles_quotes_escapes_comments_and_export() -> None:
    content = (
        "# Full line comment\r\n"
        "\r\n"
        'export FINSIGHT_NAME="Alice # Smith" # trailing comment\r\n'
        "FINSIGHT_STATEMENTS_DIRS='C:\\Users\\Alice\\HDFC;C:\\Users\\Alice\\ICICI' # win paths\r\n"
        'ESCAPED_VAL="line1\\nline2\\t\\"quoted\\"\\\\end"\r\n'
        "UNQUOTED_WITH_HASH=abc#123   # inline comment\r\n"
        "INVALID-KEY=ignored\r\n"
        "EMPTY_COMMENT= # blank value\r\n"
    )
    parsed = parse_dotenv_text(content)
    assert parsed["FINSIGHT_NAME"] == "Alice # Smith"
    assert parsed["FINSIGHT_STATEMENTS_DIRS"] == r"C:\Users\Alice\HDFC;C:\Users\Alice\ICICI"
    assert parsed["ESCAPED_VAL"] == 'line1\nline2\t"quoted"\\end'
    assert parsed["UNQUOTED_WITH_HASH"] == "abc#123"
    assert parsed["EMPTY_COMMENT"] == ""
    assert "INVALID-KEY" not in parsed


def test_load_dotenv_bom_and_non_override_behavior(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_finsight_env(monkeypatch)
    monkeypatch.setenv("FINSIGHT_NAME", "Existing Shell Name")
    monkeypatch.setenv("FINSIGHT_OUTPUT", "")

    env_file = tmp_path / "custom.env"
    env_file.write_bytes(
        "\ufeffFINSIGHT_NAME=Dotenv Name\r\nFINSIGHT_OUTPUT=out.html\r\nFINSIGHT_STRICT=true\r\n".encode()
    )

    loaded = load_dotenv(env_file)
    assert loaded["FINSIGHT_NAME"] == "Dotenv Name"
    # Non-empty shell env var must win over .env
    assert os.environ["FINSIGHT_NAME"] == "Existing Shell Name"
    # Empty shell env var and unset env var are populated from .env
    assert os.environ["FINSIGHT_OUTPUT"] == "out.html"
    assert env_truthy(os.environ["FINSIGHT_STRICT"]) is True

    # Explicit override=True replaces existing values
    load_dotenv(env_file, override=True)
    assert os.environ["FINSIGHT_NAME"] == "Dotenv Name"

    with pytest.raises(FileNotFoundError):
        load_dotenv(tmp_path / "does_not_exist.env")


def test_parse_env_paths_handles_semicolons_tilde_quotes_and_windows_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BANK_SUBDIR", "ICICI")

    raw = (
        ' "~/Statements/HDFC" ; ~/Statements/$BANK_SUBDIR ; '
        "'~/Statements/HDFC' ; C:\\Users\\Me\\Bank;D:\\Archive\\Cards\n"
    )
    parsed = parse_env_paths(raw)
    assert parsed == [
        str(tmp_path / "Statements" / "HDFC"),
        str(tmp_path / "Statements" / "ICICI"),
        r"C:\Users\Me\Bank",
        r"D:\Archive\Cards",
    ]


def test_collect_pdf_files_from_dirs_combines_and_deduplicates(tmp_path: Path) -> None:
    dir_a = tmp_path / "cards"
    dir_a_sub = dir_a / "2026"
    dir_b = tmp_path / "bank"
    dir_a_sub.mkdir(parents=True)
    dir_b.mkdir(parents=True)

    pdf1 = dir_a / "hdfc.pdf"
    pdf2 = dir_a_sub / "icici.pdf"
    pdf3 = dir_b / "sbi.pdf"
    pdf1.write_bytes(b"%PDF-1.4")
    pdf2.write_bytes(b"%PDF-1.4")
    pdf3.write_bytes(b"%PDF-1.4")
    (dir_a / "notes.txt").write_text("ignore", encoding="utf-8")

    # Non-recursive skips nested subdir
    non_rec = collect_pdf_files_from_dirs([str(dir_a), str(dir_b)], recursive=False)
    assert non_rec == [str(pdf1), str(pdf3)]

    # Recursive finds all and deduplicates overlapping folder references
    rec = collect_pdf_files_from_dirs([str(dir_a), str(dir_a_sub), str(dir_b)], recursive=True)
    assert rec == [str(pdf2), str(pdf1), str(pdf3)]

    with pytest.raises(FileNotFoundError):
        collect_pdf_files_from_dirs([str(dir_a), str(tmp_path / "missing")])


def test_dashboard_cli_with_env_file_demo_override_and_no_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_finsight_env(monkeypatch)
    demo_csv = REPO_ROOT / "assets" / "demo_data.csv"

    env_file = tmp_path / "run.env"
    env_out = tmp_path / "from_env" / "dash.html"
    env_file.write_text(
        f"FINSIGHT_CSV_FILE={demo_csv}\nFINSIGHT_OUTPUT={env_out}\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        ["finsight-dashboard", "--env-file", str(env_file), "--no-serve", "--no-open"],
    )
    dashboard.main()
    assert env_out.is_file()
    payload = json.loads((env_out.parent / "dashboard_data.json").read_text(encoding="utf-8"))
    assert len(payload["transactions"]) == 28

    # --demo overrides an .env configured with a nonexistent PDF directory
    _clear_finsight_env(monkeypatch)
    bad_env = tmp_path / "pdf_bad.env"
    bad_env.write_text(
        f"FINSIGHT_STATEMENTS_DIR={tmp_path / 'nonexistent_pdfs'}\nFINSIGHT_NAME=Demo User\n",
        encoding="utf-8",
    )
    demo_out = tmp_path / "demo_override" / "dash.html"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finsight-dashboard",
            "--env-file",
            str(bad_env),
            "--demo",
            "--output",
            str(demo_out),
            "--no-serve",
            "--no-open",
        ],
    )
    dashboard.main()
    assert demo_out.is_file()

    # --no-env skips CWD .env and fails cleanly when no input is provided
    _clear_finsight_env(monkeypatch)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(f"FINSIGHT_CSV_FILE={demo_csv}\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["finsight-dashboard", "--no-env", "--no-serve", "--no-open"])
    with pytest.raises(SystemExit) as exc_info:
        dashboard.main()
    assert exc_info.value.code == 2

    # --demo-if-unconfigured uses bundled demo dataset when nothing is configured
    _clear_finsight_env(monkeypatch)
    unconf_out = tmp_path / "unconfigured" / "dash.html"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finsight-dashboard",
            "--no-env",
            "--demo-if-unconfigured",
            "--output",
            str(unconf_out),
            "--no-serve",
            "--no-open",
        ],
    )
    dashboard.main()
    assert unconf_out.is_file()
    assert "demo dataset" in capsys.readouterr().out.lower()


def test_dashboard_cli_reads_multiple_dirs_from_env_and_passes_to_batch_parser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_finsight_env(monkeypatch)
    dir1 = tmp_path / "cards"
    dir2 = tmp_path / "bank"
    dir1.mkdir()
    dir2.mkdir()
    pdf1 = dir1 / "card.pdf"
    pdf2 = dir2 / "bank.pdf"
    pdf1.write_bytes(b"%PDF-1.4")
    pdf2.write_bytes(b"%PDF-1.4")

    env_file = tmp_path / "multi.env"
    env_file.write_text(
        f"FINSIGHT_STATEMENTS_DIRS={dir1};{dir2}\nFINSIGHT_NAME=TEST USER\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}

    def fake_parse_batch(pdf_files, name, password, cards_mapping=None, debug=False, strict=False):
        captured["pdf_files"] = pdf_files
        captured["name"] = name
        return BatchParseResult(
            per_file_transactions=[],
            merged_transactions=[
                Transaction(
                    date=datetime(2026, 5, 10, 12, 0),
                    description="SWIGGY ORDER",
                    points=10,
                    amount=-450.0,
                    card="Infinia (*1234)",
                    account_type="credit",
                )
            ],
            duplicates_removed=0,
            skipped_files=[],
        )

    monkeypatch.setattr(dashboard, "parse_pdf_batch", fake_parse_batch)
    out_html = tmp_path / "multi_out" / "dashboard.html"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finsight-dashboard",
            "--env-file",
            str(env_file),
            "--output",
            str(out_html),
            "--no-serve",
            "--no-open",
        ],
    )
    dashboard.main()

    assert captured["pdf_files"] == [str(pdf1), str(pdf2)]
    assert captured["name"] == "TEST USER"
    assert out_html.is_file()


def test_parser_cli_supports_multiple_dirs_and_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_finsight_env(monkeypatch)
    dir1 = tmp_path / "d1"
    dir2 = tmp_path / "d2"
    dir1.mkdir()
    dir2.mkdir()
    p1 = dir1 / "a.pdf"
    p2 = dir2 / "b.pdf"
    p1.write_bytes(b"%PDF-1.4")
    p2.write_bytes(b"%PDF-1.4")

    captured: list[tuple[list[str], str]] = []

    def fake_parse_batch(pdf_files, name, password, cards_mapping=None, debug=False, strict=False):
        captured.append((pdf_files, name))
        return BatchParseResult(
            per_file_transactions=[],
            merged_transactions=[
                Transaction(
                    date=datetime(2026, 5, 11, 9, 0),
                    description="ZOMATO",
                    points=0,
                    amount=-220.0,
                    card="ICICI (*9999)",
                    account_type="credit",
                )
            ],
            duplicates_removed=0,
            skipped_files=[],
        )

    monkeypatch.setattr(parser, "parse_pdf_batch", fake_parse_batch)

    # Repeated --dir flags
    monkeypatch.setattr(
        sys,
        "argv",
        ["finsight-parse", "--dir", str(dir1), "--dir", str(dir2), "--name", "CLI USER", "--addheaders"],
    )
    parser.main()
    stdout_cli = capsys.readouterr().out
    assert "ZOMATO" in stdout_cli
    assert captured[-1] == ([str(p1), str(p2)], "CLI USER")

    # Via --env-file
    _clear_finsight_env(monkeypatch)
    env_file = tmp_path / "parser.env"
    env_file.write_text(f"FINSIGHT_STATEMENTS_DIRS={dir1};{dir2}\nFINSIGHT_NAME=ENV USER\n", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["finsight-parse", "--env-file", str(env_file)])
    parser.main()
    _ = capsys.readouterr()
    assert captured[-1] == ([str(p1), str(p2)], "ENV USER")


def test_start_sh_help_syntax_and_end_to_end_demo_with_shim_venv(tmp_path: Path) -> None:
    start_sh = REPO_ROOT / "start.sh"
    assert start_sh.is_file()
    assert bool(os.stat(start_sh).st_mode & stat.S_IXUSR), "start.sh must be executable"

    syntax_check = subprocess.run(["bash", "-n", str(start_sh)], capture_output=True, text=True, check=False)
    assert syntax_check.returncode == 0, syntax_check.stderr

    help_res = subprocess.run([str(start_sh), "--help"], capture_output=True, text=True, check=False)
    assert help_res.returncode == 0
    assert "--ai" in help_res.stdout
    assert "--demo" in help_res.stdout

    # Build lightweight shim venv to test launcher forwarding without network pip installs
    shim_venv = tmp_path / "shim_venv"
    shim_bin = shim_venv / "bin"
    shim_bin.mkdir(parents=True)
    (shim_bin / "python").symlink_to(sys.executable)
    dash_shim = shim_bin / "finsight-dashboard"
    dash_shim.write_text(
        f'#!/usr/bin/env bash\nexec "{sys.executable}" -m finsight.dashboard "$@"\n',
        encoding="utf-8",
    )
    dash_shim.chmod(0o755)

    out_html = tmp_path / "launcher_out" / "dashboard.html"
    env = os.environ.copy()
    env["FINSIGHT_VENV_DIR"] = str(shim_venv)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")

    run_res = subprocess.run(
        [
            str(start_sh),
            "--demo",
            "--no-serve",
            "--no-open",
            "--output",
            str(out_html),
        ],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_res.returncode == 0, f"stderr:\n{run_res.stderr}\nstdout:\n{run_res.stdout}"
    assert out_html.is_file()
    assert (out_html.parent / "dashboard_data.json").is_file()


def test_windows_launchers_env_example_and_gitignore_present() -> None:
    ps1 = (REPO_ROOT / "start.ps1").read_text(encoding="utf-8")
    bat = (REPO_ROOT / "start.bat").read_text(encoding="utf-8")
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "--demo-if-unconfigured" in ps1
    assert "FINSIGHT_VENV_DIR" in ps1
    assert "--ai" in ps1

    assert "--demo-if-unconfigured" in bat
    assert "FINSIGHT_VENV_DIR" in bat
    assert "DisableDelayedExpansion" in bat

    assert "FINSIGHT_STATEMENTS_DIR=" in env_example
    assert "FINSIGHT_STATEMENTS_DIRS=" in env_example
    assert "FINSIGHT_PROMPT_PASSWORD=" in env_example

    for ignored in (".env", ".venv/"):
        assert ignored in gitignore.splitlines()
