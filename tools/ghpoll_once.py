import json, os, time, requests
state = json.load(open(os.path.join(os.environ["TEMP"], "guiderun-gh-login.json"), encoding="utf-8"))
print("device_code len", len(state.get("device_code","")), "expires", state.get("expires_in"))
for i in range(4):
    try:
        r = requests.post("https://github.com/login/oauth/access_token", data={"client_id":"178c6fc778ccc68e1d6a","device_code":state["device_code"],"grant_type":"urn:ietf:params:oauth:grant-type:device_code"}, headers={"Accept":"application/json"}, timeout=25)
        print(i, r.status_code, r.text[:200])
        d = r.json()
        if d.get("access_token"):
            open(os.path.join(os.environ["TEMP"], "guiderun-gh-token.txt"), "w").write(d["access_token"])
            print("SAVED TOKEN"); break
        if d.get("error") in ("expired_token", "access_denied"):
            break
    except Exception as e:
        print(i, "ERR", repr(e)[:100]); time.sleep(2)
