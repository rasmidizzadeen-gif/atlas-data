#!/usr/bin/env python3
"""Daily Atlas snapshot update: fundamentals + CSE filing PDFs + PDF extraction.

Run by GitHub Actions daily (see .github/workflows/atlas-daily.yml) or manually:
  python3 tools/update_snapshot.py [output.json]

Steps:
  1. tools/make_snapshot.py          -> fundamentals from EquityLK filings data
  2. tools/make_snapshot.py --filings-only -> CSE announcement PDF links
  3. tools/pdf_extract.py --all      -> CSE statement PDFs + extracted values
Output defaults to snapshot.json in repo root (published to GitHub Pages).
Atlas app checks that URL once a day on open and downloads only if newer.
Requires: python3, pdftotext (poppler-utils).
"""
import shutil, subprocess, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def run(*args):
    print("+", " ".join(args), flush=True)
    subprocess.run([sys.executable, *args], cwd=ROOT, check=True)

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "snapshot.json")
    run("tools/make_snapshot.py")
    run("tools/make_snapshot.py", "--filings-only")
    run("tools/pdf_extract.py", "--all")
    try:
        run("tools/history.py")  # 10y+ weekly history, CSE-verified >=95% or quarantined
    except Exception as e:
        print("history step failed, keeping snapshot without long history:", e)
    shutil.copyfile(os.path.join(ROOT, "app/src/main/assets/fundamentals.json"), out)
    print("wrote", out, os.path.getsize(out), "bytes")

if __name__ == "__main__":
    main()
