"""Refresh the weather doc for the China Winter 2026 page (runs on GitHub Actions every 3 hours).
Sources: CMA station forecasts (first days), Open-Meteo (to ~14 days ahead, with snow hours),
3-year Open-Meteo archive average for days beyond forecast range. Writes trip/weather via cw_admin_set_doc."""
import collections, datetime, json, os, sys, urllib.request

SB = "https://kjvfandyivmeuufirjnv.supabase.co/rest/v1/rpc/cw_admin_set_doc"
KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImtqdmZhbmR5aXZtZXV1Zmlyam52Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTUwOTMwNTksImV4cCI6MjExMDY2OTA1OX0.fLNoNtpNi2G5mHRKQFnjOsbp_e5MUBK19sF-mTEvzIU"
# one entry per trip day (Dec 1..16): lat, lon, place, CMA station id
PLC = [
    (23.13, 113.26, "Guangzhou", "59287"), (45.77, 126.62, "Harbin", "50953"), (45.77, 126.62, "Harbin", "50953"),
    (45.77, 126.62, "Harbin", "50953"), (44.9, 128.55, "Yabuli", "50968"), (44.5, 129.1, "Xuexiang", "54092"),
    (44.5, 129.1, "Xuexiang", "54092"), (42.42, 128.13, "Erdaobaihe", "54285"), (42.42, 128.13, "Erdaobaihe", "54285"),
    (43.84, 126.55, "Jilin City", "54172"), (43.84, 126.55, "Jilin City", "54172"), (43.84, 126.55, "Jilin City", "54172"),
    (43.84, 126.55, "Jilin City", "54172"), (43.88, 125.32, "Changchun", "54161"), (43.88, 125.32, "Changchun", "54161"),
    (22.54, 114.06, "Shenzhen", "59493"),
]


def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def cma_code(t):
    for key, c in (("雨夹雪", 67), ("大雪", 75), ("暴雪", 75), ("中雪", 73), ("雪", 71), ("雷", 95), ("雨", 61), ("雾", 45), ("霾", 45), ("阴", 3), ("多云", 2), ("晴", 0)):
        if key in t:
            return c
    return 3


def main():
    secret = os.environ.get("CW_ADMIN", "").strip()
    if not secret:
        print("CW_ADMIN kosong")
        return 1
    now = datetime.datetime.now(datetime.timezone.utc)
    today = (now + datetime.timedelta(hours=8)).date()
    cma = {}
    for sid in {p[3] for p in PLC}:
        try:
            j = get("https://weather.cma.cn/api/weather/view?stationid=" + sid)["data"]["daily"]
            cma[sid] = {d["date"].replace("/", "-"): d for d in j}
        except Exception as e:
            print("CMA gagal", sid, str(e)[:80])
    om = {}

    def forecast(la, lo):
        k = (la, lo)
        if k not in om:
            om[k] = get("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum&hourly=snowfall&timezone=Asia%%2FShanghai&forecast_days=16" % (la, lo))
        return om[k]

    days = []
    for i, (la, lo, name, sid) in enumerate(PLC):
        d = datetime.date(2026, 12, i + 1)
        ds = d.isoformat()
        ahead = (d - today).days
        e = None
        c = cma.get(sid, {}).get(ds)
        w = None
        if ahead <= 14:
            try:
                w = forecast(la, lo)
            except Exception as ex:
                print("Open-Meteo gagal", name, str(ex)[:80])
        k = w["daily"]["time"].index(ds) if w and ds in w["daily"]["time"] else -1
        if k >= 0 and w["daily"]["weather_code"][k] is None:
            k = -1
        if c:
            texts = [c["dayText"], c["nightText"]]
            txt = next((t for t in texts if "雪" in t), next((t for t in texts if "雨" in t), c["dayText"]))
            e = dict(c=cma_code(txt), h=round(c["high"]), l=round(c["low"]), s="f", o="cma",
                     t=c["dayText"] + ("/" + c["nightText"] if c["nightText"] != c["dayText"] else ""))
        elif k >= 0:
            dl = w["daily"]
            e = dict(c=int(dl["weather_code"][k]), h=round(dl["temperature_2m_max"][k]), l=round(dl["temperature_2m_min"][k]), s="f", o="om")
        if e is not None and k >= 0:
            dl = w["daily"]
            e["sn"] = round(dl["snowfall_sum"][k] or 0, 1)
            e["p"] = round(dl["precipitation_sum"][k] or 0, 1)
            hrs = [int(t[11:13]) for t, v in zip(w["hourly"]["time"], w["hourly"]["snowfall"]) if t.startswith(ds) and (v or 0) >= 0.1]
            rg = []
            for x in hrs:
                if rg and rg[-1][1] == x:
                    rg[-1][1] = x + 1
                else:
                    rg.append([x, x + 1])
            e["sh"] = ["%02d:00–%02d:00" % (a, b) for a, b in rg]
        if e is None:
            H, L, C, SN, P = [], [], [], [], []
            for y in (2023, 2024, 2025):
                dd = "%d-12-%02d" % (y, i + 1)
                a = get("https://archive-api.open-meteo.com/v1/archive?latitude=%s&longitude=%s&start_date=%s&end_date=%s&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum&timezone=Asia%%2FShanghai" % (la, lo, dd, dd))["daily"]
                H.append(a["temperature_2m_max"][0]); L.append(a["temperature_2m_min"][0]); C.append(a["weather_code"][0])
                SN.append(a["snowfall_sum"][0] or 0); P.append(a["precipitation_sum"][0] or 0)
            e = dict(c=int(collections.Counter(C).most_common(1)[0][0]), h=round(sum(H) / 3), l=round(sum(L) / 3), s="n", o="avg",
                     sn=round(sum(SN) / 3, 1), p=round(sum(P) / 3, 1))
        days.append(e)
    doc = {"days": days, "u": now.strftime("%Y-%m-%dT%H:%M:%S.000Z")}
    body = json.dumps({"p_admin": secret, "p_path": "trip/weather", "p_data": doc}).encode("utf-8")
    req = urllib.request.Request(SB, data=body, method="POST", headers={"apikey": KEY, "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        print("weather:", json.load(r), doc["u"], "cma" if cma else "tanpa-cma")
    return 0


if __name__ == "__main__":
    sys.exit(main())
