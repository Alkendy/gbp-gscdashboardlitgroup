"""Mengambil data iklan (Meta Ads & Google Ads) dari Windsor.ai untuk halaman Advertising Performance.

Dipanggil otomatis di akhir scripts/update_social.py (memakai secret WINDSOR_API_KEY yang sama).
Menulis data/ads_*.json yang dibaca oleh ads.html. Data dibuat ringkas (kolom berurutan) agar halaman ringan.
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import update_social as us  # noqa: E402  (call, fetch_range, save, KEY)

DAYS = 200
MSG = "actions_onsite_conversion_messaging_conversation_started_7d"
num = lambda v: float(v) if v not in (None, "") else 0.0  # noqa: E731


def meta_campaigns(start, end):
    rows = us.fetch_range("facebook", ["date", "account_name", "campaign_id", "campaign", "campaign_effective_status",
                                        "campaign_objective", "spend", "impressions", "reach", "clicks",
                                        "instagram_profile_visits", MSG], start, end)
    camps, out = {}, []
    for r in rows:
        cid = str(r.get("campaign_id") or "")
        if not cid:
            continue
        camps[cid] = {"n": r.get("campaign") or "", "a": r.get("account_name") or "",
                      "s": r.get("campaign_effective_status") or "", "o": r.get("campaign_objective") or ""}
        out.append([str(r.get("date"))[:10], cid, num(r.get("spend")), num(r.get("impressions")), num(r.get("reach")),
                    num(r.get("clicks")), num(r.get("instagram_profile_visits")), num(r.get(MSG))])
    return {"campaigns": camps, "rows": out}


def meta_ads(start, end):
    daily = us.fetch_range("facebook", ["date", "ad_id", "campaign_id", "spend", "impressions", "clicks", MSG], start, end)
    rows = [[str(r.get("date"))[:10], str(r.get("ad_id")), num(r.get("spend")), num(r.get("impressions")),
             num(r.get("clicks")), num(r.get(MSG))] for r in daily if r.get("ad_id")]
    # info materi iklan: diambil per 30 hari, versi terbaru dipakai (gambar, teks, status)
    ads, cur = {}, start
    while cur <= end:
        stop = min(cur + dt.timedelta(days=us.CHUNK_DAYS - 1), end)
        try:
            info = us.call("facebook", ["account_name", "campaign_id", "ad_id", "ad_name", "effective_status", "thumbnail_url",
                                        "title", "body", "call_to_action_type"], cur.isoformat(), stop.isoformat())
        except Exception as e:  # noqa: BLE001
            print(f"  info iklan {cur}..{stop} dilewati: {e}")
            info = []
        for r in info:
            aid = str(r.get("ad_id") or "")
            if not aid:
                continue
            body = (r.get("body") or "").strip()
            ads[aid] = {"n": r.get("ad_name") or "", "c": str(r.get("campaign_id") or ""), "a": r.get("account_name") or "",
                        "s": r.get("effective_status") or "", "img": r.get("thumbnail_url") or "",
                        "t": r.get("title") or "", "b": body[:400], "cta": r.get("call_to_action_type") or ""}
        cur = stop + dt.timedelta(days=1)
    return {"ads": ads, "rows": rows}


def google(start, end):
    rows = us.fetch_range("google_ads", ["date", "account_name", "campaign", "campaign_status", "campaign_type",
                                          "cost", "impressions", "clicks", "conversions"], start, end)
    return {"rows": [[str(r.get("date"))[:10], r.get("account_name") or "", r.get("campaign") or "",
                      r.get("campaign_status") or "", r.get("campaign_type") or "", num(r.get("cost")),
                      num(r.get("impressions")), num(r.get("clicks")), num(r.get("conversions"))] for r in rows]}


def _jkt_today():
    return (dt.datetime.utcnow() + dt.timedelta(hours=7)).date()


def reach_windows():
    """Reach per campaign untuk rentang yang sering dipakai, supaya Frequency (impressions ÷ reach)
    sama dengan cara hitung Ads Manager. Rentang lain di halaman memakai perkiraan dari reach harian."""
    y = _jkt_today() - dt.timedelta(days=1)
    wins = []
    for n in (7, 14, 30):
        s = y - dt.timedelta(days=n - 1)
        wins.append((s, y))
    m = dt.date(y.year, y.month, 1)
    for _ in range(4):
        last = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        wins.append((m, min(last, y)))
        m = (m - dt.timedelta(days=1)).replace(day=1)
    allw = []
    for s, e in wins:
        n = (e - s).days + 1
        pe = s - dt.timedelta(days=1)
        allw += [(s, e), (pe - dt.timedelta(days=n - 1), pe)]
    out = {}
    for s, e in dict.fromkeys(allw):
        key = s.isoformat() + "|" + e.isoformat()
        try:
            rows = us.call("facebook", ["campaign_id", "reach"], s.isoformat(), e.isoformat())
        except Exception as ex:  # noqa: BLE001
            print(f"  reach {key} dilewati: {ex}")
            continue
        out[key] = {str(r.get("campaign_id")): num(r.get("reach")) for r in rows if r.get("campaign_id")}
    return {"windows": out}


CC_SHEET_ID = "1vAeNz2MjdoVPszEUksVa2pWjzJ4FQA6wfGtENbVLBnE"


def cc_sheet(start, end):
    """Sheet CC (leads, appointment, revenue per kode iklan per minggu) dari Google Drive."""
    import ads_cc
    raw, err = None, None
    try:  # akun robot yang sama dengan data GBP/GSC
        import update_data as ud
        raw = ud.export(ud.drive(), CC_SHEET_ID, ud.XLSX)
    except Exception as e:  # noqa: BLE001
        err = e
    if raw is None:  # cadangan: sheet dibagikan "siapa saja yang memiliki link"
        import urllib.request
        url = f"https://docs.google.com/spreadsheets/d/{CC_SHEET_ID}/export?format=xlsx"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "lit-dashboard-bot"}), timeout=120) as r:
                raw = r.read()
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"Sheet CC tidak bisa dibaca (akun robot: {err}; link: {e})") from None
    rows = ads_cc.parse_xlsx(raw)
    if not rows:
        raise RuntimeError("Sheet CC terbaca tetapi tidak ada baris mingguan")
    return {"rows": [[r["date"], r["date_end"], r["code"], r["section"], r["label"][:200], r["leads"], r["appts"], r["revenue"]] for r in rows]}


def main():
    if not us.KEY:
        sys.exit("WINDSOR_API_KEY belum diisi di GitHub Secrets.")
    end = dt.date.today()
    start = end - dt.timedelta(days=DAYS)
    failed = []
    for name, job in [("ads_meta_campaigns", meta_campaigns), ("ads_meta_ads", meta_ads), ("ads_google", google),
                      ("ads_reach", lambda a, b: reach_windows()), ("ads_cc", cc_sheet)]:
        print(f"Mengambil {name} …")
        try:
            data = job(start, end)
            us.save(name, data)
        except Exception as e:  # noqa: BLE001
            print(f"GAGAL {name}: {e}")
            failed.append(name)
    us.save("ads_meta", {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "failed": failed})
    if failed:
        sys.exit("Sebagian data iklan gagal diambil: " + ", ".join(failed))


if __name__ == "__main__":
    main()
