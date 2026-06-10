#!/usr/bin/env python3
"""A program to randomly select some candidates from a group.

The program takes one or two arguments.
    The first argument is an input file that lists the candidate names,
        one name per line. The file must be UTF-8 (which means that
        all-ASCII is just fine too).
    If there is a second argument, it is the file that says how
        many candidates are to be selected, and the public random input
        value. Those are given on two lines in the file
    If only the first file is named, the program just prints out
        the hex values for each name. This might be useful to be sure
        that the input file is correct.
"""

import hashlib
import json
import logging
import time
import urllib.error
import urllib.request
from argparse import ArgumentParser, Namespace
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CandidateInfo:
    """A dataclass to hold information about a candidate."""

    candidate: str
    d_value: str

    @property
    def candidate_hex(self) -> str:
        """Return the hex representation of the candidate."""
        return self.candidate.encode("utf-8").hex()

    @property
    def hash(self) -> str:
        """Return the SHA-256 hash of the candidate with D value."""
        return hashlib.sha256(
            f"{self.candidate}/{self.d_value}".encode("utf-8")
        ).hexdigest()


def fetch_nist_beacon() -> None | str:
    """Fetch the latest NIST Randomness Beacon value.

    Returns:
        str: The first 8 hex characters (4 bytes) of the NIST beacon output,
             or None if the beacon is unavailable.
    """
    try:
        time_ms = int(time.time() * 1000)
        url = f"https://beacon.nist.gov/beacon/2.0/pulse/time/{time_ms}"
        response = urllib.request.urlopen(url, timeout=5)
        data = json.loads(response.read())
        beacon_value = data["pulse"]["outputValue"][:8]
        return beacon_value
    except urllib.error.URLError as e:
        logging.error(f"Failed to fetch NIST beacon (network error): {e}")
        return None
    except json.JSONDecodeError as e:
        logging.error(f"Failed to fetch NIST beacon (invalid JSON): {e}")
        return None
    except KeyError as e:
        logging.error(
            f"Failed to fetch NIST beacon (unexpected response structure): {e}"
        )
        return None


def get_args() -> Namespace:
    """Parse and return the arguments.

    Returns:
        Namespace: The parsed argument namespace
    """
    # Try to fetch NIST beacon as default
    nist_default = fetch_nist_beacon()
    d_value_help = "D value (concatenated P values, e.g. 'P1/P2')"
    d_value_required = True

    if nist_default:
        d_value_help += f" (default: NIST beacon value '{nist_default}')"
        d_value_required = False

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("candidate_path", type=Path, help="Path to the candidate file")
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="Increase verbosity level"
    )
    parser.add_argument(
        "-n",
        "--num-candidates",
        type=int,
        help="Number of candidates to select",
        default=1,
    )
    parser.add_argument(
        "-d",
        "--d-value",
        help=d_value_help,
        default=nist_default,
        required=d_value_required,
    )
    return parser.parse_args()


def get_log_level(args_level: int) -> int:
    """Convert an integer to a logging log level.

    Arguments:
        args_level (int): The log level as an integer

    Returns:
        int: the logging loglevel
    """
    return {
        0: logging.ERROR,
        1: logging.WARN,
        2: logging.INFO,
        3: logging.DEBUG,
    }.get(args_level, logging.DEBUG)


def main() -> int:
    """Main program Entry point.

    Returns:
        int: the status return code
    """
    args = get_args()
    selected = []
    logging.basicConfig(level=get_log_level(args.verbose))
    candidates = []
    if not args.candidate_path.exists():
        logging.error(f"The file %s doesn't exist. Exiting.", args.candidate_path)
        return 1
    try:
        for line in args.candidate_path.read_text(encoding="utf8").splitlines():
            line = line.strip()
            if not line:
                continue
            candidates.append(CandidateInfo(candidate=line, d_value=args.d_value))
    except UnicodeDecodeError:
        logging.error(
            "%s: file doesn't appear to be in UTF-8. Exiting.", args.candidate_path
        )
        return 1

    # Validate pool size against selection size (per OCTO-041 section 3.3)
    pool_size = len(candidates)
    selection_size = args.num_candidates

    if pool_size < selection_size:
        logging.error(
            f"Candidate pool size ({pool_size}) is smaller than "
            f"selection size ({selection_size}). Process stopped."
        )
        return 1

    if pool_size == selection_size:
        logging.info(
            f"Candidate pool size ({pool_size}) equals selection size ({selection_size}). "
            f"All candidates will be selected."
        )

    # Display ceremony information
    print(f"Selection size (S): {args.num_candidates}")
    print(f"D value: {args.d_value}")
    print(f"D value (hex): {args.d_value.encode('utf-8').hex()}")
    print()
    # Display all candidates with their hashes
    print("All candidates with hashes (sorted ascending):")
    sorted_candidates = sorted(candidates, key=lambda c: c.hash)
    for i, candidate_info in enumerate(sorted_candidates, 1):
        if len(selected) < args.num_candidates:
            selected.append(candidate_info.candidate)
        print(f"{i}. {candidate_info.candidate}")
        print(f"\tCandidate (hex): {candidate_info.candidate_hex}")
        print(f"\tHash: {candidate_info.hash}\n")

    print(f"Selected candidates: {','.join(selected)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
