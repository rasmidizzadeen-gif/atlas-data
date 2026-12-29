# Atlas — Your Personal CSE Investor (Android)

Personal CSE investing advisor app. Package `com.atlas.investor`, version 1.0.6.
Single-activity WebView app with native Google Sign-In + Firebase sync bridge.

## What it does
- Home: "What should I do this month", portfolio Rs + AED, ASPI / S&P SL20,
  profit-loss chart, portfolio health, what-changed feed.
- All CSE companies: search, filters, ranking, traffic-light quality label
  (🟢 Good to watch / 🟡 Wait / 🔴 Avoid) **plus** a clear buy verdict
  (Good to buy now / Wait / Do not buy) with simple reasons and a suggested
  maximum amount from your plan. "Good to buy now" means it passes your
  safety rules at the delayed price — always check the live ATrad price
  before ordering. No profit is ever guaranteed.
- Company page: easy answers, score breakdown, timing (trend, volume,
  too-hot), report period, dividend history, price + profit charts.
- Investment plan: amount one-time or monthly, Safe/Balanced/Growth,
  per-company Rs/%/shares with caps, cash/wait portion, commission and
  leftover reconciled exactly, −30% loss shown in rupees.
- His 10 holdings preloaded (editable), too-big warnings, watchlist with
  in-app target alerts, money calculator, dividend calendar, safety check,
  decision journal, compare 2–5, free Ask Atlas chat (rule/data based,
  no external AI API, no cost).
- Investor mindset built in: safety first, emergency/sister money never
  invested, quality 80% / timing 20%, no auto-trading, no broker credentials.


## Daily auto-update (one-time GitHub setup — NOT live until done)
Prices refresh from cse.lk on every app open (delayed, labelled) with no
setup. Company reports / CSE PDF data / dividends update daily once this
free pipeline is set up:
1. Create a free GitHub account (if none) and a new **public** repository,
   e.g. `atlas-data`.
2. Upload this `atlas-android` folder contents to the repo (must include
   `tools/`, `app/src/main/assets/fundamentals.json`, and
   `.github/workflows/atlas-daily.yml`).
3. Repo **Settings → Pages → Source: GitHub Actions**.
4. Repo **Actions** tab → "Atlas daily data update" → **Run workflow**
   (first run). It also runs daily 01:30 UTC automatically after that.
5. Your snapshot URL will be
   `https://<github-username>.github.io/atlas-data/snapshot.json`
   Open it in a browser to confirm JSON loads.
6. In Atlas: **Profile → Daily data update URL** → paste that URL → Save.
   Atlas then checks once a day on open, downloads only if newer, caches
   on phone, shows "Data updated: date" on Home, warns if >3 days old.
Until step 6, app plainly shows bundled snapshot date — daily PDF updates
are not live. Manual refresh anytime: `python3 tools/update_snapshot.py`.

## Data sources (real only, labelled) — provenance + CSE PDF layer (1.0.7)
Genuine sources only; original company reports/announcements are published
by the Colombo Stock Exchange (CSE). Atlas never invents a number:
missing or conflicting data caps the score and is labelled "not verified".
- Prices: free delayed cse.lk endpoints (tradeSummary, marketStatus,
  aspiData, snpData, companyInfoSummery). Labelled "Delayed prices" with
  date/time. If refresh fails, last good snapshot stays, labelled stale.
  Never live/ATrad prices.
- Fundamentals: bundled snapshot (`app/src/main/assets/fundamentals.json`,
  283 listings, 259 with fundamentals, snapshot date inside file) derived
  by EquityLK from company filings submitted to CSE. Opening a company
  re-fetches its EquityLK page/prices/dividend events. Company page shows
  a Sources block (CSE company profile/announcements link
  `cse.lk/company-profile?symbol=<SYMBOL>`, EquityLK page, company website
  when present in data — 204/283 found 29 Dec 2026), field-level source +
  report-period labels, and safety checks pass/fail/not-checked.
- Cross-checks in scoring: P/E vs CSE price÷EPS, P/B vs price÷NAV/share,
  dividend yield vs past cash dividends÷price. Conflict, stale report
  period (>210 days or ≥2 quarters behind), or no report data = score cap
  + "not verified" + buy verdict max Wait. Stage 3 / capital / free-float
  are not in the free source: labelled not checked, finance score cap 89.
- AED rate: open.er-api.com with jsDelivr exchange-api fallback + manual
  override in Profile. For display only, not a bank rate.
- Update cadence: prices on open/refresh; company numbers on company-page
  open; bundled snapshot rebuilt per app update
  (`python3 tools/make_snapshot.py`). New CSE reports can lag 1–3 days in
  free filings data; quarterly filings are due within 45 days (final
  quarter 2 months), so report periods can look old while correct.
- Official CSE PDFs (1.0.7): `tools/pdf_extract.py` pulls each company's
  quarterly/annual report PDFs from CSE (`POST cse.lk/api/financials`,
  cdn.cse.lk) plus latest dividend announcement PDF/DPS/XD/payment
  (`getAnnouncementByCompany`/`getAnnouncementById`), extracts text with
  pdftotext and parses EPS/profit/revenue/assets/liabilities/equity/NAV.
  Stored as `reports` + `pdfData` in snapshot. Confidence high only when
  extracted EPS/profit matches filings data; conflict = score cap 74 +
  not verified; newer quarterly PDF than snapshot = cap 79
  "New report available — score updating". Refresh:
  `python3 tools/make_snapshot.py --filings-only` (announcement PDFs) and
  `python3 tools/pdf_extract.py --all` (statement PDFs + extraction).
- In-app: More → Data sources explains pipeline, score inputs, caps and
  limits in simple words. Price chart includes a visual RSI gauge
  (0–30 too cold, 30–70 normal, 70–100 too hot, marker at current RSI).

## Google login + save to his Google (ACTIVE)
Firebase project `atlas-investor-e2209`, package `com.atlas.investor`.
`app/google-services.json` is included, so Google Sign-In + Firestore sync
are active in the APK. Authentication → Google is enabled and Firestore
Database is created (user-confirmed). Holdings, plan, watchlist, journal,
chat and settings sync to `users/{uid}/appdata/state` under his account;
name/photo come from Google. Reinstall / new phone + sign in restores data.

**Firestore rules** — if production-mode default rules block sync, paste
these owner-only rules in Firebase Console → Firestore Database → Rules:

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    // Each signed-in user can read/write ONLY their own data.
    match /users/{userId}/{document=**} {
      allow read, write: if request.auth != null && request.auth.uid == userId;
    }
  }
}
```
(Same text in `firestore.rules`.)

## Signing — do not change
APK is signed with `atlas-debug.keystore` (alias `androiddebugkey`,
passwords `android`). SHA-1:
`7B:B3:C3:E1:DA:AC:AE:B3:A6:C9:CF:A9:7F:F8:6B:74:73:6A:0C:13`
This SHA-1 is registered in Firebase; changing the keystore breaks Google
login and update-over-install. Keep this keystore safe and backed up.

## Build
Gradle files are complete (`./gradlew assembleRelease`) for a normal
machine. In this VM the Gradle daemon cannot start (daemon handshake
failure), so the shipped APK was built with the equivalent manual route:
`python3 tools/manual_build.py` — resolves the same Firebase/Play-services
dependencies from Google Maven + Maven Central, merges resources/manifests
with aapt2, compiles with javac, dexes with d8, signs with the Atlas
keystore. Output: `~/workspace/your_files/Atlas-1.0.6.apk`.
Dropping in a new `app/google-services.json` and rebuilding reactivates /
updates Firebase with zero other changes.

## Install
Files → Downloads → tap `Atlas-1.0.6.apk`. Play Protect "Install anyway"
is expected for a sideloaded APK. Permissions: INTERNET,
ACCESS_NETWORK_STATE (+ READ_GSERVICES added by Play services). No
notification permission; watchlist alerts are in-app only.

## Known gaps (honest)
- Prices are delayed, never live/ATrad. New-report score updates can lag
  CSE by 1–3 days through the free source.
- Dividend payment dates mostly unavailable in free data.
- Ask Atlas is rule/data-based, not a live AI model; deeper research via
  Chiko in Muse.
- Google login/sync and layout need his phone test to confirm.
