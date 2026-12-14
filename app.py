import os, json, time, threading
import requests
from flask import Flask, request, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

app = Flask(__name__, static_folder="static")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
PER_IP_HOUR = int(os.environ.get("PER_IP_HOUR", "30"))     # requests per visitor per hour
GLOBAL_DAY = int(os.environ.get("GLOBAL_DAY", "1000"))      # total requests per day (protects your free quota)
SYS = ("You are BIS Sahayak, an expert on the Bureau of Indian Standards, IS codes, the ISI mark, CRS, "
       "Hallmarking, Quality Control Orders, BIS-recognised labs and Manak Online. Only answer questions "
       "about Indian Standards, BIS services, product certification and related compliance; politely decline "
       "anything else. Be accurate and concise. Never invent IS numbers: if unsure of a number or whether "
       "certification is mandatory, say so and set confidence low. Advise confirming on bis.gov.in.")

lock = threading.Lock()
ip_hits, day_hits = {}, {"day": "", "n": 0}

def allowed():
    ip = request.remote_addr or "?"
    now = time.time()
    day = time.strftime("%Y-%m-%d")
    with lock:
        if day_hits["day"] != day:
            day_hits.update(day=day, n=0)
        hits = [t for t in ip_hits.get(ip, []) if now - t < 3600]
        if len(hits) >= PER_IP_HOUR or day_hits["n"] >= GLOBAL_DAY:
            ip_hits[ip] = hits
            return False
        hits.append(now)
        ip_hits[ip] = hits
        day_hits["n"] += 1
        if len(ip_hits) > 5000:
            ip_hits.clear()
    return True

def gemini(contents, as_json=False):
    body = {"systemInstruction": {"parts": [{"text": SYS}]}, "contents": contents}
    if as_json:
        body["generationConfig"] = {"responseMimeType": "application/json"}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    for i in range(3):
        try:
            r = requests.post(url, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=body, timeout=25)
        except requests.RequestException as e:
            print("GEMINI NETWORK ERROR", e, flush=True)
            time.sleep(1.5 * (i + 1))
            continue
        if r.ok:
            cands = r.json().get("candidates") or []
            parts = (cands[0].get("content", {}).get("parts") or []) if cands else []
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if text.strip():
                return text
            print("GEMINI EMPTY", r.text[:400], flush=True)
        else:
            print("GEMINI ERROR", r.status_code, r.text[:600], flush=True)
            if r.status_code not in (429, 500, 502, 503, 504):
                break
        time.sleep(1.5 * (i + 1))
    raise RuntimeError("gemini failed")

def lang_of(d):
    return {"Hindi": "Hindi", "Kannada": "Kannada"}.get(d.get("lang"), "English")

@app.post("/api/ask")
def ask():
    if not allowed():
        return jsonify(error="Too many requests. Please try again later."), 429
    d = request.get_json(force=True, silent=True) or {}
    p = str(d.get("prompt", ""))[:1200]
    if not p.strip():
        return jsonify(error="Empty request"), 400
    try:
        txt = gemini([{"role": "user", "parts": [{"text": p + f" Write all text values in {lang_of(d)} (keep IS codes as they are)."}]}], True)
        return jsonify(json.loads(txt))
    except Exception:
        return jsonify(error="AI request failed"), 502

@app.post("/api/chat")
def chat():
    if not allowed():
        return jsonify(error="Too many requests. Please try again later."), 429
    d = request.get_json(force=True, silent=True) or {}
    msgs = (d.get("messages") or [])[-12:]
    contents = [{"role": "model" if m.get("role") == "assistant" else "user",
                 "parts": [{"text": str(m.get("content", ""))[:1500]}]} for m in msgs]
    if not contents or contents[-1]["role"] != "user":
        return jsonify(error="Empty message"), 400
    contents[-1]["parts"][0]["text"] += f"\n(Reply in {lang_of(d)}, under 200 words.)"
    try:
        return jsonify(reply=gemini(contents))
    except Exception:
        return jsonify(error="AI request failed"), 502

@app.get("/healthz")
def health():
    return "ok"

@app.get("/")
def index():
    return send_from_directory("static", "index.html")
