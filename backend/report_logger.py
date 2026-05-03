"""
report_logger.py
================
PhishGuard - Phishing URL Detection Tool
-----------------------------------------
Appends scan results to a CSV log file called 'scan_log.csv'.
Each row contains:
  - timestamp    : when the scan was performed (ISO-8601 UTC)
  - url          : the analysed URL
  - result       : PHISHING or SAFE
  - confidence   : model confidence (0.0 – 1.0)
  - phish_prob   : raw phishing probability
  - triggered    : semicolon-separated list of red-flag features

Author: PhishGuard Team
"""

import csv
from datetime import datetime, timezone

try:
    from .config import SCAN_LOG_PATH
except ImportError:
    from config import SCAN_LOG_PATH

LOG_FILE    = SCAN_LOG_PATH
_LOG_HEADER = ["timestamp", "url", "result", "confidence", "phish_prob", "triggered"]


def _ensure_log_file() -> None:
    """Create the log CSV with a header row if it does not yet exist."""
    if not LOG_FILE.exists():
        try:
            LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(_LOG_HEADER)
        except IOError as exc:
            print(f"[report_logger] Could not create log file: {exc}")


def log_result(result) -> bool:
    """
    Append a PredictionResult to the CSV log file.

    Args:
        result: A PredictionResult dataclass instance from predictor.py.

    Returns:
        bool: True on success, False on failure.
    """
    _ensure_log_file()

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    triggered_str = "; ".join(result.triggered) if result.triggered else "—"

    row = [
        timestamp,
        result.url,
        result.label,
        f"{result.confidence:.4f}",
        f"{result.phish_prob:.4f}",
        triggered_str,
    ]

    try:
        with LOG_FILE.open("a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(row)
        return True
    except IOError as exc:
        print(f"[report_logger] Failed to write log entry: {exc}")
        return False


def get_recent_logs(n: int = 10) -> list:
    """
    Read the last *n* log entries from the CSV file.

    Args:
        n (int): Maximum number of entries to return.

    Returns:
        list[dict]: List of row dictionaries (most recent first).
    """
    if not LOG_FILE.exists():
        return []

    try:
        with LOG_FILE.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        # Return last n rows in reverse order (most recent first)
        return list(reversed(rows[-n:]))
    except IOError as exc:
        print(f"[report_logger] Failed to read log file: {exc}")
        return []


def clear_log() -> bool:
    """
    Overwrite the log file with only the header (clears all entries).

    Returns:
        bool: True on success, False on failure.
    """
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(_LOG_HEADER)
        return True
    except IOError as exc:
        print(f"[report_logger] Failed to clear log file: {exc}")
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Quick self-test
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from dataclasses import dataclass

    @dataclass
    class _DummyResult:
        url: str = "http://example.com"
        label: str = "SAFE"
        confidence: float = 0.95
        phish_prob: float = 0.05
        triggered: list = None

        def __post_init__(self):
            if self.triggered is None:
                self.triggered = []

    r = _DummyResult(
        url="http://paypal.com.secure-verify.club/signin",
        label="PHISHING",
        confidence=0.91,
        phish_prob=0.91,
        triggered=["has_suspicious_keywords", "num_dots", "has_ip"],
    )
    ok = log_result(r)
    print(f"Logged: {ok}")
    print("Recent logs:", get_recent_logs(5))
