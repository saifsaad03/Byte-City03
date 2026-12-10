# BYTE CITY | NIGHT WATCH — Organizer Testing Guide

This guide explains how judges and organizers can test the deployed **BYTE CITY | NIGHT WATCH** API using the built-in web console without writing any code.

---

## 1. Open the Testing UI

Open your browser and go to:

```text
https://<your-deployed-domain>/tester
```

*(Locally: `http://localhost:8000/tester`)*

## 2. Configure & Check API Health

1. In **Section A (API Connection)**, verify **API Base URL** (it defaults to the current site's origin, e.g. `https://<your-deployed-domain>`).
2. Click **Check Health**.
3. Confirm **Status** shows `Connected`, **HTTP Status** shows `200`, and the response box displays `{"status": "ok"}`.

## 3. Send an Individual Event

1. Go to **Section B (Single Event Testing)**.
2. Enter a **Session ID** (e.g., `S-TEST-01`) and **Sequence (`seq`)** (start at `1` with `SESSION_START`).
3. Choose an option from **Load Official Preset** (`SESSION_START`, `SALARY_CREDIT`, `CARD_TXN`, `TRANSFER`, `RULES_UPDATE`, `ANALYST_VERDICT`, `SESSION_END`) or edit the JSON directly.
4. Click **Send Event**.
5. Review **HTTP Status**, **Duration**, **Sent Request JSON**, and **Raw API Response JSON**.
   - Validation errors (`400`), sequence/payload conflicts (`409`), and rule compilation errors (`422`) are shown in a clear banner along with the raw JSON response.

## 4. Run the Official Night 0 Scenario

1. Go to **Section C (Sequential Night Simulator)**.
2. Click **Load Night 0** to load `Night_Watch_Night_0.json` (`P-03`, session `S-014`).
3. Click **Send Next Event** to step through one delivery at a time, or **Run All Remaining** to execute the full sequence.
4. Each row shows the `seq`, `type`, `wave`, HTTP status, and **PASS / FAIL** compared against the official expected response.
5. Click **Inspect** on any row to compare the request, actual response, and expected response side-by-side.

## 5. View Local Test History

**Section D (Local Test History)** logs requests sent from your browser in `localStorage` for quick reference. Click **Clear History** to reset it. *(Note: This is browser-local only and separate from the backend database.)*

## 6. Reporting a Problem

If a test fails or the API returns an unexpected error, click **Inspect** (in Section C) or copy the **Sent Request JSON**, **HTTP Status**, and **Raw API Response JSON** (in Section B) and share them with the team.
