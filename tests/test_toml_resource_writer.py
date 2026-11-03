"""Legacy resource writes refuse stale dates and prospective invalid TOML.

Removing a date after planning must not be mistaken for a resource that never
had one. These controls are intentionally format-independent of the later
Yapyon writer: the pre-existing safety defect has its own test/commit boundary.
"""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime

import pytest

from kinemata.claims import Verification
from kinemata.confirm import ConfirmError, dating, redate
from kinemata.resources import declared

NOW = datetime(2026, 9, 10, 12, 0, 0, tzinfo=UTC)
DAY = NOW.date().isoformat()


def planned(tmp_path, *, existing=True, ending="\n", final_newline=True):
    (tmp_path / "README.md").write_text("front page\n")
    body = '# list\n[[resource]]\npath = "README.md" # path comment\n'
    body += 'confirmed = "2020-01-01" # date comment\n' if existing else ''
    body += 'note = "front" # note comment\n'
    if not final_newline:
        body = body.removesuffix("\n")
    source = tmp_path / "resources.toml"
    source.write_bytes(body.replace("\n", ending).encode())
    row = {"path": "README.md", "note": "front"}
    if existing:
        row["confirmed"] = "2020-01-01"
    entries = declared([row], root=tmp_path, where=str(source))
    listing = dating(entries, Verification(), source=source, when=NOW)
    return source, listing


def test_a_removed_old_date_is_refused_instead_of_inserted_as_a_first_date(tmp_path):
    source, listing = planned(tmp_path)
    altered = source.read_bytes().replace(b'confirmed = "2020-01-01" # date comment\n', b'')
    source.write_bytes(altered)
    with pytest.raises(ConfirmError, match="no longer reads"):
        redate(listing)
    assert source.read_bytes() == altered
    assert DAY.encode() not in source.read_bytes()


def test_prospective_toml_is_parsed_before_writing(tmp_path):
    source, listing = planned(tmp_path, existing=False)
    altered = source.read_bytes().replace(b'note = "front" # note comment', b'note = [')
    source.write_bytes(altered)
    with pytest.raises(ConfirmError, match="edited TOML resource list does not parse"):
        redate(listing)
    assert source.read_bytes() == altered
    assert DAY.encode() not in source.read_bytes()


@pytest.mark.parametrize("existing", [True, False], ids=["replace", "insert"])
@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("final_newline", [True, False], ids=["final-newline", "no-final-newline"])
def test_supported_legacy_edits_keep_comments_and_line_endings(
    tmp_path, existing, ending, final_newline,
):
    source, listing = planned(tmp_path, existing=existing, ending=ending,
                              final_newline=final_newline)
    before = source.read_bytes()
    if existing:
        expected = before.replace(b"2020-01-01", DAY.encode())
    else:
        anchor = ('path = "README.md" # path comment' + ending).encode()
        expected = before.replace(anchor, anchor + f'confirmed = "{DAY}"{ending}'.encode())
    assert redate(listing) == 1
    assert source.read_bytes() == expected
    parsed = tomllib.loads(source.read_text())
    assert parsed["resource"] == [{"path": "README.md", "confirmed": DAY, "note": "front"}]


@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_a_native_toml_date_is_rewritten_and_stays_native(tmp_path, ending):
    """The loader accepts ``confirmed = 2020-01-01``; the line editor matched
    only the quoted form and refused it, advising a rerun that could not help."""
    (tmp_path / "README.md").write_text("front page\n")
    body = '[[resource]]\npath = "README.md"\nconfirmed = 2020-01-01 # kept\nnote = "front"\n'
    source = tmp_path / "resources.toml"
    source.write_bytes(body.replace("\n", ending).encode())
    loaded = tomllib.loads(body)["resource"]
    entries = declared(loaded, root=tmp_path, where=str(source))
    listing = dating(entries, Verification(), source=source, when=NOW)
    assert redate(listing) == 1
    expected = body.replace("2020-01-01", DAY).replace("\n", ending).encode()
    assert source.read_bytes() == expected
    assert tomllib.loads(source.read_text())["resource"][0]["confirmed"].isoformat() == DAY


def test_a_native_date_time_is_not_taken_for_a_date(tmp_path):
    from kinemata.confirm import _CONFIRMED_LINE

    for line in ("confirmed = 2020-01-01T10:00:00\n", "confirmed = 2020-01-01 10:00:00\n"):
        assert _CONFIRMED_LINE.match(line) is None
