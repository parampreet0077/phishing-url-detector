/* PhishGuard – script.js
   Handles: scanning, result display, navbar scroll, smooth scroll, hamburger */

"use strict";

// ── Navbar scroll effect ──────────────────────────────────────────────────────
window.addEventListener("scroll", () => {
  document.getElementById("navbar")
    .classList.toggle("scrolled", window.scrollY > 20);
  highlightNavLink();
});

// ── Hamburger menu ────────────────────────────────────────────────────────────
document.getElementById("hamburger").addEventListener("click", () => {
  document.getElementById("nav-links").classList.toggle("open");
});

// Close mobile menu on link click
document.querySelectorAll(".nav-link").forEach(link => {
  link.addEventListener("click", () => {
    document.getElementById("nav-links").classList.remove("open");
  });
});

// ── Active nav link on scroll ─────────────────────────────────────────────────
function highlightNavLink() {
  const sections = ["home","services","contact","about"];
  let current = "";
  sections.forEach(id => {
    const el = document.getElementById(id);
    if (el && el.getBoundingClientRect().top <= 100) current = id;
  });
  document.querySelectorAll(".nav-link").forEach(link => {
    const href = link.getAttribute("href").replace("#","");
    link.classList.toggle("active", href === current);
  });
}

// ── Enter-key scan trigger ────────────────────────────────────────────────────
document.getElementById("urlInput")
  .addEventListener("keydown", e => { if (e.key === "Enter") scanURL(); });

// ── MAIN SCAN FUNCTION ────────────────────────────────────────────────────────
async function scanURL() {
  const input   = document.getElementById("urlInput");
  const url     = input.value.trim();
  const btn     = document.getElementById("scanBtn");
  const spinner = document.getElementById("btnSpinner");
  const btnTxt  = btn.querySelector(".btn-text");
  const card    = document.getElementById("resultCard");

  if (!url) {
    shakeInput(input);
    showToast("⚠ Please enter a URL first.", "warn");
    return;
  }

  // ── Loading state ─────────────────────────────────────────────────────────
  btn.disabled      = true;
  btnTxt.textContent = "Scanning…";
  spinner.style.display = "inline";
  card.style.display    = "none";

  try {
    const res  = await fetch("/scan", {
      method:  "POST",
      headers: {"Content-Type":"application/json"},
      body:    JSON.stringify({ url }),
    });
    const data = await res.json();

    if (data.error) throw new Error(data.error);
    displayResult(data, url);

  } catch (err) {
    showToast("❌ Error: " + err.message, "danger");
  } finally {
    btn.disabled         = false;
    btnTxt.textContent   = "Scan Now";
    spinner.style.display = "none";
  }
}

// ── DISPLAY RESULT ────────────────────────────────────────────────────────────
function displayResult(data, url) {
  const card   = document.getElementById("resultCard");
  const label  = data.label;   // SAFE | SUSPICIOUS | PHISHING
  const score  = data.score;   // 0-100

  // Card theme class
  card.className = "result-card " + {
    SAFE:       "safe-card",
    SUSPICIOUS: "warn-card",
    PHISHING:   "danger-card",
  }[label] || "warn-card";

  // Icon & label
  const icons = { SAFE:"✅", SUSPICIOUS:"⚠️", PHISHING:"🚨" };
  document.getElementById("resultIcon").textContent  = icons[label] || "🔍";
  document.getElementById("resultLabel").textContent = label === "SAFE"
    ? "✅ Safe URL"
    : label === "SUSPICIOUS"
    ? "⚠️ Suspicious URL"
    : "🚨 Phishing Detected!";

  document.getElementById("resultURL").textContent =
    url.length > 60 ? url.slice(0, 60) + "…" : url;

  // Risk bar thumb position
  document.getElementById("riskThumb").style.left = score + "%";

  // Score circle animation
  const circumference = 150.8;
  const offset = circumference - (score / 100) * circumference;
  const fill   = document.getElementById("scoreFill");
  setTimeout(() => {
    fill.style.strokeDashoffset = offset;
  }, 100);

  // Animate score number
  animateNumber("scoreNum", 0, score, 900);

  // Reasons list
  const ul = document.getElementById("reasonsList");
  ul.innerHTML = "";
  (data.reasons || []).forEach(r => {
    const li = document.createElement("li");
    const isGood = r.toLowerCase().includes("no suspicious");
    li.innerHTML = `<span>${isGood ? "✅" : "⚠"}</span> ${escapeHTML(r)}`;
    ul.appendChild(li);
  });

  // Meta info
  document.getElementById("metaLength").textContent =
    `📏 Length: ${data.url_length} chars`;
  document.getElementById("metaHTTPS").textContent  =
    data.has_https ? "🔒 HTTPS detected" : "🔓 No HTTPS";

  // Show card with animation
  card.style.display = "block";
  card.scrollIntoView({ behavior: "smooth", block: "nearest" });

  // Toast based on verdict
  const toasts = {
    SAFE:       ["✅ URL appears to be safe!", "success"],
    SUSPICIOUS: ["⚠️ This URL looks suspicious.", "warn"],
    PHISHING:   ["🚨 Warning: Phishing URL detected!", "danger"],
  };
  const [msg, kind] = toasts[label] || ["Scan complete.", "warn"];
  showToast(msg, kind);
}

// ── Animate number counter ────────────────────────────────────────────────────
function animateNumber(id, from, to, ms) {
  const el     = document.getElementById(id);
  const frames = Math.round(ms / 16);
  let   frame  = 0;
  const timer  = setInterval(() => {
    frame++;
    const t   = frame / frames;
    const val = Math.round(from + (to - from) * (1 - Math.pow(1 - t, 3)));
    el.textContent = val;
    if (frame >= frames) { el.textContent = to; clearInterval(timer); }
  }, 16);
}

// ── Input shake animation ─────────────────────────────────────────────────────
function shakeInput(el) {
  el.style.animation = "none";
  el.offsetHeight;   // reflow
  el.style.animation = "shake 0.4s ease";
}

// ── Toast notification ────────────────────────────────────────────────────────
let _toastTimer = null;
function showToast(msg, kind = "warn") {
  let toast = document.getElementById("pg-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "pg-toast";
    document.body.appendChild(toast);
    Object.assign(toast.style, {
      position: "fixed", top: "80px", right: "20px",
      borderRadius: "12px", padding: "14px 20px",
      fontSize: "0.9rem", fontWeight: "600",
      fontFamily: "Inter,sans-serif",
      maxWidth: "340px", zIndex: "9999",
      boxShadow: "0 8px 32px rgba(0,0,0,.4)",
      border: "1px solid",
      transform: "translateX(120%)",
      transition: "transform 0.35s cubic-bezier(.22,1,.36,1), opacity 0.35s",
      opacity: "0",
    });
  }

  const themes = {
    success: { bg:"#052e16", color:"#4ade80", border:"#16a34a" },
    warn:    { bg:"#1c1002", color:"#fbbf24", border:"#d97706" },
    danger:  { bg:"#1f0707", color:"#f87171", border:"#dc2626" },
  };
  const t = themes[kind] || themes.warn;
  Object.assign(toast.style, {
    background: t.bg, color: t.color, borderColor: t.border });
  toast.textContent = msg;

  // Slide in
  toast.style.transform = "translateX(120%)";
  toast.style.opacity   = "0";
  requestAnimationFrame(() => {
    toast.style.transform = "translateX(0)";
    toast.style.opacity   = "1";
  });

  clearTimeout(_toastTimer);
  _toastTimer = setTimeout(() => {
    toast.style.transform = "translateX(120%)";
    toast.style.opacity   = "0";
  }, 3500);
}

// ── HTML escape ────────────────────────────────────────────────────────────────
function escapeHTML(str) {
  return str.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
}

// ── Shake keyframe ────────────────────────────────────────────────────────────
const style = document.createElement("style");
style.textContent = `
  @keyframes shake {
    0%,100%{transform:translateX(0)}
    20%{transform:translateX(-8px)}
    40%{transform:translateX(8px)}
    60%{transform:translateX(-5px)}
    80%{transform:translateX(5px)}
  }
`;
document.head.appendChild(style);
