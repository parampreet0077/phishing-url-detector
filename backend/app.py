"""
app.py  –  PhishGuard Flask Backend
=====================================
Routes:
  GET  /              → main page
  POST /scan          → URL phishing check (JSON)
  GET  /admin         → admin login page
  POST /admin         → admin login POST
  POST /update-contact → update contact info (admin only)
  GET  /logout        → clear session
"""

import re
import json
from flask import (Flask, render_template, request,
                   jsonify, session, redirect, url_for)

try:
    from .config import (
        ADMIN_PASS,
        ADMIN_USER,
        CONTACT_FILE,
        SECRET_KEY,
        STATIC_DIR,
        TEMPLATE_DIR,
    )
except ImportError:
    from config import (
        ADMIN_PASS,
        ADMIN_USER,
        CONTACT_FILE,
        SECRET_KEY,
        STATIC_DIR,
        TEMPLATE_DIR,
    )

app = Flask(
    __name__,
    template_folder=str(TEMPLATE_DIR),
    static_folder=str(STATIC_DIR),
)
app.secret_key = SECRET_KEY

# ─── Admin credentials ────────────────────────────────────────────────────────

# ─── Contact info (stored in JSON file for persistence) ──────────────────────
DEFAULT_CONTACT = {
    "email":     "phishguard@cybersec.com",
    "phone":     "+91 98765 43210",
    "instagram": "@phishguard_official",
    "location":  "Cyber City, India"
}

def load_contact():
    if CONTACT_FILE.exists():
        with CONTACT_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    return DEFAULT_CONTACT.copy()

def save_contact(data: dict):
    CONTACT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with CONTACT_FILE.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ─── Phishing detection logic ────────────────────────────────────────────────
SUSPICIOUS_KEYWORDS = [
    "login","verify","secure","account","update","banking",
    "confirm","password","paypal","ebay","amazon","signin",
    "webscr","phishing","credential","wallet","alert",
    "support","security","validation"
]

URL_SHORTENERS = [
    "bit.ly","tinyurl","goo.gl","t.co","ow.ly",
    "is.gd","buff.ly","adf.ly","short.link"
]

def analyse_url(url: str) -> dict:
    """
    Rule-based phishing analysis.
    Returns dict with: label, score (0-100), reasons, safe_count.
    """
    url_lower = url.lower()
    reasons   = []
    score     = 0          # risk score 0-100

    # 1. HTTPS check
    if not url_lower.startswith("https://"):
        reasons.append("Does not use HTTPS (insecure connection)")
        score += 15

    # 2. IP address as domain
    if re.search(r"https?://\d{1,3}(\.\d{1,3}){3}", url_lower):
        reasons.append("Uses IP address instead of domain name")
        score += 30

    # 3. Suspicious keywords
    found_kw = [k for k in SUSPICIOUS_KEYWORDS if k in url_lower]
    if found_kw:
        reasons.append(f"Contains suspicious keywords: {', '.join(found_kw[:4])}")
        score += min(25, len(found_kw) * 8)

    # 4. URL shortener
    if any(s in url_lower for s in URL_SHORTENERS):
        reasons.append("Uses a URL shortener (hides real destination)")
        score += 20

    # 5. Special characters
    special = url.count("@") + url.count("//") + url.count("--")
    if special > 0:
        reasons.append(f"Contains suspicious special characters (@, //, --)")
        score += 10

    # 6. URL length
    if len(url) > 100:
        reasons.append(f"Unusually long URL ({len(url)} characters)")
        score += 10
    elif len(url) > 75:
        reasons.append(f"Long URL ({len(url)} characters)")
        score += 5

    # 7. Subdomains
    try:
        domain_part = re.sub(r"https?://", "", url_lower).split("/")[0]
        subdomain_count = domain_part.count(".") - 1
        if subdomain_count > 2:
            reasons.append(f"Too many subdomains ({subdomain_count})")
            score += 15
    except Exception:
        pass

    # 8. Hyphen in domain
    try:
        domain_part = re.sub(r"https?://", "", url_lower).split("/")[0]
        if domain_part.count("-") > 2:
            reasons.append("Multiple hyphens in domain (common phishing tactic)")
            score += 10
    except Exception:
        pass

    score = min(100, score)

    if score >= 60:
        label = "PHISHING"
    elif score >= 30:
        label = "SUSPICIOUS"
    else:
        label = "SAFE"

    if not reasons:
        reasons = ["No suspicious patterns detected"]

    return {
        "label":      label,
        "score":      score,
        "reasons":    reasons,
        "url_length": len(url),
        "has_https":  url_lower.startswith("https://"),
    }


# ─── ROUTES ──────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    contact = load_contact()
    return render_template("index.html", contact=contact)


@app.route("/scan", methods=["POST"])
def scan():
    data = request.get_json(silent=True) or {}
    url  = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "No URL provided"}), 400
    result = analyse_url(url)
    return jsonify(result)


@app.route("/admin", methods=["GET", "POST"])
def admin():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        if username == ADMIN_USER and password == ADMIN_PASS:
            session["admin"] = True
            return redirect(url_for("admin"))
        error = "Invalid credentials. Please try again."

    if session.get("admin"):
        contact = load_contact()
        return render_template("admin.html", contact=contact, logged_in=True)
    return render_template("admin.html", logged_in=False, error=error)


@app.route("/update-contact", methods=["POST"])
def update_contact():
    if not session.get("admin"):
        return jsonify({"error": "Unauthorized"}), 403
    data = request.get_json(silent=True) or {}
    contact = load_contact()
    for field in ("email", "phone", "instagram", "location"):
        if field in data and data[field].strip():
            contact[field] = data[field].strip()
    save_contact(contact)
    return jsonify({"success": True, "contact": contact})


@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(debug=True, port=5000)
