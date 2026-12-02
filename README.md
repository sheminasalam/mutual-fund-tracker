# Mutual Fund Tracker

**Indian mutual-fund portfolio tracking for Home Assistant.**

Mutual Fund Tracker combines a Home Assistant app with a dedicated Home Assistant integration. It tracks Indian mutual-fund holdings, SIPs, transactions, AMFI-based NAVs, returns and XIRR, and exposes the results to Home Assistant.

> **India only.** The project is designed for Indian mutual funds, CAMS/KFintech statements, AMFI NAV data, NSE trading-day information and Asia/Kolkata (IST).

**Current stable release: v1.0.2**

---

## What is included?

| Component | Purpose | Where it is installed |
|---|---|---|
| **Mutual Fund Tracker app** | Database, NAV refresh, SIP processing, statement import, web UI and REST API | Home Assistant **Settings → Apps** |
| **Mutual Fund Tracker integration** | Home Assistant sensors, status entities, refresh/export controls | **HACS** |
| **Mutual Fund Tracker card** | Lovelace dashboard card for portfolio/fund information | Included with the integration |

### Important: the app and integration are separate

**Install the app first.** The app does the portfolio/NAV/SIP work. The Home Assistant integration reads the app's exported state and exposes it to Home Assistant. Installing the integration alone does not run the tracker.

---

## Features

- Multiple investor profiles and multiple funds per investor
- SIP schedules and historical transactions
- Latest and historical NAV handling using AMFI data
- Daily, monthly and yearly returns
- Portfolio XIRR
- Recent SIP reconciliation during statement import
- Delayed-NAV SIP handling
- NSE today/tomorrow/trading-day status
- NIFTY 50 status in the app
- Light/dark web UI
- Custom Lovelace dashboard card
- PNG portfolio export
- Home Assistant entities for portfolio values, returns, SIP status and NAV refresh status

---

# Installation

There are **two installations**. Follow both sections below if you want the full Home Assistant experience.

## 1. Install the Mutual Fund Tracker app in Home Assistant

The app is installed from the Home Assistant App Store using this GitHub repository:

```text
https://github.com/sheminasalam/mutual-fund-tracker
```

### Step-by-step

1. In Home Assistant, open **Settings → Apps**.
2. Select **Install app**.
3. Open the **⋮** menu in the top-right corner.
4. Select **Repositories**.
5. Paste:

   ```text
   https://github.com/sheminasalam/mutual-fund-tracker
   ```

6. Select **Add**.
7. Find **Mutual Fund Tracker** in the new repository.
8. Select **Install**.
9. After installation finishes, select **Start**.
10. Open the app's **Web UI**.

Home Assistant app repositories are identified by a root `repository.yaml` file; this repository includes one. Home Assistant's current documentation uses **Settings → Apps → Install app → ⋮ → Repositories** for adding third-party app repositories. 

### What should happen

After the app starts, its web interface should be available from the app's Web UI. The app stores its persistent database/state in its own Home Assistant app data area.

> **Do not install the app from HACS.** The app is a Home Assistant app repository item, not a HACS integration.

---

## 2. Install the Home Assistant integration with HACS

The integration is located at:

```text
custom_components/mutual_fund_tracker/
```

### HACS: first-time installation

1. Make sure **HACS is already installed and configured** in Home Assistant.
2. Open **HACS → Integrations**.
3. Open the **⋮** menu.
4. Select **Custom repositories**.
5. Enter:

   ```text
   https://github.com/sheminasalam/mutual-fund-tracker
   ```

6. Set the repository type/category to **Integration**.
7. Add the repository.
8. Search HACS for **Mutual Fund Tracker**.
9. Open it and select **Download/Install**.
10. Restart Home Assistant.
11. Go to **Settings → Devices & services**.
12. Select **+ Add integration**.
13. Search for **Mutual Fund Tracker**.
14. Complete the integration setup.

HACS requires public GitHub repositories to have a README and a root `hacs.json`; when releases are used, the published GitHub release tag is used as the remote version. This repository contains both. 

### After installation

The integration creates Home Assistant entities for the portfolio and status information exported by the app.

> **The integration does not download NAVs from AMFI itself.** The app performs NAV and portfolio processing; the integration reads the app's exported state.

### Manual integration installation

HACS is recommended. For manual installation, copy:

```text
custom_components/mutual_fund_tracker/
```

to:

```text
/config/custom_components/mutual_fund_tracker/
```

Then restart Home Assistant and add the integration from **Settings → Devices & services → + Add integration**.

---

## 3. Add the Mutual Fund Tracker dashboard card

The card is bundled with the integration and **registered automatically** when the integration loads — there is no dashboard resource to add by hand. After installing and restarting Home Assistant (and a browser hard-refresh):

1. Open a dashboard and choose **Edit dashboard → + Add card**.
2. Search for **Mutual Fund Tracker** and select it.

Or add it in YAML:

```yaml
type: custom:mutual-fund-tracker-card
```

If the card does not appear in the picker on your setup, add it manually under **Settings → Dashboards → Resources** (the integration's automatic loading is skipped if the same URL is already registered by hand). If you prefer to manage it as a dashboard resource yourself, the file is served at `/api/mutual_fund_tracker/mutual-fund-tracker-card.js` (resource type: *JavaScript module*).

---

## 4. Exporting the portfolio PNG (email / Telegram / Node-RED)

Pressing **Export Portfolio PNG** saves a snapshot to a private folder:

```text
/config/mutual_fund_tracker/exports/export-<random>.png
```

The folder is deliberately **not** under `/config/www`, so nothing is served without authentication. Each export gets a new random file name (no investor name), so an old link can never show a newer export. Exports are deleted automatically after **24 hours**. While the add-on renders the image it briefly sits in `/share/mutual_fund_tracker/exports/` (owner-only permissions, removed as soon as the integration has moved it).

When an export finishes, the integration fires the event `mutual_fund_tracker_export_ready`:

| Field | Meaning |
|---|---|
| `investor` | Investor name |
| `file_name` / `path` | Random file name and full path on disk |
| `signed_url` | Authenticated link to the image |
| `signed_url_scope` | `external`, `internal` or `relative` (see below) |
| `signed_url_expires_in` | Link lifetime in seconds (3600) |

**Which to use**

- **Local file `path` (recommended for HA actions).** Reliable for Telegram and email. Add the folder to `allowlist_external_dirs` and restart:

  ```yaml
  homeassistant:
    allowlist_external_dirs:
      - /config/mutual_fund_tracker/exports
  ```

- **`signed_url` (for Node-RED / external services).** It uses your configured *external* URL (or Nabu Casa) when available, otherwise the internal URL, otherwise a relative path; check `signed_url_scope` before sending it outside your network. A service outside your network (for example Telegram's servers fetching a `url`) can only use the link when the scope is `external`; with `internal` or `relative` it cannot reach your instance, so send the local `path` instead. It is valid for **1 hour** and stops working when Home Assistant restarts. For anything longer-lived, send the file itself instead.

Example automation:

```yaml
automation:
  - alias: Send portfolio PNG to Telegram
    triggers:
      - trigger: event
        event_type: mutual_fund_tracker_export_ready
    actions:
      - action: telegram_bot.send_photo
        data:
          file: "{{ trigger.event.data.path }}"
          caption: "{{ trigger.event.data.investor }} portfolio"
```

Email works the same way with `images: ["{{ trigger.event.data.path }}"]`. In Node-RED use an **events: all** node filtered on `mutual_fund_tracker_export_ready` and read `msg.payload.event.path` (or `.signed_url`).

> Upgrading: PNGs left in `/config/www/mutual_fund_tracker/` by earlier versions are deleted automatically on startup. Update any automations that used `/local/mutual_fund_tracker/...`.

---

# Importing your mutual-fund portfolio

The portfolio import has **two separate stages**. Keep them separate:

1. **Generate a consolidated CAMS/KFintech statement** — this is done outside Mutual Fund Tracker using your mutual-fund statement provider.
2. **Convert and import that statement into Mutual Fund Tracker** — this is done using the app and the supplied AI conversion workflow.

You do **not** need to open Mutual Fund Tracker before generating the consolidated statement. Start with Stage 1 below, then continue to the app for Stage 2.

---

## Stage 1 — Generate a consolidated CAMS/KFintech statement

Mutual Fund Tracker needs a recent, detailed consolidated statement from **CAMS or KFintech**. Generate this statement first, outside the app.

The importer is intentionally conservative. Use a **fresh, detailed statement**, preferably generated today. The statement coverage end date must be within the app's current 10-day import window.

### Recommended statement settings

| Setting | Recommended value |
|---|---|
| **Statement type** | **Detailed** |
| **Period** | **Specific Period** |
| **From date** | **01-Jan-2000** |
| **To date** | **Today's date** |
| **Folio listing** | **Without zero balance folios** |
| **Email** | Email linked to your mutual-fund account |
| **PAN** | As requested by the statement provider |
| **Password** | Only for downloading/generating the statement |

![Recommended consolidated statement settings](mutual-fund-tracker-src/docs/images/cams-request-form.png)

### Important: protect your statement password

The statement password is only needed to generate/download the statement. **Do not send the CAMS/KFintech password to your AI assistant or to Mutual Fund Tracker.**

After downloading the statement:

1. Remove/unlock the PDF password locally.
2. Keep the original password private.
3. Upload only the unlocked PDF during Stage 2.

### What you should have before continuing

You should now have a **password-removed, detailed consolidated statement PDF** covering your complete portfolio history. Keep this PDF ready for the next stage.

---

## Stage 2 — Convert the statement and import it into Mutual Fund Tracker

Now use the Mutual Fund Tracker app to prepare the AI conversion and import the resulting JSON.

### Step 1 — Open Import JSON

In the Mutual Fund Tracker web app:

1. Select the **+** button in the header.
2. Select **Import JSON**.

![Open Import JSON](mutual-fund-tracker-src/docs/images/import-menu.png)

### Step 2 — Copy the exact AI conversion prompt

In the Import window, select **Copy AI conversion prompt**.

Use this exact prompt with your AI assistant. It preserves compact sip_blocks and stores each completed allotment as an exact compact [actual date, units, NAV] row, so the add-on does not reconstruct completed SIPs from scheduled dates. Do not rewrite it unless you understand the schema and importer requirements.

![Copy the AI conversion prompt](mutual-fund-tracker-src/docs/images/copy-ai-prompt.png)

The prompt is also stored in the repository here:

[AI import prompt](mutual-fund-tracker-src/AI_IMPORT_PROMPT.md)

### Step 3 — Give the prompt and unlocked PDF to your AI assistant

Start a new AI conversation, paste the copied Mutual Fund Tracker prompt, and upload the **password-removed consolidated statement PDF** you generated in Stage 1.

![Example AI upload](mutual-fund-tracker-src/docs/images/ai-upload-example.png)

Let the AI read the **complete statement** before asking it for the final JSON. Do not stop after the first few pages.

The AI is being used to **interpret the statement and format the data**. It should not invent missing transactions, alter financial values, or calculate current NAVs.

### Step 4 — Save the generated JSON

Ask the AI to return the compact JSON required by Mutual Fund Tracker.

Save it as a file with a `.json` extension, for example:

```text
noohu_13-09-2026.json
```

The file should contain valid JSON only. Do not save the AI's Markdown explanation or code fences around the JSON.

The schema is available here:

[IMPORT_SCHEMA.json](mutual-fund-tracker-src/IMPORT_SCHEMA.json)

### Step 5 — Import the JSON into Mutual Fund Tracker

1. Return to **Import JSON** in the app.
2. Choose the generated `.json` file.
3. Wait for validation to finish.
4. Review all warnings and the preview.
5. Confirm the correct investor/profile.
6. Review any SIP reconciliation decisions.
7. Confirm the import only when the preview is correct.

Treat AI-generated JSON as **untrusted input**. The application validates it before writing the portfolio to its database.

For detailed import behavior, see the [complete application guide](mutual-fund-tracker-src/README.md).

---

## Import workflow at a glance

**Generate statement → Remove PDF password → Open Import JSON → Copy AI prompt → Upload unlocked PDF to AI → Save JSON → Import JSON → Review warnings/preview → Confirm**

# What Home Assistant entities are provided?

The integration exposes portfolio sensors including:

- Total Value
- Total Invested
- Total Profit and Total Profit %
- Daily Change
- Monthly Change
- Yearly Change
- Portfolio XIRR
- Fund Count

Status and control entities include:

- NSE Today
- NSE Tomorrow
- NSE Trading
- NSE Yesterday Status
- NAV Refresh Error
- SIP Executed Today
- Delayed NAV Update
- Refresh NAV
- Export Portfolio PNG

---

# Troubleshooting

## The app does not appear after adding the repository

Check that the repository was added under **Settings → Apps → Install app → ⋮ → Repositories**, not under HACS. Refresh the browser if needed and check the Home Assistant Supervisor logs if the repository is rejected. Home Assistant documents invalid repository configuration as a common reason a third-party app repository does not appear. 

## The integration does not appear in HACS

Make sure HACS is installed and configured, then add the GitHub repository as a **Custom repository → Integration**. The repository must be public and contain the required root `hacs.json` and README. 

## The integration installs but shows no/old data

First check that the **Mutual Fund Tracker app is running** and that its web UI is accessible. The integration consumes the app's exported state; it does not independently fetch NAV data.

## The app works but the integration is missing

Restart Home Assistant after installing the integration, then go to **Settings → Devices & services → + Add integration** and search for **Mutual Fund Tracker**.

---

# Repository structure

The repository intentionally contains both the Home Assistant app and the HACS integration:

```text
mutual-fund-tracker/
├── custom_components/
│   └── mutual_fund_tracker/       # HACS integration
├── mutual-fund-tracker-src/       # Home Assistant app
│   ├── config.yaml
│   ├── Dockerfile
│   └── run.sh
├──.github/
├── hacs.json                      # HACS repository metadata
├── repository.yaml                 # Home Assistant app repository metadata
├── LICENSE
└── README.md
```

This lets the same GitHub repository serve both the Home Assistant app repository and the HACS integration repository. Home Assistant requires `repository.yaml` at the root for an app repository, while HACS requires its repository metadata at the root and the integration in the expected `custom_components/<domain>/` location. 

---

# Updating

The stable release line starts at **v1.0.0**.

Future releases should use semantic versioning:

```text
1.0.1   bug fix
1.0.2   bug fix
1.1.0   backward-compatible feature release
2.0.0   breaking change
```

When publishing through GitHub Releases, use the same release version in the app and integration metadata. HACS uses the published GitHub release tag as the remote version when releases are present. 

---

# Documentation

- [Complete application guide](mutual-fund-tracker-src/README.md)
- [Application documentation](mutual-fund-tracker-src/DOCS.md)
- [AI import prompt](mutual-fund-tracker-src/AI_IMPORT_PROMPT.md)
- [Import schema](mutual-fund-tracker-src/IMPORT_SCHEMA.json)
- [Home Assistant integration guide](custom_components/mutual_fund_tracker/README.md)
- [Changelog](mutual-fund-tracker-src/CHANGELOG.md)

---

# Support and security

Please report bugs and feature requests through [GitHub Issues](https://github.com/sheminasalam/mutual-fund-tracker/issues).

When reporting an issue, include:

- Mutual Fund Tracker version
- Home Assistant version
- Relevant logs
- Steps to reproduce the problem

**Never include CAMS/KFintech passwords, PAN details, account numbers, bank information, or private statement PDFs in public issues.**

---

# License

MIT License. See [LICENSE](LICENSE).
