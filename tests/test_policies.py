import pytest

from app.config import Settings
from app.policies import PolicyError, load_policies

GOOD = """+++
title = "Test"
prefix = "AA"
owner = "HR"
effective = 2026-01-01
review_by = 2027-01-01
[facts.limit]
value = 1500
clause = "AA-1.1"
+++
### AA-1.1 Limit
The limit is KES 1,500 a day.
"""


def load(tmp_path, text):
    (tmp_path / "p.md").write_text(text)
    return load_policies(tmp_path)


def test_loads(tmp_path):
    assert load(tmp_path, GOOD).facts["limit"].value == 1500


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("1,500", "1,800", "does not appear"),  # policy text edited, number forgotten
        ("1,500", "21,500", "does not appear"),  # a partial match is not a match
        ("value = 1500", "value = 1800", "does not appear"),  # number edited, text forgotten
        ('clause = "AA-1.1"', 'clause = "AA-9.9"', "missing clause"),
        ("### AA-1.1", "### BB-1.1", "should start with"),
        ("The limit is KES 1,500 a day.", "", "is empty"),
        ("### AA-1.1 Limit", "Limit", "no clauses"),
        ("+++\ntitle", "title", "TOML header"),
    ],
)
def test_rejects_inconsistent_files(tmp_path, old, new, message):
    assert old in GOOD
    with pytest.raises(PolicyError, match=message):
        load(tmp_path, GOOD.replace(old, new, 1))


def test_rejects_duplicate_clause(tmp_path):
    with pytest.raises(PolicyError, match="used twice"):
        load(tmp_path, GOOD + "### AA-1.1 Again\nText.\n")


def test_empty_directory(tmp_path):
    with pytest.raises(PolicyError, match="no policy files"):
        load_policies(tmp_path)


def test_settings_reject_typos():
    with pytest.raises(ValueError, match="RETRIEVER"):
        Settings(retriever="vector")
