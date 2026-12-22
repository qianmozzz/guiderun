import json, time, os, sys, urllib.parse, urllib.request

CLIENT_ID = "178c6fc778ccc68e1d6a"
SCOPE = "repo"
STATE = os.path.join(os.environ.get("TEMP", r"D:\tmp"), "guiderun-gh-login.json")
TOKEN = os.path.join(os.environ.get("TEMP", r"D:\tmp"), "guiderun-gh-token.txt")

def post(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"Accept": "application/json", "User-Agent": "guiderun-publish"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))

if "--poll" in sys.argv:
    cfg = json.load(open(STATE, encoding="utf-8"))
    deadline = time.time() + int(cfg.get("expires_in", 900)) - 30
    interval = int(cfg.get("interval", 5))
    while time.time() < deadline:
        try:
            d = post("https://github.com/login/oauth/access_token", {"client_id": CLIENT_ID, "device_code": cfg["device_code"], "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
        except Exception as e:
            print("net err", e, flush=True); time.sleep(interval); continue
        if d.get("access_token"):
            open(TOKEN, "w").write(d["access_token"]); print("LOGIN OK", flush=True); break
        err = d.get("error")
        print("poll", err, flush=True)
        if err == "authorization_pending": time.sleep(interval); continue
        if err == "slow_down": interval += 5; time.sleep(interval); continue
        if err in ("expired_token", "access_denied"): print("STOP", err, flush=True); break
        time.sleep(interval)
else:
    d = post("https://github.com/login/device/code", {"client_id": CLIENT_ID, "scope": SCOPE})
    if "device_code" not in d:
        print("ERR", d); sys.exit(1)
    json.dump(d, open(STATE, "w", encoding="utf-8"))
    print("USER_CODE", d["user_code"])
    print("VERIFY", d.get("verification_uri"))
    print("EXPIRES", d.get("expires_in"), "INTERVAL", d.get("interval"))
