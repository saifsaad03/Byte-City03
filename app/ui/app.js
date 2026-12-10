(function () {
  "use strict";

  const baseUrlInput = document.getElementById("base-url");
  const btnHealth = document.getElementById("btn-health");
  const globalPill = document.getElementById("global-status-pill");
  const connStatus = document.getElementById("conn-status");
  const connHttp = document.getElementById("conn-http");
  const connTime = document.getElementById("conn-time");
  const connOutput = document.getElementById("conn-output");

  const evSessionId = document.getElementById("ev-session-id");
  const evSeq = document.getElementById("ev-seq");
  const evType = document.getElementById("ev-type");
  const evPreset = document.getElementById("ev-preset");
  const evJson = document.getElementById("ev-json");
  const evErrorBanner = document.getElementById("ev-error-banner");
  const btnSendEvent = document.getElementById("btn-send-event");
  const btnResetEvent = document.getElementById("btn-reset-event");
  const evRespStatus = document.getElementById("ev-resp-status");
  const evRespDuration = document.getElementById("ev-resp-duration");
  const evRespState = document.getElementById("ev-resp-state");
  const evReqPreview = document.getElementById("ev-req-preview");
  const evRespPreview = document.getElementById("ev-resp-preview");

  const btnLoadNight0 = document.getElementById("btn-load-night0");
  const btnNextNight0 = document.getElementById("btn-next-night0");
  const btnRunAllNight0 = document.getElementById("btn-run-all-night0");
  const btnResetNight0 = document.getElementById("btn-reset-night0");
  const n0Progress = document.getElementById("n0-progress");
  const n0Passed = document.getElementById("n0-passed");
  const n0Failed = document.getElementById("n0-failed");
  const n0TableBody = document.getElementById("n0-table-body");
  const n0InspectPanel = document.getElementById("n0-inspect-panel");
  const n0InspectTitle = document.getElementById("n0-inspect-title");
  const n0InspectReq = document.getElementById("n0-inspect-req");
  const n0InspectResp = document.getElementById("n0-inspect-resp");

  const historyTableBody = document.getElementById("history-table-body");
  const btnClearHistory = document.getElementById("btn-clear-history");

  const HISTORY_KEY = "night_watch_tester_history_v1";
  baseUrlInput.value = window.location.origin;

  function getBaseUrl() {
    return baseUrlInput.value.trim().replace(/\/+$/, "");
  }

  function nowTs() {
    return "2026-12-10T22:30:00+06:00";
  }

  function makePreset(kind) {
    const sid = evSessionId.value.trim() || "S-TEST-01";
    const seq = parseInt(evSeq.value, 10) || 1;
    const customer = {
      id: "C-113",
      segment: "SALARIED",
      age_band: "26-35",
      account_age_days: 1460,
      last_active_days: 1,
      avg_monthly_out: 30000,
      home_geo: "Rajshahi",
    };

    const presets = {
      SESSION_START: {
        session_id: sid,
        seq: 1,
        type: "SESSION_START",
        ts: "2026-12-10T22:30:00+06:00",
        received_at: "2026-12-10T22:30:00+06:00",
        config: {
          night_start: "2026-12-10T22:30:00+06:00",
          night_end: "2026-12-11T04:00:00+06:00",
          hold_capacity_per_hour: 5,
          gap_timeout_ms: 1500,
          accounts: [{ account_id: "A-113", customer_id: "C-113", balance: 80000 }],
          rules: {
            version: "R-1",
            default: { decision: "APPROVE", reason: "NONE" },
            rules: [],
          },
        },
      },
      SALARY_CREDIT: {
        session_id: sid,
        seq: seq,
        type: "SALARY_CREDIT",
        ts: nowTs(),
        received_at: nowTs(),
        customer,
        account_id: "A-113",
        amount: 25000,
        source: "Acme Corp",
      },
      CARD_TXN: {
        session_id: sid,
        seq: seq,
        type: "CARD_TXN",
        ts: nowTs(),
        received_at: nowTs(),
        customer,
        account_id: "A-113",
        amount: 2500,
        card_id: "CARD-01",
        merchant: { id: "M-10", category: "GROCERY", country: "BD" },
        entry_mode: "POS",
      },
      TRANSFER: {
        session_id: sid,
        seq: seq,
        type: "TRANSFER",
        ts: "2026-12-10T23:20:00+06:00",
        received_at: "2026-12-10T23:20:03+06:00",
        customer,
        account_id: "A-113",
        amount: 15000,
        rail: "NPSB",
        device_id: "D-ff02",
        geo: "Dhaka",
        counterparty: {
          account_id: "X-771",
          bank: "Eastern Bank",
          name: "Rakib Traders",
          first_seen: null,
        },
        memo: "invest bonus",
      },
      RULES_UPDATE: {
        session_id: sid,
        seq: seq,
        type: "RULES_UPDATE",
        ts: "2026-12-10T23:10:00+06:00",
        received_at: "2026-12-10T23:10:00+06:00",
        rules: {
          version: "R-2",
          default: { decision: "APPROVE", reason: "NONE" },
          rules: [
            {
              id: "R-ATO-03",
              priority: 20,
              enabled: true,
              text: "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
            },
          ],
        },
      },
      ANALYST_VERDICT: {
        session_id: sid,
        seq: seq,
        type: "ANALYST_VERDICT",
        ts: "2026-12-10T23:25:00+06:00",
        received_at: "2026-12-10T23:25:00+06:00",
        ref_seq: 6,
        verdict: "FRAUD",
      },
      SESSION_END: {
        session_id: sid,
        seq: seq,
        type: "SESSION_END",
        ts: "2026-12-10T23:30:00+06:00",
        received_at: "2026-12-10T23:30:00+06:00",
      },
    };
    return presets[kind] || presets.SESSION_START;
  }

  function loadEditorPreset(kind) {
    const obj = makePreset(kind);
    evType.value = obj.type;
    evSeq.value = obj.seq;
    evJson.value = JSON.stringify(obj, null, 2);
  }

  loadEditorPreset("SESSION_START");

  evPreset.addEventListener("change", () => {
    if (evPreset.value) {
      loadEditorPreset(evPreset.value);
    }
  });

  btnResetEvent.addEventListener("click", () => {
    evErrorBanner.classList.add("hidden");
    loadEditorPreset(evType.value);
  });

  function describeHttpError(status, data) {
    if (status === 400) return `Validation Error (HTTP 400): ${data?.error || "Bad Request"}`;
    if (status === 409) return `Sequence/Payload Conflict (HTTP 409): ${data?.error || "Conflict"}`;
    if (status === 422) return `Rule Compilation Failed (HTTP 422): ${data?.error || "COMPILATION_FAILED"}`;
    if (status >= 500) return `Server Error (HTTP ${status})`;
    return `HTTP ${status}`;
  }

  async function fetchWithTimeout(url, options, timeoutMs = 8500) {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    const t0 = performance.now();
    try {
      const resp = await fetch(url, { ...options, signal: ctrl.signal });
      const durationMs = Math.round(performance.now() - t0);
      const text = await resp.text();
      let json = null;
      try {
        json = JSON.parse(text);
      } catch (_) {
        json = { raw: text };
      }
      return { ok: resp.ok, status: resp.status, data: json, durationMs };
    } finally {
      clearTimeout(timer);
    }
  }

  btnHealth.addEventListener("click", async () => {
    const url = `${getBaseUrl()}/health`;
    connTime.textContent = new Date().toLocaleTimeString();
    try {
      const res = await fetchWithTimeout(url, { method: "GET" }, 10000);
      connHttp.textContent = String(res.status);
      connOutput.textContent = JSON.stringify(res.data, null, 2);
      if (res.ok && res.data && res.data.status === "ok") {
        connStatus.textContent = "Connected";
        globalPill.textContent = "API Connected";
        globalPill.className = "pill pill-ok";
      } else {
        connStatus.textContent = "Connection failed";
        globalPill.textContent = "Health Check Failed";
        globalPill.className = "pill pill-err";
      }
    } catch (err) {
      connStatus.textContent = "Connection failed";
      connHttp.textContent = "Network/Timeout";
      connOutput.textContent = String(err.name === "AbortError" ? "Request timed out" : err.message);
      globalPill.textContent = "API Unavailable";
      globalPill.className = "pill pill-err";
    }
  });

  function loadHistory() {
    try {
      return JSON.parse(localStorage.getItem(HISTORY_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function saveHistoryItem(item) {
    const list = loadHistory();
    list.unshift(item);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(list.slice(0, 50)));
    renderHistory();
  }

  function renderHistory() {
    const list = loadHistory();
    if (!list.length) {
      historyTableBody.innerHTML = '<tr><td colspan="7" class="muted center">No requests sent yet.</td></tr>';
      return;
    }
    historyTableBody.innerHTML = list
      .map(
        (h) => `<tr>
          <td>${h.time}</td>
          <td><code>${h.session_id}</code></td>
          <td>${h.seq}</td>
          <td><code>${h.type}</code></td>
          <td>${h.status}</td>
          <td>${h.duration} ms</td>
          <td>${h.result}</td>
        </tr>`
      )
      .join("");
  }

  btnClearHistory.addEventListener("click", () => {
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });

  renderHistory();

  btnSendEvent.addEventListener("click", async () => {
    evErrorBanner.classList.add("hidden");
    let parsed;
    try {
      parsed = JSON.parse(evJson.value);
    } catch (err) {
      evErrorBanner.textContent = `Invalid JSON: ${err.message}`;
      evErrorBanner.classList.remove("hidden");
      return;
    }

    evReqPreview.textContent = JSON.stringify(parsed, null, 2);
    const url = `${getBaseUrl()}/decide`;
    try {
      const res = await fetchWithTimeout(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsed),
      });
      evRespStatus.textContent = String(res.status);
      evRespDuration.textContent = `${res.durationMs} ms`;
      evRespPreview.textContent = JSON.stringify(res.data, null, 2);

      if (res.ok) {
        evRespState.textContent = `OK (${res.data.decision || "200"})`;
      } else {
        const msg = describeHttpError(res.status, res.data);
        evRespState.textContent = msg;
        evErrorBanner.textContent = msg;
        evErrorBanner.classList.remove("hidden");
      }

      saveHistoryItem({
        time: new Date().toLocaleTimeString(),
        session_id: parsed.session_id || "—",
        seq: parsed.seq ?? "—",
        type: parsed.type || "—",
        status: res.status,
        duration: res.durationMs,
        result: res.ok ? res.data.decision || "OK" : res.data?.error || `HTTP ${res.status}`,
      });
    } catch (err) {
      const msg = err.name === "AbortError" ? "Request timed out (>8s)" : `Network error: ${err.message}`;
      evRespStatus.textContent = "Error";
      evRespDuration.textContent = "—";
      evRespState.textContent = msg;
      evRespPreview.textContent = msg;
      evErrorBanner.textContent = msg;
      evErrorBanner.classList.remove("hidden");
    }
  });

  // --- Night 0 Simulator ---
  let night0Deliveries = [];
  let night0Index = 0;
  let night0Results = [];

  function deepCompareExpected(actual, expected) {
    if (!expected) return { hasExpected: false, pass: true, diff: "" };
    const fields = ["decision", "reason_codes", "matched_rules", "actions", "balance_after", "facts"];
    const diffs = [];
    for (const f of fields) {
      if (f in expected) {
        const a = JSON.stringify(actual?.[f] ?? null);
        const e = JSON.stringify(expected[f]);
        if (a !== e) {
          diffs.push(`${f}: expected ${e}, got ${a}`);
        }
      }
    }
    return { hasExpected: true, pass: diffs.length === 0, diff: diffs.join("; ") };
  }

  function renderNight0Table() {
    n0Progress.textContent = `${night0Index} / ${night0Deliveries.length}`;
    const passed = night0Results.filter((r) => r.pass).length;
    const failed = night0Results.filter((r) => !r.pass).length;
    n0Passed.textContent = String(passed);
    n0Failed.textContent = String(failed);

    if (!night0Deliveries.length) {
      n0TableBody.innerHTML = '<tr><td colspan="7" class="muted center">Click "Load Night 0" to begin.</td></tr>';
      return;
    }

    n0TableBody.innerHTML = night0Deliveries
      .map((d, i) => {
        const r = night0Results[i];
        const statusHtml = r ? String(r.httpStatus) : "—";
        let resHtml = '<span class="pill pill-neutral">Pending</span>';
        if (r) {
          resHtml = r.hasExpected
            ? r.pass
              ? '<span class="pill pill-ok">PASS</span>'
              : '<span class="pill pill-err">FAIL</span>'
            : '<span class="pill pill-warn">Response received</span>';
        }
        return `<tr>
          <td>${i + 1}</td>
          <td>${d.event.seq}</td>
          <td><code>${d.event.type}</code></td>
          <td>${d.wave || "seq"}</td>
          <td>${statusHtml}</td>
          <td>${resHtml}</td>
          <td><button class="btn btn-sm btn-secondary" data-idx="${i}">Inspect</button></td>
        </tr>`;
      })
      .join("");

    n0TableBody.querySelectorAll("button[data-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-idx"));
        const d = night0Deliveries[idx];
        const r = night0Results[idx];
        n0InspectPanel.classList.remove("hidden");
        n0InspectTitle.textContent = `Delivery #${idx + 1} (seq ${d.event.seq} · ${d.event.type})`;
        n0InspectReq.textContent = JSON.stringify(d.event, null, 2);
        n0InspectResp.textContent = r
          ? JSON.stringify({ actual: r.actual, expected: d.body, diff: r.diff || "none" }, null, 2)
          : "Not sent yet.";
      });
    });
  }

  btnLoadNight0.addEventListener("click", async () => {
    try {
      const res = await fetch(`${getBaseUrl()}/tester/night0`);
      const data = await res.json();
      night0Deliveries = data.deliveries || [];
      night0Index = 0;
      night0Results = [];
      btnNextNight0.disabled = night0Deliveries.length === 0;
      btnRunAllNight0.disabled = night0Deliveries.length === 0;
      n0InspectPanel.classList.add("hidden");
      renderNight0Table();
    } catch (err) {
      alert(`Failed to load Night 0: ${err.message}`);
    }
  });

  async function sendOneNight0() {
    if (night0Index >= night0Deliveries.length) return;
    const d = night0Deliveries[night0Index];
    try {
      const res = await fetchWithTimeout(`${getBaseUrl()}/decide`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(d.event),
      });
      const cmp = deepCompareExpected(res.data, d.body);
      const statusMatch = d.status ? res.status === d.status : true;
      night0Results[night0Index] = {
        httpStatus: res.status,
        actual: res.data,
        hasExpected: cmp.hasExpected,
        pass: cmp.pass && statusMatch,
        diff: statusMatch ? cmp.diff : `HTTP ${res.status} != ${d.status}; ${cmp.diff}`,
      };
    } catch (err) {
      night0Results[night0Index] = {
        httpStatus: "ERR",
        actual: { error: err.message },
        hasExpected: true,
        pass: false,
        diff: err.message,
      };
    }
    night0Index += 1;
    if (night0Index >= night0Deliveries.length) {
      btnNextNight0.disabled = true;
      btnRunAllNight0.disabled = true;
    }
    renderNight0Table();
  }

  btnNextNight0.addEventListener("click", sendOneNight0);

  btnRunAllNight0.addEventListener("click", async () => {
    btnNextNight0.disabled = true;
    btnRunAllNight0.disabled = true;
    while (night0Index < night0Deliveries.length) {
      await sendOneNight0();
    }
  });

  btnResetNight0.addEventListener("click", () => {
    night0Index = 0;
    night0Results = [];
    btnNextNight0.disabled = night0Deliveries.length === 0;
    btnRunAllNight0.disabled = night0Deliveries.length === 0;
    n0InspectPanel.classList.add("hidden");
    renderNight0Table();
  });
})();
