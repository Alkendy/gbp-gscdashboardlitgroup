"""Membaca Sheet "CC - Leads Convertions by Ads" (semua tab bulanan) menjadi baris mingguan per kode iklan.

Satu baris = satu iklan (kode "Ad-XXX") dalam satu minggu: leads, appointment, revenue.
Logika pembacaan sama dengan dashboard Ads Performance sebelumnya:
- bagian diawali judul "<BRAND> - Leads ke Appointment per Minggu"
- baris "Jenis Ads" berisi rentang minggu (W1 (02/11-08/11), ...) sampai kolom "Total"
- baris berikutnya berisi sub-kolom Leads / Appt / Revenue per minggu
- kolom "Total Bulan Ini" dilewati (total dihitung dari kolom mingguan)
Minggu yang sama untuk kode yang sama yang muncul di dua tab hanya dihitung sekali.
"""
import datetime as dt
import io
import re

CODE_RX = re.compile(r"\bAd(?:\s*-\s*|\s+)([A-Z0-9&]{2,})")
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "mei": 5, "jun": 6, "jul": 7, "aug": 8, "agu": 8, "agt": 8,
          "sep": 9, "oct": 10, "okt": 10, "nov": 11, "dec": 12, "des": 12}


def code_of(text):
    m = CODE_RX.findall(str(text or ""))
    return ("Ad-" + m[-1].upper()) if m else None


def codes_in(text):
    return ["Ad-" + c.upper() for c in CODE_RX.findall(str(text or ""))]


def _today():
    return (dt.datetime.utcnow() + dt.timedelta(hours=7)).date()


def _year_for(month, today=None):
    t = today or _today()
    return t.year - 1 if month > t.month + 1 else t.year


def parse_range(hdr, today=None):
    m = re.search(r"(\d{1,2})/(\d{1,2})(?:\s*-\s*(\d{1,2})/(\d{1,2}))?", str(hdr))
    if not m:
        return None
    sd, sm = int(m.group(1)), int(m.group(2))
    ed = int(m.group(3)) if m.group(3) else sd
    em = int(m.group(4)) if m.group(4) else sm
    try:
        sy = _year_for(sm, today)
        s = dt.date(sy, sm, sd)
        ey = sy + 1 if em < sm else sy
        e = dt.date(ey, em, ed)
    except ValueError:
        return None
    if not (0 <= (e - s).days <= 20):
        e = s + dt.timedelta(days=6)
    return s.isoformat(), e.isoformat()


def to_num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s in ("", "-"):
        return None
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    s2 = re.sub(r"[^0-9,.-]", "", s)
    s2 = re.sub(r"\.(?=\d{3}(\D|$))", "", s2).replace(",", ".")
    try:
        return float(s2)
    except ValueError:
        return None


def to_price(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return float(s)
    d = re.sub(r"[^0-9]", "", s)
    return float(d) if d else None


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def parse_tabs(tabs, today=None):
    """tabs: list of (name, rows) where rows are lists of raw cell values."""
    out = []
    for tab, rows in tabs:
        section, heads, weeks, label_col = "", None, None, 0
        for raw in rows:
            cells = [_cell(c).strip() for c in raw]
            lower = [c.lower() for c in cells]
            sec = next((c for c in cells if re.search(r"leads ke appointment", c, re.I)), None)
            if sec:
                section = re.sub(r"\s*-\s*leads ke appointment.*$", "", sec, flags=re.I).strip()
                heads, weeks = None, None
                continue
            if "jenis ads" in lower and not weeks and "leads" not in lower:
                label_col = lower.index("jenis ads")
                heads = []
                for c in range(label_col + 1, len(cells)):
                    h = re.sub(r"\s+", " ", cells[c])
                    if not h:
                        continue
                    if re.search(r"total", h, re.I):
                        heads.append({"col": c, "total": True})
                        break
                    heads.append({"col": c, "range": parse_range(h, today)})
                continue
            if heads and "leads" in lower:
                weeks = []
                for i, hd in enumerate(heads):
                    if hd.get("total"):
                        break
                    end = heads[i + 1]["col"] if i + 1 < len(heads) else len(cells)

                    def find(rx, a=hd["col"], b=end):
                        for c in range(a, min(b, len(lower))):
                            if re.search(rx, lower[c]):
                                return c
                        return -1
                    weeks.append({"range": hd.get("range"), "L": find(r"^leads$"), "A": find(r"^(appt|appointment)"), "R": find(r"^revenue")})
                heads = None
                continue
            label = cells[label_col] if label_col < len(cells) else ""
            code = code_of(label)
            if weeks and code and not re.fullmatch(r"total", label, re.I):
                for w in weeks:
                    if not w["range"]:
                        continue
                    get = lambda k: raw[w[k]] if 0 <= w[k] < len(raw) else None  # noqa: E731
                    L, A, R = to_num(get("L")), to_num(get("A")), to_price(get("R"))
                    if L is None and A is None and not R:
                        continue
                    out.append({"tab": tab.strip(), "section": section, "label": label, "code": code,
                                "date": w["range"][0], "date_end": w["range"][1],
                                "leads": L or 0, "appts": A or 0, "revenue": R or 0})
    # satu kode + satu minggu dihitung sekali (minggu yang sama bisa muncul di dua tab bulanan)
    best = {}
    for r in out:
        k = (r["code"], r["date"], r["date_end"])
        if k not in best or (r["leads"] + r["appts"] + r["revenue"]) > (best[k]["leads"] + best[k]["appts"] + best[k]["revenue"]):
            best[k] = r
    return sorted(best.values(), key=lambda r: (r["date"], r["code"]))


def parse_xlsx(xlsx_bytes, today=None):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True, read_only=True)
    tabs = []
    for ws in wb.worksheets:
        # semua tab dibaca: ekspor Excel memotong/mengganti nama tab (mis. "Sheet7"),
        # sedangkan bagian data dikenali dari judul "... Leads ke Appointment per Minggu"
        tabs.append((ws.title, [list(r) for r in ws.iter_rows(values_only=True)]))
    return parse_tabs(tabs, today)
