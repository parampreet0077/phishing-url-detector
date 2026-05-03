"""
predictor.py
============
PhishGuard - Phishing URL Detection Tool
-----------------------------------------
Loads the trained model and exposes a single public function:
    predict(url) → PredictionResult

PredictionResult is a dataclass holding:
  - label        : "PHISHING" or "SAFE"
  - confidence   : probability of the predicted class (0.0 – 1.0)
  - phish_prob   : raw probability of being phishing
  - features     : dict of extracted feature values
  - triggered    : list of features that are "red flags"
  - domain_age   : domain age in days (-1 if unavailable)
  - ssl_valid    : whether the host has a valid SSL certificate

Author: PhishGuard Team
"""

from dataclasses import dataclass, field
from typing import Optional

import joblib
import numpy as np
import pandas as pd

try:
    from .config import MODEL_PATH
    from .feature_extractor import (
        extract_features,
        get_domain_age,
        check_ssl_certificate,
    )
except ImportError:
    from config import MODEL_PATH
    from feature_extractor import (
        extract_features,
        get_domain_age,
        check_ssl_certificate,
    )

# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────

PHISHING_THRESHOLD  = 0.50       # classify as phishing if P(phish) ≥ this

# Human-readable descriptions for the "triggered features" panel in the GUI
FEATURE_DESCRIPTIONS = {
    "url_length":               "URL is very long (common in phishing)",
    "num_dots":                 "Unusually high number of dots in URL",
    "num_hyphens":              "Many hyphens – common in domain spoofing",
    "num_underscores":          "Underscores present in domain/path",
    "num_slashes":              "Excessive path depth",
    "has_ip":                   "IP address used instead of domain name",
    "has_at":                   "'@' symbol detected in URL",
    "has_double_slash":         "Double-slash redirection trick detected",
    "subdomain_count":          "High number of subdomains",
    "uses_https":               "Site does NOT use HTTPS",
    "is_shortened":             "URL is shortened (masks true destination)",
    "special_char_count":       "Many special characters in URL",
    "digit_count":              "High number of digits (often random IDs)",
    "has_suspicious_keywords":  "Suspicious keywords found (login/verify/…)",
    "path_length":              "Very long URL path",
    "query_length":             "Long query string",
    "domain_length":            "Suspicious domain length",
}

# Thresholds that define a "red flag" for each feature
RED_FLAG_THRESHOLDS = {
    "url_length":              75,
    "num_dots":                 4,
    "num_hyphens":              3,
    "num_underscores":          2,
    "num_slashes":              5,
    "has_ip":                   1,
    "has_at":                   1,
    "has_double_slash":         1,
    "subdomain_count":          2,
    "uses_https":               0,      # flag if NOT using https (value == 0)
    "is_shortened":             1,
    "special_char_count":       5,
    "digit_count":             10,
    "has_suspicious_keywords":  1,
    "path_length":             50,
    "query_length":            30,
    "domain_length":           20,
}


# ─────────────────────────────────────────────────────────────────────────────
# DATA CLASS
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class PredictionResult:
    """Container for a single URL analysis result."""

    url:         str
    label:       str                   # "PHISHING" or "SAFE"
    confidence:  float                 # 0.0 – 1.0
    phish_prob:  float                 # raw P(phishing)
    features:    dict = field(default_factory=dict)
    triggered:   list = field(default_factory=list)   # red-flag feature names
    domain_age:  int  = -1             # days; -1 = unknown
    ssl_valid:   bool = False


# ─────────────────────────────────────────────────────────────────────────────
# MODEL LOADER (singleton pattern)
# ─────────────────────────────────────────────────────────────────────────────

_MODEL_CACHE: Optional[object] = None


def load_model():
    """
    Load the trained model from disk (cached after first call).

    Returns:
        Trained scikit-learn model.

    Raises:
        FileNotFoundError: If phishguard_model.pkl does not exist.
    """
    global _MODEL_CACHE
    if _MODEL_CACHE is not None:
        return _MODEL_CACHE

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model file '{MODEL_PATH}' not found.\n"
            "Please run model_trainer.py first to train and save the model."
        )

    _MODEL_CACHE = joblib.load(MODEL_PATH)
    return _MODEL_CACHE


# ─────────────────────────────────────────────────────────────────────────────
# TRIGGERED-FEATURE DETECTOR
# ─────────────────────────────────────────────────────────────────────────────

def _find_triggered_features(features: dict) -> list:
    """
    Identify features that exceed their red-flag threshold.

    Args:
        features (dict): Feature dictionary from extract_features().

    Returns:
        list: Names of triggered features (red flags).
    """
    triggered = []
    for fname, threshold in RED_FLAG_THRESHOLDS.items():
        value = features.get(fname, 0)
        if fname == "uses_https":
            # Flag when HTTPS is absent (value == 0)
            if value == threshold:          # threshold is 0 → flag if value is 0
                triggered.append(fname)
        else:
            if value >= threshold:
                triggered.append(fname)
    return triggered


# ─────────────────────────────────────────────────────────────────────────────
# MAIN PREDICT FUNCTION
# ─────────────────────────────────────────────────────────────────────────────

def predict(url: str, check_ssl: bool = False, check_age: bool = False) -> PredictionResult:
    """
    Analyse a URL and return a PredictionResult.

    Args:
        url        (str) : The URL to classify.
        check_ssl  (bool): If True, verify the SSL certificate over the network.
        check_age  (bool): If True, perform a WHOIS lookup for domain age.

    Returns:
        PredictionResult: Full analysis including label, confidence, features.
    """
    # 1. Extract features
    features = extract_features(url)

    # 2. Build feature vector in the same column order the model was trained on
    feature_order = list(features.keys())
    X = pd.DataFrame([features], columns=feature_order)

    # 3. Load model & run prediction
    model = load_model()
    proba        = model.predict_proba(X)[0]          # [P(legit), P(phish)]
    phish_prob   = float(proba[1])
    is_phishing  = phish_prob >= PHISHING_THRESHOLD

    label      = "PHISHING" if is_phishing else "SAFE"
    confidence = phish_prob if is_phishing else (1.0 - phish_prob)

    # 4. Identify red-flag features
    triggered = _find_triggered_features(features)

    # 5. Optional network checks (only if requested to keep GUI responsive)
    domain_age = get_domain_age(url) if check_age else -1
    ssl_valid  = check_ssl_certificate(url) if check_ssl else False

    return PredictionResult(
        url        = url,
        label      = label,
        confidence = round(confidence, 4),
        phish_prob = round(phish_prob, 4),
        features   = features,
        triggered  = triggered,
        domain_age = domain_age,
        ssl_valid  = ssl_valid,
    )


def get_feature_description(feature_name: str) -> str:
    """
    Return a human-readable description for a feature name.

    Args:
        feature_name (str): Internal feature key.

    Returns:
        str: Descriptive warning string.
    """
    return FEATURE_DESCRIPTIONS.get(feature_name, feature_name.replace("_", " ").title())


# ─────────────────────────────────────────────────────────────────────────────
# Quick CLI demo
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    TEST_URLS = [
        "https://www.google.com",
        "http://paypal.com.secure-verify.club/confirm-identity",
        "http://192.168.1.1/login/verify-account.php",
        "http://bit.ly/phish123",
        "https://www.amazon.com/dp/B08BHXB9GM",
    ]

    print("\n── PhishGuard Predictor Demo ─────────────────────\n")
    for url in TEST_URLS:
        try:
            result = predict(url)
            icon   = "⚠️  PHISHING" if result.label == "PHISHING" else "✅  SAFE"
            print(f"URL        : {url}")
            print(f"Result     : {icon}")
            print(f"Confidence : {result.confidence * 100:.1f} %")
            if result.triggered:
                print(f"Red flags  : {', '.join(result.triggered)}")
            print()
        except FileNotFoundError as exc:
            print(f"[!] {exc}")
            break
