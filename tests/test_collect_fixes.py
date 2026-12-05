from pathlib import Path

from app.intake.files import safe_filename, write_unique
from scripts import email_collector


def test_write_unique_never_overwrites(tmp_path):
    a = write_unique(tmp_path, "quote.txt", b"first")
    b = write_unique(tmp_path, "quote.txt", b"second")
    again = write_unique(tmp_path, "quote.txt", b"first")
    assert (a.name, b.name, again) == ("quote.txt", "quote_2.txt", a)
    assert a.read_bytes() == b"first" and b.read_bytes() == b"second"


def test_long_name_keeps_extension():
    name = safe_filename("x" * 200 + ".txt")
    assert len(name) == 80 and name.endswith(".txt")


def test_imap_failure_does_not_fall_back_to_sample(monkeypatch, tmp_path):
    def boom(**_):
        raise OSError("login failed")

    def forbidden(**_):
        raise AssertionError("sample data must not be used")

    monkeypatch.setattr(email_collector, "collect_quotes_from_imap", boom)
    monkeypatch.setattr(email_collector, "collect_quotes_from_sample", forbidden)
    monkeypatch.setattr("sys.argv", ["email_collector.py", "--imap", "--archive", str(tmp_path)])
    assert email_collector.main() == 1
