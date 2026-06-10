"""Tests for candidate_selection.py"""

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from candidate_selection import CandidateInfo, fetch_nist_beacon, main

# ---------------------------------------------------------------------------
# CandidateInfo tests
# ---------------------------------------------------------------------------


class TestCandidateInfo:
    def test_candidate_hex(self):
        info = CandidateInfo(candidate="Alice", d_value="1234.56/ABCD1234")
        assert info.candidate_hex == "Alice".encode("utf-8").hex()

    def test_candidate_hex_unicode(self):
        info = CandidateInfo(candidate="José García", d_value="1234.56/ABCD1234")
        assert info.candidate_hex == "José García".encode("utf-8").hex()

    def test_hash_format(self):
        info = CandidateInfo(candidate="Alice", d_value="1234.56/ABCD1234")
        # SHA-256 produces a 64-character hex string
        assert len(info.hash) == 64
        assert all(c in "0123456789abcdef" for c in info.hash)

    def test_hash_correctness(self):
        """Hash must be SHA-256 of '{candidate}/{d_value}' encoded as UTF-8."""
        candidate = "Alice"
        d_value = "1234.56/ABCD1234"
        info = CandidateInfo(candidate=candidate, d_value=d_value)
        expected = hashlib.sha256(f"{candidate}/{d_value}".encode("utf-8")).hexdigest()
        assert info.hash == expected

    def test_hash_changes_with_different_candidate(self):
        d_value = "1234.56/ABCD1234"
        assert (
            CandidateInfo(candidate="Alice", d_value=d_value).hash
            != CandidateInfo(candidate="Bob", d_value=d_value).hash
        )

    def test_hash_changes_with_different_d_value(self):
        candidate = "Alice"
        assert (
            CandidateInfo(candidate=candidate, d_value="1234.56/ABCD1234").hash
            != CandidateInfo(candidate=candidate, d_value="9999.99/FFFF0000").hash
        )

    def test_hash_delimiter_is_slash(self):
        """Spec requires candidate/D concatenation with '/' delimiter."""
        info = CandidateInfo(candidate="Alice", d_value="1234.56")
        expected = hashlib.sha256(b"Alice/1234.56").hexdigest()
        assert info.hash == expected

    def test_sort_order(self):
        """Candidates should be sortable by hash value (ascending)."""
        d_value = "1234.56/ABCD1234"
        candidates = [
            CandidateInfo(candidate=name, d_value=d_value)
            for name in ["Charlie", "Alice", "Bob"]
        ]
        sorted_candidates = sorted(candidates, key=lambda c: c.hash)
        hashes = [c.hash for c in sorted_candidates]
        assert hashes == sorted(hashes)


# ---------------------------------------------------------------------------
# fetch_nist_beacon tests
# ---------------------------------------------------------------------------


class TestFetchNistBeacon:
    def _make_response(self, output_value: str) -> MagicMock:
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(
            {"pulse": {"outputValue": output_value}}
        ).encode("utf-8")
        mock_response.__enter__ = lambda s: s
        mock_response.__exit__ = MagicMock(return_value=False)
        return mock_response

    def test_returns_first_8_chars(self):
        full_value = "390C16105490A6FC99D59632822EBE88"
        with patch(
            "urllib.request.urlopen", return_value=self._make_response(full_value)
        ):
            result = fetch_nist_beacon()
        assert result == "390C1610"

    def test_returns_none_on_url_error(self):
        import urllib.error

        with patch(
            "urllib.request.urlopen",
            side_effect=urllib.error.URLError("connection refused"),
        ):
            result = fetch_nist_beacon()
        assert result is None

    def test_returns_none_on_json_error(self):
        mock_response = MagicMock()
        mock_response.read.return_value = b"not valid json"
        with patch("urllib.request.urlopen", return_value=mock_response):
            result = fetch_nist_beacon()
        assert result is None

    def test_returns_none_on_missing_key(self):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps(
            {"unexpected": "structure"}
        ).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=mock_response):
            result = fetch_nist_beacon()
        assert result is None


# ---------------------------------------------------------------------------
# main() integration tests
# ---------------------------------------------------------------------------


class TestMain:
    def _write_candidates(self, tmp_path: Path, names: list[str]) -> Path:
        f = tmp_path / "candidates.txt"
        f.write_text("\n".join(names), encoding="utf-8")
        return f

    def test_selects_correct_number(self, tmp_path, capsys):
        candidates = ["Alice", "Bob", "Charlie", "Dave"]
        f = self._write_candidates(tmp_path, candidates)
        with patch(
            "sys.argv",
            ["prog", str(f), "--num-candidates", "2", "--d-value", "1234.56/ABCD1234"],
        ):
            result = main()
        assert result == 0
        out = capsys.readouterr().out
        assert "Selected candidates:" in out
        selected_line = next(
            l for l in out.splitlines() if l.startswith("Selected candidates:")
        )
        selected = [
            s.strip() for s in selected_line.split(":", 1)[1].split(",") if s.strip()
        ]
        assert len(selected) == 2
        assert all(s in candidates for s in selected)

    def test_pool_smaller_than_s_returns_error(self, tmp_path):
        f = self._write_candidates(tmp_path, ["Alice", "Bob"])
        with patch(
            "sys.argv",
            ["prog", str(f), "--num-candidates", "5", "--d-value", "1234.56/ABCD1234"],
        ):
            result = main()
        assert result == 1

    def test_missing_candidate_file_returns_error(self, tmp_path):
        with patch(
            "sys.argv",
            [
                "prog",
                str(tmp_path / "nonexistent.txt"),
                "--d-value",
                "1234.56/ABCD1234",
            ],
        ):
            result = main()
        assert result == 1

    def test_empty_lines_ignored(self, tmp_path, capsys):
        f = tmp_path / "candidates.txt"
        f.write_text("Alice\n\nBob\n\nCharlie\n", encoding="utf-8")
        with patch(
            "sys.argv",
            ["prog", str(f), "--num-candidates", "1", "--d-value", "1234.56/ABCD1234"],
        ):
            result = main()
        assert result == 0

    def test_reproducibility(self, tmp_path, capsys):
        """Same inputs must always produce the same winner."""
        candidates = ["Alice", "Bob", "Charlie", "Dave", "Eve"]
        f = self._write_candidates(tmp_path, candidates)
        d_value = "7623.10/390C1610"

        winners = []
        for _ in range(3):
            with patch(
                "sys.argv",
                ["prog", str(f), "--num-candidates", "2", "--d-value", d_value],
            ):
                main()
            out = capsys.readouterr().out
            selected_line = next(
                l for l in out.splitlines() if l.startswith("Selected candidates:")
            )
            winners.append(selected_line)

        assert len(set(winners)) == 1, "Results must be reproducible"
