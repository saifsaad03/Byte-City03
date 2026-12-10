(function () {
  "use strict";

  const baseUrlInput = document.getElementById("base-url");
  const btnHealth = document.getElementById("btn-health");
  const globalPill = document.getElementById("global-status-pill");
  const activeSessionPill = document.getElementById("active-session-pill");
  const connStatus = document.getElementById("conn-status");
  const connHttp = document.getElementById("conn-http");
  const connTime = document.getElementById("conn-time");
  const connOutput = document.getElementById("conn-output");

  const evJson = document.getElementById("ev-json");
  const editorLines = document.getElementById("editor-lines");
  const evStatusBanner = document.getElementById("ev-status-banner");
  const btnSendEvent = document.getElementById("btn-send-event");
  const btnValidateJson = document.getElementById("btn-validate-json");
  const btnFormatJson = document.getElementById("btn-format-json");
  const btnClearEditor = document.getElementById("btn-clear-editor");
  const btnCopyReq = document.getElementById("btn-copy-req");

  const evRespStatus = document.getElementById("ev-resp-status");
  const evRespDuration = document.getElementById("ev-resp-duration");
  const evRespDecision = document.getElementById("ev-resp-decision");
  const evRespBalance = document.getElementById("ev-resp-balance");
  const respStructured = document.getElementById("resp-structured");
  const evRespReasons = document.getElementById("ev-resp-reasons");
  const evRespMatched = document.getElementById("ev-resp-matched");
  const evRespActions = document.getElementById("ev-resp-actions");
  const evRespExplanation = document.getElementById("ev-resp-explanation");
  const respFactsWrap = document.getElementById("resp-facts-wrap");
  const evRespFacts = document.getElementById("ev-resp-facts");
  const respErrorGuide = document.getElementById("resp-error-guide");
  const evReqPreview = document.getElementById("ev-req-preview");
  const evRespPreview = document.getElementById("ev-resp-preview");

  const sessionSelector = document.getElementById("session-selector");
  const btnRefreshInspect = document.getElementById("btn-refresh-inspect");
  const btnClearTimeline = document.getElementById("btn-clear-timeline");
  const timelineBody = document.getElementById("timeline-table-body");

  const backendAccountsWrap = document.getElementById("backend-accounts-wrap");
  const lastEvalBreakdown = document.getElementById("last-eval-breakdown");
  const lastEvalText = document.getElementById("last-eval-text");
  const rulesInspectBody = document.getElementById("rules-inspect-body");

  const TIMELINE_KEY = "night_watch_timeline_v2";
  baseUrlInput.value = window.location.origin;

  function getBaseUrl() {
    return baseUrlInput.value.trim().replace(/\/+$/, "");
  }

  function updateLineNumbers() {
    const count = (evJson.value.match(/\n/g) || []).length + 1;
    let out = "";
    for (let i = 1; i <= count; i++) out += i + "\n";
    editorLines.textContent = out;
  }
  evJson.addEventListener("input", updateLineNumbers);
  evJson.addEventListener("scroll", () => {
    editorLines.scrollTop = evJson.scrollTop;
  });
  updateLineNumbers();

  function showBanner(message, isOk) {
    evStatusBanner.textContent = message;
    evStatusBanner.className = isOk ? "alert alert-ok" : "alert";
  }

  function hideBanner() {
    evStatusBanner.className = "alert hidden";
    evStatusBanner.textContent = "";
  }

  function getLineColFromError(text, err) {
    const msg = err.message || "Invalid JSON";
    const lcMatch = msg.match(/line\s+(\d+)\s+column\s+(\d+)/i);
    if (lcMatch) return { line: Number(lcMatch[1]), col: Number(lcMatch[2]), message: msg };
    const posMatch = msg.match(/position\s+(\d+)/i);
    if (posMatch) {
      const pos = Math.min(Number(posMatch[1]), text.length);
      const before = text.slice(0, pos);
      const lines = before.split("\n");
      return { line: lines.length, col: lines[lines.length - 1].length + 1, message: msg };
    }
    return { line: null, col: null, message: msg };
  }

  function parseEditorJson() {
    const raw = evJson.value;
    if (!raw.trim()) {
      return { ok: false, errorText: "Editor is empty. Paste a complete JSON event object." };
    }
    try {
      const parsed = JSON.parse(raw);
      if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
        return { ok: false, errorText: "Root JSON value must be a JSON object {...}." };
      }
      return { ok: true, raw, parsed };
    } catch (err) {
      const loc = getLineColFromError(raw, err);
      const where = loc.line ? ` (Line ${loc.line}, Column ${loc.col})` : "";
      const tip = /control character|unterminated string/i.test(loc.message)
        ? " — Tip: Escape multiline strings with \\n inside JSON quotes."
        : "";
      return { ok: false, errorText: `Client-side JSON Syntax Error${where}: ${loc.message}${tip}` };
    }
  }

  let currentTemplateSessionId = `S-UI-${Math.floor(1000 + Math.random() * 9000)}`;

  function buildTemplate(key) {
    if (key === "SESSION_START") {
      currentTemplateSessionId = `S-UI-${Math.floor(1000 + Math.random() * 9000)}`;
    }
    const sid = currentTemplateSessionId;
    const customer = {
      id: "C-113",
      segment: "SALARIED",
      age_band: "26-35",
      account_age_days: 1460,
      last_active_days: 1,
      avg_monthly_out: 30000,
      home_geo: "Rajshahi",
    };
    const templates = {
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
      LOGIN: {
        session_id: sid,
        seq: 2,
        type: "LOGIN",
        ts: "2026-12-10T22:40:00+06:00",
        received_at: "2026-12-10T22:40:02+06:00",
        customer,
        device_id: "D-ff02",
        geo: "Dhaka",
        success: false,
      },
      SIM_SWAP: {
        session_id: sid,
        seq: 3,
        type: "SIM_SWAP",
        ts: "2026-12-10T23:05:00+06:00",
        received_at: "2026-12-10T23:05:04+06:00",
        customer,
      },
      RULES_UPDATE: {
        session_id: sid,
        seq: 4,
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
              text: "If the customer has failed to log in 1 or more times in the 45 minutes before this event,\nand their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
            },
          ],
        },
      },
      TRANSFER: {
        session_id: sid,
        seq: 5,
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
      ANALYST_VERDICT: {
        session_id: sid,
        seq: 6,
        type: "ANALYST_VERDICT",
        ts: "2026-12-10T23:25:00+06:00",
        received_at: "2026-12-10T23:25:00+06:00",
        ref_seq: 5,
        verdict: "FRAUD",
      },
      SESSION_END: {
        session_id: sid,
        seq: 7,
        type: "SESSION_END",
        ts: "2026-12-10T23:30:00+06:00",
        received_at: "2026-12-10T23:30:00+06:00",
      },
    };
    return templates[key] || null;
  }

  document.querySelectorAll(".tpl-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-tpl");
      const tpl = buildTemplate(key);
      if (tpl) {
        hideBanner();
        evJson.value = JSON.stringify(tpl, null, 2);
        updateLineNumbers();
      }
    });
  });

  btnValidateJson.addEventListener("click", () => {
    const res = parseEditorJson();
    showBanner(res.ok ? "Valid JSON object." : res.errorText, res.ok);
  });

  btnFormatJson.addEventListener("click", () => {
    const res = parseEditorJson();
    if (!res.ok) {
      showBanner(res.errorText, false);
      return;
    }
    evJson.value = JSON.stringify(res.parsed, null, 2);
    updateLineNumbers();
    showBanner("JSON formatted.", true);
  });

  btnClearEditor.addEventListener("click", () => {
    evJson.value = "";
    updateLineNumbers();
    hideBanner();
  });

  btnCopyReq.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(evJson.value);
      showBanner("Copied request JSON to clipboard.", true);
    } catch (_) {
      showBanner("Could not copy to clipboard.", false);
    }
  });

  const ERROR_GUIDE = {
    MALFORMED_JSON: {
      meaning: "Request body is not valid JSON or not a JSON object.",
      seqConsumed: "No (400 errors do not consume seq).",
      next: "Check JSON syntax and ensure root is {...}.",
    },
    MISSING_FIELD: {
      meaning: "A required field is absent or null.",
      seqConsumed: "No (400 errors do not consume seq).",
      next: "Check required fields for this event type (envelope + type fields).",
    },
    INVALID_FIELD: {
      meaning: "A field has the wrong type or impossible value (e.g., timestamp format, non-positive amount, unknown rail).",
      seqConsumed: "No (400 errors do not consume seq).",
      next: "Verify +06:00 timestamps, positive integer amounts, and enum values.",
    },
    UNKNOWN_TYPE: {
      meaning: "Event type is not one of the 15 official event types.",
      seqConsumed: "No.",
      next: "Check exact uppercase spelling of 'type'.",
    },
    UNKNOWN_SESSION: {
      meaning: "This session_id has not received a valid SESSION_START (seq=1) yet.",
      seqConsumed: "No.",
      next: "Send SESSION_START with seq=1 for this session_id first.",
    },
    UNKNOWN_ACCOUNT: {
      meaning: "account_id (or INTERNAL transfer counterparty.account_id) is not in config.accounts.",
      seqConsumed: "No.",
      next: "Check account_id against SESSION_START config.accounts.",
    },
    PAYLOAD_MISMATCH: {
      meaning: "This seq was already processed with a different payload (excluding received_at).",
      seqConsumed: "Already consumed by the first event at this seq.",
      next: "Use the next unused seq or a new session_id.",
    },
    STALE_SEQ: {
      meaning: "This seq is lower than the session's next_expected_seq.",
      seqConsumed: "Slot already passed.",
      next: "Send with the current next_expected_seq or start a new session_id.",
    },
    COMPILATION_FAILED: {
      meaning: "English rule text in SESSION_START or RULES_UPDATE could not be compiled.",
      seqConsumed: "YES (422 consumes its seq turn per official spec).",
      next: "Fix rule wording per Rule Language §1.7, or send next seq.",
    },
  };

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
        connStatus.textContent = "Disconnected (Health check failed)";
        globalPill.textContent = "Health Failed";
        globalPill.className = "pill pill-err";
      }
    } catch (err) {
      connStatus.textContent = "Disconnected";
      connHttp.textContent = "Network/Timeout";
      connOutput.textContent = String(err.name === "AbortError" ? "Request timed out" : err.message);
      globalPill.textContent = "API Unavailable";
      globalPill.className = "pill pill-err";
    }
  });

  // --- Timeline & Reports State ---
  function loadTimeline() {
    try {
      return JSON.parse(localStorage.getItem(TIMELINE_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function saveTimelineEntry(entry) {
    const list = loadTimeline();
    list.push(entry);
    localStorage.setItem(TIMELINE_KEY, JSON.stringify(list.slice(-200)));
    renderTimelineAndSessions(entry.session_id);
  }

  btnClearTimeline.addEventListener("click", () => {
    localStorage.removeItem(TIMELINE_KEY);
    renderTimelineAndSessions("");
  });

  function renderTimelineAndSessions(preferredSid) {
    const list = loadTimeline();
    const sids = Array.from(new Set(list.map((e) => e.session_id).filter((s) => s && s !== "—")));
    const prev = preferredSid || sessionSelector.value;
    sessionSelector.innerHTML = sids.length
      ? sids.map((s) => `<option value="${s}">${s}</option>`).join("")
      : '<option value="">(No sessions yet)</option>';
    if (prev && sids.includes(prev)) sessionSelector.value = prev;

    const activeSid = sessionSelector.value;
    activeSessionPill.textContent = activeSid ? `Session: ${activeSid}` : "Session: None";

    const filtered = activeSid ? list.filter((e) => e.session_id === activeSid) : list;
    if (!filtered.length) {
      timelineBody.innerHTML =
        '<tr><td colspan="9" class="muted center">Send a request to populate the session timeline.</td></tr>';
    } else {
      timelineBody.innerHTML = filtered
        .map(
          (e, idx) => `<tr>
            <td>${e.seq}</td>
            <td><code>${e.type}</code></td>
            <td><small>${e.ts || "—"}</small></td>
            <td><small>${e.received_at || "—"}</small></td>
            <td>${e.procStatus}</td>
            <td>${e.httpStatus}</td>
            <td><code>${e.outcome}</code></td>
            <td><code>${(e.matched_rules || []).join(", ") || "—"}</code></td>
            <td><button class="btn btn-sm btn-secondary tl-inspect" data-idx="${idx}">Inspect</button></td>
          </tr>`
        )
        .join("");

      timelineBody.querySelectorAll(".tl-inspect").forEach((btn) => {
        btn.addEventListener("click", () => {
          const item = filtered[Number(btn.getAttribute("data-idx"))];
          evJson.value = item.rawReq;
          updateLineNumbers();
          renderResponseInspector(item.httpStatus, item.durationMs, item.rawReq, item.respData);
          window.scrollTo({ top: document.getElementById("section-response").offsetTop - 20, behavior: "smooth" });
        });
      });
    }
  }

  sessionSelector.addEventListener("change", () => {
    renderTimelineAndSessions(sessionSelector.value);
    inspectBackendSession();
  });

  function renderResponseInspector(status, durationMs, rawReq, data) {
    evReqPreview.textContent = rawReq;
    evRespPreview.textContent = JSON.stringify(data, null, 2);
    evRespStatus.textContent = String(status);
    evRespDuration.textContent = durationMs != null ? `${durationMs} ms` : "—";

    if (status === 200 && data && data.decision) {
      evRespDecision.textContent = data.decision;
      evRespBalance.textContent = data.balance_after != null ? String(data.balance_after) : "—";
      respStructured.classList.remove("hidden");
      evRespReasons.textContent = JSON.stringify(data.reason_codes || []);
      evRespMatched.textContent = JSON.stringify(data.matched_rules || []);
      evRespActions.textContent = JSON.stringify(data.actions || []);
      evRespExplanation.textContent = data.explanation || "—";

      if (data.facts && Object.keys(data.facts).length > 0) {
        respFactsWrap.classList.remove("hidden");
        evRespFacts.textContent = JSON.stringify(data.facts, null, 2);
      } else {
        respFactsWrap.classList.add("hidden");
      }
      respErrorGuide.classList.add("hidden");
    } else {
      evRespDecision.textContent = data?.error || `HTTP ${status}`;
      evRespBalance.textContent = "—";
      respStructured.classList.add("hidden");
      respFactsWrap.classList.add("hidden");
      const code = data?.error;
      const g = ERROR_GUIDE[code];
      if (g) {
        respErrorGuide.textContent = `${code}: ${g.meaning} | Consumed seq? ${g.seqConsumed} | Next: ${g.next}`;
      } else {
        respErrorGuide.textContent = `HTTP ${status}: ${JSON.stringify(data)}`;
      }
      respErrorGuide.classList.remove("hidden");
    }
  }

  async function inspectBackendSession() {
    const sid = sessionSelector.value;
    if (!sid) return;
    try {
      const res = await fetchWithTimeout(`${getBaseUrl()}/tester/session/${encodeURIComponent(sid)}/inspect`, { method: "GET" }, 8000);
      if (!res.ok) {
        backendAccountsWrap.classList.add("hidden");
        rulesInspectBody.innerHTML = `<tr><td colspan="7" class="muted center">Session <code>${sid}</code> not started in backend yet.</td></tr>`;
        return;
      }
      const d = res.data;
      backendAccountsWrap.classList.remove("hidden");
      backendAccountsWrap.innerHTML = d.accounts
        .map(
          (a) =>
            `<div><strong>${a.account_id}</strong> (${a.customer_id}): avail <code>${a.available_balance}</code> (bal ${a.balance}, res ${a.reserved_balance})${a.is_frozen ? ' <span class="pill pill-err">FROZEN</span>' : ""}</div>`
        )
        .join("") + `<div><strong>next_expected_seq:</strong> <code>${d.next_expected_seq}</code> | <strong>ruleset:</strong> <code>${d.active_ruleset_version || "none"}</code></div>`;

      if (!d.compiled_rules.length) {
        rulesInspectBody.innerHTML = '<tr><td colspan="7" class="muted center">No compiled rules in active ruleset (uses default).</td></tr>';
      } else {
        rulesInspectBody.innerHTML = d.compiled_rules
          .map(
            (r) => `<tr>
              <td><code>${r.id}</code></td>
              <td>${r.priority}</td>
              <td>${r.enabled}</td>
              <td>${r.stop}</td>
              <td>${r.then.freeze}</td>
              <td><code>${r.then.decision}</code> (${r.then.reason})</td>
              <td><div><small>${r.text}</small></div><pre class="code-box" style="margin-top:4px">${JSON.stringify(r.when)}</pre></td>
            </tr>`
          )
          .join("");
      }
    } catch (_) {
      // ignore
    }
  }

  btnRefreshInspect.addEventListener("click", inspectBackendSession);

  btnSendEvent.addEventListener("click", async () => {
    hideBanner();
    const check = parseEditorJson();
    if (!check.ok) {
      showBanner(check.errorText, false);
      return;
    }

    const url = `${getBaseUrl()}/decide`;
    try {
      const res = await fetchWithTimeout(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: check.raw,
      });
      renderResponseInspector(res.status, res.durationMs, check.raw, res.data);

      let procStatus = "Processed";
      if (res.status === 400) procStatus = "Invalid (400)";
      else if (res.status === 422) procStatus = "Compilation Failed (422)";
      else if (res.status === 409 && res.data?.error === "STALE_SEQ") procStatus = "Stale (409)";
      else if (res.status === 409) procStatus = "Mismatch (409)";
      else if (res.status >= 500) procStatus = "Server Error";

      if (res.ok && res.data?.matched_rules) {
        lastEvalBreakdown.classList.remove("hidden");
        lastEvalText.textContent =
          `Winning decision: ${res.data.decision} | reason_codes: ${JSON.stringify(res.data.reason_codes)} | matched_rules: ${JSON.stringify(res.data.matched_rules)}` +
          (res.data.facts ? `\nFacts used: ${JSON.stringify(res.data.facts)}` : "");
      }

      saveTimelineEntry({
        session_id: check.parsed.session_id || "—",
        seq: check.parsed.seq ?? "—",
        type: check.parsed.type || "—",
        ts: check.parsed.ts || "—",
        received_at: check.parsed.received_at || "—",
        procStatus,
        httpStatus: res.status,
        durationMs: res.durationMs,
        outcome: res.ok ? res.data.decision : res.data?.error || `HTTP ${res.status}`,
        matched_rules: res.data?.matched_rules || [],
        rawReq: check.raw,
        respData: res.data,
      });
      inspectBackendSession();
    } catch (err) {
      const msg = err.name === "AbortError" ? "Request timed out (>8s)" : `Network error: ${err.message}`;
      showBanner(msg, false);
      renderResponseInspector("ERR", null, check.raw, { error: msg });
    }
  });

  renderTimelineAndSessions("");
})();
