"""
feature_extractor.py
====================
PhishGuard - Phishing URL Detection Tool
-----------------------------------------
Extracts 17 numerical features from any URL that the ML model
uses to classify it as phishing or legitimate.

Features extracted:
  1.  url_length              - Total character count of the URL
  2.  num_dots               - Number of '.' characters
  3.  num_hyphens            - Number of '-' characters
  4.  num_underscores        - Number of '_' characters
  5.  num_slashes            - Number of '/' characters
  6.  has_ip                 - 1 if URL uses an IP address instead of a domain
  7.  has_at                 - 1 if URL contains '@'
  8.  has_double_slash        - 1 if URL contains '//' after the scheme
  9.  subdomain_count        - Number of extra subdomain levels
  10. uses_https             - 1 if scheme is HTTPS, 0 for HTTP
  11. is_shortened           - 1 if domain belongs to a known URL shortener
  12. special_char_count     - Count of special characters (%, =, &, ?, #, etc.)
  13. digit_count            - Number of digit characters in the URL
  14. has_suspicious_keywords- 1 if URL contains phishing-related words
  15. path_length            - Character length of the URL path
  16. query_length           - Character length of the query string
  17. domain_length          - Character length of the registered domain

Author: PhishGuard Team
"""

import re
import socket
import ssl
import urllib.parse
from datetime import datetime

# ── optional third-party imports (graceful fallback) ──────────────────────────
try:
    import tldextract
    _HAS_TLDEXTRACT = True
except ImportError:
    _HAS_TLDEXTRACT = False
    print("[!] tldextract not installed – subdomain counting may be imprecise.")

try:
    import whois as python_whois
    _HAS_WHOIS = True
except ImportError:
    _HAS_WHOIS = False
    print("[!] python-whois not installed – domain age will default to -1.")

# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────

# Known URL-shortener domains
SHORTENER_DOMAINS = {
    "bit.ly", "tinyurl.com", "goo.gl", "t.co", "ow.ly", "is.gd",
    "buff.ly", "adf.ly", "bit.do", "tiny.cc", "go.ly", "shorturl.at",
    "cutt.ly", "rb.gy", "lnkd.in", "amzn.to",
}

# Suspicious keywords commonly found in phishing URLs
SUSPICIOUS_KEYWORDS = [
    "login", "verify", "secure", "account", "update", "banking",
    "confirm", "signin", "password", "credential", "recover",
    "suspend", "alert", "urgent", "restore", "validate",
]

# Regex to detect IPv4 addresses in the host portion
_IP_PATTERN = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)$"
)


# ─────────────────────────────────────────────────────────────────────────────
# HELPER FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────

def _is_ip_address(hostname: str) -> bool:
    """Return True if the hostname looks like an IPv4 address."""
    return bool(_IP_PATTERN.match(hostname.strip()))


def _get_domain_age_days(domain: str) -> int:
    """
    Query WHOIS for the domain creation date and return the domain age in days.

    Returns:
        int: Age in days, or -1 if lookup fails or whois is unavailable.
    """
    if not _HAS_WHOIS or not domain:
        return -1
    try:
        info = python_whois.whois(domain)
        creation = info.creation_date
        if isinstance(creation, list):
            creation = creation[0]           # some registrars return a list
        if creation is None:
            return -1
        age = (datetime.utcnow() - creation).days
        return max(age, 0)
    except Exception:
        return -1


def _check_ssl(hostname: str) -> bool:
    """
    Return True if the host presents a valid SSL certificate on port 443.

    This is used as an informational flag in the GUI, not as an ML feature.
    """
    try:
        ctx = ssl.create_default_context()
        with ctx.wrap_socket(
            socket.socket(socket.AF_INET), server_hostname=hostname
        ) as s:
            s.settimeout(3)
            s.connect((hostname, 443))
        return True
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# MAIN FEATURE EXTRACTION
# ─────────────────────────────────────────────────────────────────────────────

def extract_features(url: str) -> dict:
    """
    Extract 17 numerical features from a URL string.

    Args:
        url (str): The URL to analyse.

    Returns:
        dict: A dictionary mapping feature names to their values.
              Returns a dict of zeros on catastrophic parse errors.
    """
    # ── 0. Normalise: add scheme if missing so urllib can parse it ─────────
    raw_url = url.strip()
    if not raw_url.startswith(("http://", "https://", "ftp://")):
        raw_url = "http://" + raw_url

    try:
        parsed = urllib.parse.urlparse(raw_url)
    except Exception:
        # Return safe zero-vector on complete parse failure
        return {name: 0 for name in _feature_names()}

    hostname  = parsed.hostname or ""
    path      = parsed.path    or ""
    query     = parsed.query   or ""
    scheme    = parsed.scheme  or ""
    full_url  = raw_url          # use normalised form for counting

    # ── 1. URL length ──────────────────────────────────────────────────────
    url_length = len(full_url)

    # ── 2–4. Dot / hyphen / underscore counts ─────────────────────────────
    num_dots        = full_url.count(".")
    num_hyphens     = full_url.count("-")
    num_underscores = full_url.count("_")

    # ── 5. Slash count (exclude the two in "http://") ─────────────────────
    num_slashes = full_url.count("/") - 2 if "//" in full_url else full_url.count("/")
    num_slashes = max(num_slashes, 0)

    # ── 6. IP-address flag ────────────────────────────────────────────────
    has_ip = int(_is_ip_address(hostname))

    # ── 7. '@' symbol flag ────────────────────────────────────────────────
    has_at = int("@" in full_url)

    # ── 8. Double-slash after scheme ──────────────────────────────────────
    # We look for "//" that appears *after* the initial "://"
    after_scheme = full_url.split("://", 1)[-1] if "://" in full_url else full_url
    has_double_slash = int("//" in after_scheme)

    # ── 9. Subdomain count ────────────────────────────────────────────────
    if _HAS_TLDEXTRACT:
        ext = tldextract.extract(full_url)
        subdomain_count = len(ext.subdomain.split(".")) if ext.subdomain else 0
    else:
        # Rough fallback: parts before registered domain minus "www"
        parts = hostname.split(".")
        subdomain_count = max(len(parts) - 2, 0)

    # ── 10. HTTPS flag ────────────────────────────────────────────────────
    uses_https = int(scheme.lower() == "https")

    # ── 11. URL shortener flag ────────────────────────────────────────────
    netloc_lower = (parsed.netloc or "").lower()
    is_shortened = int(any(short in netloc_lower for short in SHORTENER_DOMAINS))

    # ── 12. Special character count ───────────────────────────────────────
    special_chars   = set("%=&?#+!$~,;:|@")
    special_char_count = sum(1 for c in full_url if c in special_chars)

    # ── 13. Digit count ───────────────────────────────────────────────────
    digit_count = sum(1 for c in full_url if c.isdigit())

    # ── 14. Suspicious keyword flag ───────────────────────────────────────
    url_lower = full_url.lower()
    has_suspicious_keywords = int(
        any(kw in url_lower for kw in SUSPICIOUS_KEYWORDS)
    )

    # ── 15. Path length ───────────────────────────────────────────────────
    path_length = len(path)

    # ── 16. Query string length ───────────────────────────────────────────
    query_length = len(query)

    # ── 17. Domain (registered) length ───────────────────────────────────
    if _HAS_TLDEXTRACT:
        ext = tldextract.extract(full_url)
        domain_length = len(ext.domain)
    else:
        # Fallback: use second-to-last part of hostname
        parts = hostname.split(".")
        domain_length = len(parts[-2]) if len(parts) >= 2 else len(hostname)

    return {
        "url_length":               url_length,
        "num_dots":                 num_dots,
        "num_hyphens":              num_hyphens,
        "num_underscores":          num_underscores,
        "num_slashes":              num_slashes,
        "has_ip":                   has_ip,
        "has_at":                   has_at,
        "has_double_slash":         has_double_slash,
        "subdomain_count":          subdomain_count,
        "uses_https":               uses_https,
        "is_shortened":             is_shortened,
        "special_char_count":       special_char_count,
        "digit_count":              digit_count,
        "has_suspicious_keywords":  has_suspicious_keywords,
        "path_length":              path_length,
        "query_length":             query_length,
        "domain_length":            domain_length,
    }


def get_domain_age(url: str) -> int:
    """
    Public helper: return domain age in days for the given URL.

    Args:
        url (str): Full URL.

    Returns:
        int: Age in days, or -1 if unavailable.
    """
    try:
        parsed = urllib.parse.urlparse(
            url if "://" in url else "http://" + url
        )
        hostname = parsed.hostname or ""
        if _HAS_TLDEXTRACT:
            ext    = tldextract.extract(url)
            domain = f"{ext.domain}.{ext.suffix}" if ext.suffix else ext.domain
        else:
            parts  = hostname.split(".")
            domain = ".".join(parts[-2:]) if len(parts) >= 2 else hostname
        return _get_domain_age_days(domain)
    except Exception:
        return -1


def check_ssl_certificate(url: str) -> bool:
    """
    Public helper: check whether the host has a valid SSL certificate.

    Args:
        url (str): Full URL.

    Returns:
        bool: True if SSL is valid, False otherwise.
    """
    try:
        parsed   = urllib.parse.urlparse(
            url if "://" in url else "https://" + url
        )
        hostname = parsed.hostname or ""
        return _check_ssl(hostname) if hostname else False
    except Exception:
        return False


def _feature_names() -> list:
    """Return the ordered list of feature names used by the model."""
    return [
        "url_length", "num_dots", "num_hyphens", "num_underscores",
        "num_slashes", "has_ip", "has_at", "has_double_slash",
        "subdomain_count", "uses_https", "is_shortened",
        "special_char_count", "digit_count", "has_suspicious_keywords",
        "path_length", "query_length", "domain_length",
    ]


# ─────────────────────────────────────────────────────────────────────────────
# Quick self-test
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    TEST_URLS = [
        "https://www.google.com",
        "http://paypal.com.secure-verify.club/confirm-identity",
        "http://192.168.1.1/login/verify-account.php",
        "http://bit.ly/phish123",
    ]
    for u in TEST_URLS:
        feats = extract_features(u)
        print(f"\nURL: {u}")
        for k, v in feats.items():
            print(f"  {k:30s}: {v}")
