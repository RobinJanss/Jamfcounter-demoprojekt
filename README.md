# Jamf Counter – Device Fleet Reporting for 87 School MDM Instances

A zero-dependency Python tool that queries the device inventory of **87 independent Jamf School (MDM) instances** in parallel and generates a formatted Excel report with charts – built during my voluntary social year (FSJ Digital) at the KreisMedienzentrum Konstanz, Germany.

![Report overview](docs/screenshot-overview.png)

## The real-world problem

The KreisMedienzentrum (district media center) manages iPads, Macs and Apple TVs for schools across the district of Konstanz. Every school runs its **own isolated Jamf School instance** – there is no central dashboard, no shared API, no way to ask "how many devices do we manage in total?"

Before this tool, answering that question meant logging into 87 web consoles by hand and copying numbers into a spreadsheet. That took hours and was outdated the moment it was finished. Device counts matter for license budgeting, replacement planning and OS update campaigns – so this was a recurring, genuinely painful task.

## What the tool does

- Queries all 87 instances **in parallel** (thread pool, capped at 15 concurrent connections)
- Generates a native **`.xlsx` report with four sheets**: per-school overview, device models, OS version distribution, and styled charts (doughnut + horizontal bars)
- **Syncs its instance list from a central cloud file** (password-protected Nextcloud share) – add a school once centrally, and every user of the tool picks it up on the next run
- Normalizes inconsistent API responses (different Jamf versions return device types in different fields and spellings)
- Runs on Windows and macOS via double-click, fails gracefully per instance, and works offline with the last known instance list

## The interesting constraint: zero dependencies

The tool is distributed by e-mail to non-technical staff. Asking them to run `pip install` was not an option, so everything uses the **Python standard library only**:

- HTTP + Basic Auth against the Jamf School API via `urllib`
- Parallelism via `concurrent.futures`
- **The Excel writer is hand-built**: an `.xlsx` file is a ZIP archive of XML parts, so the tool generates the workbook, worksheets, styles, drawings and native chart XML itself – including per-slice colors, data labels that hide below 3%, and a manual plot-area layout so long category names aren't clipped. The charts are real Excel charts (editable, recolorable), not embedded images.

## Try it without credentials

```bash
python3 jamf_counter.py --demo
```

Demo mode simulates a realistic fleet of 12 schools (plus one failing instance to show the error handling) and writes the full Excel report to `Ergebnisse/`.

![Charts sheet](docs/screenshot-charts.png)

## Real usage

1. Copy `instanzen.example.txt` to `instanzen.txt` and fill in your instances
   (name, URL, network ID and API key per instance – see comments in the file)
2. Optionally set `MASTER_URL` / `MASTER_PASSWORT` to sync the list from a cloud share
3. Run `python3 jamf_counter.py` – or double-click `Start Windows.bat` / `Start Mac.command`

Every run saves a timestamped `.xlsx` and `.json` to `Ergebnisse/`; old reports are never overwritten.

## Lessons learned

- **Silent failures are the worst failures.** An early version stopped parsing the config at the first numbering gap – new entries were ignored without any message. The rewrite loads everything it can, and warns loudly about duplicates, gaps and RTF-formatted files instead.
- **Real-world data is messy.** The 87 instances answer in at least two different API formats; device types arrive as `ipad`, `iPad`, `MacBook Air` or not at all. Keyword-based normalization fixed double-counted chart categories.
- **File formats are less magic than they look.** Writing the OOXML chart XML by hand taught me more about the Excel format than any library would have.

## License

MIT
