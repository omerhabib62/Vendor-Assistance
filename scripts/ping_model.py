"""Quick check: which mode/model is active, and does one tiny call work? (20 s limit)
Usage (cmd):  python scripts\\ping_model.py
"""
import os
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app  # noqa: E402,F401  loads .env

mode = os.getenv("EXTRACTION_MODE", "llm")
key = os.getenv("GEMINI_API_KEY", "")
print("EXTRACTION_MODE =", mode)
print("MODEL           =", os.getenv("MODEL", "(default)"))
print("GEMINI_API_KEY  =", (key[:6] + "...") if key else "(not set)")

if mode != "gemini":
    sys.exit("Mode is not gemini. Run: set EXTRACTION_MODE=gemini")
if not key:
    sys.exit("Key missing. Run: set GEMINI_API_KEY=<your key>")

base = "https://generativelanguage.googleapis.com/v1beta"
h = {"x-goog-api-key": key}

t = time.time()
try:
    r = httpx.get(f"{base}/models", headers=h, timeout=20)
except Exception as e:
    sys.exit(f"Cannot reach Google API ({type(e).__name__}: {e}). Check internet / proxy / firewall.")
print(f"List models: HTTP {r.status_code} in {time.time() - t:.1f}s")
if r.status_code != 200:
    sys.exit(r.text[:400])
names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
         if "generateContent" in m.get("supportedGenerationMethods", []) and "flash" in m["name"]]
print("Flash models your key can use:", ", ".join(names) or "(none)")

model = os.getenv("MODEL") or "gemini-3.6-flash"
if model not in names and names:
    print(f"'{model}' not in your list. Run:  set MODEL={names[0]}")
    model = names[0]
t = time.time()
r = httpx.post(f"{base}/models/{model}:generateContent", headers=h, timeout=20,
               json={"contents": [{"parts": [{"text": "Reply with the word ok"}]}]})
print(f"Test call to {model}: HTTP {r.status_code} in {time.time() - t:.1f}s")
print(r.text[:300] if r.status_code != 200 else "Works. Use:  set MODEL=" + model)
