#!/usr/bin/env python3
"""Build bundled fundamentals snapshot from EquityLK public company pages.
Real filings-derived data only; missing fields stay null (shown Not available).
Also pulls dividend events per company. Output: app assets fundamentals.json
"""
import json, re, sys, urllib.request, concurrent.futures, datetime, html as htmlmod

UA = {"User-Agent": "Mozilla/5.0 (Atlas personal app snapshot)"}

def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf8", "ignore")

def cse_symbols():
    req = urllib.request.Request("https://www.cse.lk/api/tradeSummary",
        data=b"{}", headers={"Content-Type": "application/json", **UA})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    return d["reqTradeSummery"]

def extract_rows(u, freq):
    i = u.find(f'"{freq}":{{"rows":[')
    if i < 0: return []
    j = u.find("[", i); depth = 0
    for k in range(j, len(u)):
        if u[k] == "[": depth += 1
        elif u[k] == "]":
            depth -= 1
            if depth == 0:
                try: return json.loads(u[j:k+1])
                except Exception: return []
    return []

def slim_row(r):
    keys = ["periodEnd","periodLabel","revenue","netProfit","eps","dividendPerShare",
            "totalEquity","totalLiabilities","totalDebt","netAssetsPerShare",
            "revenueYoyPct","netProfitYoyPct","epsYoyPct","roePct","cfoPeriod"]
    return {k: r.get(k) for k in keys}


FIN_KW = ("financial statement","interim financial","quarterly","annual report",
          "audited financial","unaudited financial","financial results","interim report")
DIV_KW = ("dividend",)
def classify_filing(title):
    t = title.lower()
    if any(k in t for k in DIV_KW): return "dividend"
    if any(k in t for k in FIN_KW): return "financial"
    return "announcement"
def parse_filings(page_html):
    """CSE filing PDFs listed on EquityLK company page: date, title, cdn.cse.lk PDF URL.
    Original PDFs are hosted by CSE (cdn.cse.lk); EquityLK only indexes them."""
    out, seen = [], set()
    pat = re.compile(r'CSE filing</span><span>·</span><span>([^<]+)</span></div>'
                     r'<a href="(https://cdn\.cse\.lk/[^"]+\.pdf)"[^>]*><span[^>]*>([^<]+)</span>')
    for date, url, title in pat.findall(page_html):
        title = htmlmod.unescape(title).strip()
        if url in seen: continue
        seen.add(url)
        try: iso = datetime.datetime.strptime(date.strip(), "%b %d, %Y").date().isoformat()
        except Exception: iso = None
        out.append({"date": iso, "title": title[:140],
                    "type": classify_filing(title), "url": url})
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    return out[:8]
def filings_only(sym):
    base = sym.split(".")[0]
    try:
        u = get(f"https://equitylk.lk/stocks/{base}")
        return sym, parse_filings(u)
    except Exception:
        return sym, []

def company(sym):
    base = sym.split(".")[0]
    out = {"symbol": sym, "base": base}
    try:
        u = get(f"https://equitylk.lk/stocks/{base}").replace('\\"', '"')
        # own metrics object among peers
        for m in re.finditer(r'\{[^{}]*"pe":[^{}]*\}', u):
            try: o = json.loads(m.group(0))
            except Exception: continue
            if o.get("symbol") == sym:
                for k in ["name","sector","industry","marketCap","pe","pb","eps","divYield","roePct","active","epsPeriodEnd","epsQuartersBehind"]:
                    out[k] = o.get(k)
                break
        fl = parse_filings(u)
        if fl:
            out["filings"] = fl
            fin = [x for x in fl if x["type"] == "financial"]
            if fin: out["latestFinancialFiling"] = fin[0]
        wm = re.search(r'"sameAs":\["(https?://[^"]+)"\]', u)
        if wm: out["website"] = wm.group(1)
        annual = [slim_row(r) for r in extract_rows(u, "annual")[:12]]
        quarterly = [slim_row(r) for r in extract_rows(u, "quarterly")[:12]]
        if annual: out["annual"] = annual
        if quarterly: out["quarterly"] = quarterly
    except Exception as e:
        out["error"] = str(e)[:80]
    try:
        ev = json.loads(get(f"https://equitylk.lk/api/stocks/{base}/events?range=1Y"))
        divs = []
        for e in ev.get("events", []):
            ca = e.get("ca") or {}
            if ca.get("type") == "dividend" and ca.get("amount") is not None:
                divs.append({"amount": ca["amount"], "exDate": ca.get("exDate"),
                             "paymentDate": ca.get("paymentDate"), "type": ca.get("dividendType")})
        if divs: out["dividends"] = divs
    except Exception:
        pass
    return out

def main():
    rows = cse_symbols()
    syms = [r["symbol"] for r in rows]
    print(f"{len(syms)} CSE listings", file=sys.stderr)
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for i, res in enumerate(ex.map(company, syms)):
            results[res["symbol"]] = res
            if i % 50 == 0: print(i, file=sys.stderr)
    ok = sum(1 for r in results.values() if r.get("pe") is not None or r.get("eps") is not None)
    snap = {"filingsSource": "CSE announcement PDFs (cdn.cse.lk) indexed on EquityLK company pages",
            "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "source": "EquityLK (filings-derived from CSE company filings)",
            "priceSource": "Colombo Stock Exchange cse.lk delayed market data (fetched live in app)",
            "announcementsSource": "CSE company profile https://www.cse.lk/company-profile?symbol=<SYMBOL>",
            "count": len(results),
            "withFundamentals": ok, "companies": results}
    path = "app/src/main/assets/fundamentals.json"
    with open(path, "w") as f: json.dump(snap, f, separators=(",", ":"))
    print(f"wrote {path}: {len(results)} companies, {ok} with fundamentals", file=sys.stderr)

def enrich_filings():
    """Merge filing PDFs into existing snapshot without refetching fundamentals."""
    path = "app/src/main/assets/fundamentals.json"
    snap = json.load(open(path))
    syms = list(snap["companies"].keys())
    print(f"enriching filings for {len(syms)} companies", file=sys.stderr)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for sym, fl in ex.map(filings_only, syms):
            if fl:
                snap["companies"][sym]["filings"] = fl
                fin = [x for x in fl if x["type"] == "financial"]
                if fin: snap["companies"][sym]["latestFinancialFiling"] = fin[0]
    snap["filingsSource"] = "CSE announcement PDFs (cdn.cse.lk) indexed on EquityLK company pages"
    snap["filingsRetrievedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    n = sum(1 for c in snap["companies"].values() if c.get("filings"))
    nf = sum(1 for c in snap["companies"].values() if c.get("latestFinancialFiling"))
    nd = sum(1 for c in snap["companies"].values()
             if any(x["type"]=="dividend" for x in c.get("filings",[])))
    with open(path, "w") as f: json.dump(snap, f, separators=(",", ":"))
    print(f"filings: {n} companies, {nf} with financial-statement PDF, {nd} with dividend PDF", file=sys.stderr)

if __name__ == "__main__":
    if "--filings-only" in sys.argv: enrich_filings()
    else: main()
