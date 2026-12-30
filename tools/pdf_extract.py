#!/usr/bin/env python3
"""Extract key figures from official CSE financial-statement PDFs.

Route (free, genuine source):
  POST https://www.cse.lk/api/financials  (form: symbol=CFIN.N0000)
    -> infoQuarterlyData / infoAnnualData with cdn.cse.lk PDF paths
  POST https://www.cse.lk/api/getAnnouncementByCompany (form: symbol)
    -> dividend announcements; POST getAnnouncementById -> PDF docs + DPS/xd/payment

Downloads latest quarterly PDF, runs pdftotext -layout, parses labelled lines.
Never invents numbers: a field is stored only when its label line is found;
confidence=high only when extracted EPS/profit cross-checks the EquityLK
snapshot quarter within tolerance. Low confidence -> values kept for display
beside EquityLK but NOT used by score; parse failure -> pdfData.status only.

Usage:
  python3 tools/pdf_extract.py CFIN.N0000 SAMP.N0000 ...   # named companies
  python3 tools/pdf_extract.py --all                       # every snapshot company
Merges pdfData + reports (PDF links) into app/src/main/assets/fundamentals.json
"""
import json, re, sys, os, subprocess, tempfile, urllib.request, urllib.parse
import concurrent.futures, datetime

UA = {"User-Agent": "Mozilla/5.0 (Atlas personal app snapshot)"}
SNAP = "app/src/main/assets/fundamentals.json"
NUM = r"\(?-?[\d,]+\.?\d*\)?"

def post_form(ep, data):
    req = urllib.request.Request("https://www.cse.lk/api/" + ep,
        data=urllib.parse.urlencode(data).encode(),
        headers={**UA, "Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

def get_bytes(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def pdf_text(url):
    raw = get_bytes(url)
    if not raw[:4] == b"%PDF":
        raise ValueError("not a PDF")
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(raw); path = f.name
    try:
        out = subprocess.run(["pdftotext", "-layout", path, "-"],
                             capture_output=True, timeout=120)
        return out.stdout.decode("utf8", "ignore")
    finally:
        os.unlink(path)

def nums(line):
    vals = []
    for tok in re.findall(NUM, line):
        t = tok.replace(",", "")
        neg = t.startswith("(")
        t = t.strip("()")
        try:
            v = float(t)
        except ValueError:
            continue
        vals.append(-v if neg else v)
    return vals

def find_line(text, patterns):
    """First line matching any pattern that contains a number; returns (line, values)."""
    for line in text.splitlines():
        low = line.lower()
        if any(re.search(p, low) for p in patterns):
            v = nums(re.sub(r"^\s*[\d.]+\s+", "", line))
            # drop leading note-reference numbers like '12' before label handled by caller patterns
            if v:
                return line.strip(), v
    return None, []

def scale_of(text):
    head = text[:30000].lower()
    if "rs.'000" in head or 'rs."000' in head or "rs. '000" in head or "in thousands" in head:
        return 1000
    if "rs. mn" in head or "rs.mn" in head or "in millions" in head or "lkr million" in head:
        return 1_000_000
    return 1

def parse_pdf(text):
    """Return dict of extracted fields (Rs, not thousands) + raw matched lines."""
    sc = scale_of(text)
    out, evidence = {}, {}
    # EPS basic: collect candidate values from EPS lines
    eps_vals = []
    for line in text.splitlines():
        low = line.lower()
        if ("earnings per share" in low or re.search(r"\beps\b", low)) and \
           ("basic" in low or "diluted" in low or "earnings per share" in low):
            v = [x for x in nums(line) if abs(x) < 10000]
            if v:
                eps_vals.extend(v[:4])
                evidence.setdefault("epsLine", line.strip()[:160])
    if eps_vals:
        out["epsCandidates"] = eps_vals[:8]
    for key, pats, money in [
        ("profitAfterTax", [r"profit for the (period|year|quarter)\b",
                            r"profit after tax", r"net profit for the"], True),
        ("revenue", [r"^\s*(total\s+)?revenue\b", r"^\s*gross income\b",
                     r"^\s*total income\b", r"^\s*income\s*$", r"^\s*income\s+[\d(]"], True),
        ("totalAssets", [r"total assets"], True),
        ("totalLiabilities", [r"total liabilities"], True),
        ("totalEquity", [r"total equity", r"total shareholders.?\s*(funds|equity)"], True),
        ("navPerShare", [r"net asset[s]? value per share", r"net assets value per share"], False),
    ]:
        # table lines only: reject narrative sentences (% / Bn / million / verbs)
        line, v = None, []
        for cand_line in text.splitlines():
            low = cand_line.lower()
            if not any(re.search(p, low) for p in pats):
                continue
            if money and re.search(r"%|\bbn\b|million|billion|\btn\b|increas|reached|expanded|growth", low):
                continue
            vals = nums(cand_line)
            if money:
                vals = [x for x in vals if abs(x) >= 10000]
            if vals:
                line, v = cand_line.strip(), vals
                break
        if v:
            val = v[0] * sc if money else v[0]
            out[key] = val
            if not money:
                out[key + "Candidates"] = v[:6]
            evidence[key + "Line"] = line[:160]
    out["_evidence"] = evidence
    out["_scale"] = sc
    return out

def latest_reports(symbol):
    d = post_form("financials", {"symbol": symbol})
    def slim(rows, kind):
        out = []
        for r in (rows or [])[:4]:
            if not r.get("path"):
                continue
            out.append({"kind": kind, "title": (r.get("fileText") or kind).strip(),
                        "url": "https://cdn.cse.lk/" + r["path"].lstrip("/"),
                        "uploadedAt": datetime.datetime.fromtimestamp(
                            r["uploadedDate"] / 1000, datetime.timezone.utc).date().isoformat()
                        if r.get("uploadedDate") else None})
        return out
    return slim(d.get("infoQuarterlyData"), "quarterly") + slim(d.get("infoAnnualData"), "annual")

def latest_dividend(symbol):
    try:
        d = post_form("getAnnouncementByCompany", {"symbol": symbol})
        anns = [a for a in d.get("reqCompanyAnnouncement", [])
                if "DIVIDEND" in (a.get("announcementCategory") or "")]
        if not anns:
            return None
        a = anns[0]
        det = post_form("getAnnouncementById", {"announcementId": a["announcementId"]})
        base = det.get("reqBaseAnnouncement") or {}
        docs = det.get("reqAnnouncementDocs") or []
        pdf = next((x for x in docs if (x.get("fileUrl") or "").endswith(".pdf")), None)
        return {"date": a.get("dateOfAnnouncement"),
                "category": a.get("announcementCategory"),
                "dps": base.get("votingDivPerShare") or base.get("divPerShare"),
                "xd": base.get("xd"), "payment": base.get("payment"),
                "remarks": base.get("remarks"),
                "url": ("https://cdn.cse.lk/" + pdf["fileUrl"].lstrip("/")) if pdf else None}
    except Exception:
        return None

def close(a, b, tol=0.06):
    if a is None or b is None:
        return False
    return abs(a - b) <= max(tol * abs(b), 0.02)

def process(symbol, comp):
    result = {"symbol": symbol}
    try:
        reports = latest_reports(symbol)
    except Exception as e:
        result["pdfData"] = {"status": "no-pdf-route", "error": str(e)[:100]}
        return result
    result["reports"] = reports[:6]
    div = latest_dividend(symbol)
    if div:
        result["latestDividendAnnouncement"] = div
    q = next((r for r in reports if r["kind"] == "quarterly"), None)
    if not q:
        result["pdfData"] = {"status": "no-quarterly-pdf"}
        return result
    try:
        text = pdf_text(q["url"])
    except Exception as e:
        result["pdfData"] = {"status": "download-failed", "url": q["url"],
                             "title": q["title"], "error": str(e)[:100]}
        return result
    parsed = parse_pdf(text)
    snap_q = (comp.get("quarterly") or [{}])[0]
    # Scale validation: PDF may state Rs.'000 / Mn / plain Rs inconsistently.
    # Choose factor making extracted total equity match snapshot equity (Rs.'000).
    if parsed.get("totalEquity") and snap_q.get("totalEquity"):
        target = snap_q["totalEquity"] * 1000
        best = min((1, 1000, 1_000_000),
                   key=lambda f: abs(parsed["totalEquity"] * f / parsed.get("_scale", 1) - target))
        adj = best / parsed.get("_scale", 1)
        if adj != 1:
            for k in ("revenue", "profitAfterTax", "totalAssets",
                      "totalLiabilities", "totalEquity"):
                if parsed.get(k) is not None:
                    parsed[k] *= adj
            parsed["_scale"] = best
    # EPS: pick candidate matching snapshot quarter EPS (validates parse);
    # else first candidate but low confidence.
    eps, eps_match = None, False
    for cand in parsed.get("epsCandidates", []):
        if close(cand, snap_q.get("eps")):
            eps, eps_match = cand, True
            break
    if eps is None and parsed.get("epsCandidates"):
        eps = parsed["epsCandidates"][0]
    # Profit: snapshot netProfit is Rs.'000 quarter figure.
    profit = parsed.get("profitAfterTax")
    profit_match = close(profit, (snap_q.get("netProfit") or 0) * 1000, 0.08) if profit else False
    for cand in parsed.get("navPerShareCandidates", []):
        if close(cand, snap_q.get("netAssetsPerShare"), 0.03):
            parsed["navPerShare"] = cand
            break
    nav_match = close(parsed.get("navPerShare"), snap_q.get("netAssetsPerShare"), 0.03)
    extracted = {}
    if eps is not None:
        extracted["eps"] = eps
    for k in ("revenue", "profitAfterTax", "totalAssets", "totalLiabilities",
              "totalEquity", "navPerShare"):
        if parsed.get(k) is not None:
            extracted[k] = parsed[k]
    if div and div.get("dps") is not None:
        extracted["dividendPerShare"] = div["dps"]
    confidence = "high" if (eps_match or profit_match) else \
                 "medium" if extracted else "none"
    result["pdfData"] = {
        "status": "extracted" if extracted else "parse-failed",
        "confidence": confidence,
        "url": q["url"], "title": q["title"], "uploadedAt": q["uploadedAt"],
        "periodEnd": snap_q.get("periodEnd"),
        "extractedAt": datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
        "values": extracted,
        "checks": {"epsMatchesSnapshot": eps_match,
                   "profitMatchesSnapshot": bool(profit_match),
                   "navMatchesSnapshot": bool(nav_match)},
        "evidence": parsed.get("_evidence", {}),
    }
    return result

def main():
    snap = json.load(open(SNAP))
    comps = snap["companies"]
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    syms = list(comps.keys()) if "--all" in sys.argv else args
    if not syms:
        print(__doc__); return
    stats = {"high": 0, "medium": 0, "none": 0, "failed": 0}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(process, s, comps.get(s, {})): s for s in syms}
        for fut in concurrent.futures.as_completed(futs):
            s = futs[fut]
            try:
                r = fut.result()
            except Exception as e:
                print(s, "ERROR", e); stats["failed"] += 1; continue
            if s in comps:
                for k in ("reports", "latestDividendAnnouncement", "pdfData"):
                    if r.get(k) is not None:
                        comps[s][k] = r[k]
            pd = r.get("pdfData", {})
            conf = pd.get("confidence", "none")
            stats[conf if conf in stats else "failed"] += 1
            print(s, pd.get("status"), conf, pd.get("values", {}),
                  pd.get("checks", {}), flush=True)
    snap["pdfSource"] = ("CSE official financial-statement PDFs (cdn.cse.lk via "
                         "cse.lk/api/financials), extracted with pdftotext; "
                         "high confidence only when EPS/profit matches filings data")
    snap["pdfExtractedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(SNAP, "w") as f:
        json.dump(snap, f, separators=(",", ":"))
    print("COVERAGE", stats, "of", len(syms))

if __name__ == "__main__":
    main()
