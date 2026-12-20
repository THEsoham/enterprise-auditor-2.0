/**
 * ENTERPRISE AUDITOR 2.0 — EDITORIAL LEGAL-TECH CONTROLLER
 * Architecture: Evidence → Finding → Dual-Agent Verification → Negotiation Action
 * Palette: Dark Charcoal Sidebar (#111518) × Warm Ivory Canvas (#FBFBF9)
 */

document.addEventListener("DOMContentLoaded", () => {
  let auditData = null;
  let activeFindingsFilter = "all";
  let activeTimelineParty = "all";
  let activeTableIndex = 0;
  let currentDocPage = 1;
  let totalDocPages = 5;

  // Files converted from DOCX/TXT/MD have no real pages, so their citations name the section instead
  // The words the contract uses for each side, e.g. "Buyer" / "Seller"
  function roleLabel(side) {
    const parties = auditData?.parties || {};
    return side === "Customer" ? (parties.customer_role || "Customer") : (parties.provider_role || "Provider");
  }
  function relabelPartyFilters() {
    document.querySelectorAll(".filter-pill-btn[data-party]").forEach((btn) => {
      const side = btn.getAttribute("data-party");
      if (side === "Customer" || side === "Provider") btn.textContent = roleLabel(side);
    });
  }

  function pagesAreReal() {
    return !auditData || auditData.page_numbers_reliable !== false;
  }
  function pageText(page, fallback = "Page not identified") {
    if (!pagesAreReal()) return "No page numbers (converted file)";
    return page ? `Page ${page}` : fallback;
  }
  // Converted files are split into fixed-size parts for viewing; they are not the original's pages
  function pageWord() {
    return pagesAreReal() ? "Page" : "Part";
  }
  function citeWhere(page, section) {
    if (!pagesAreReal()) return section || "Converted file";
    return `Page ${page ?? "?"}`;
  }

  // Cached debate items
  let cachedDebateFindings = [];

  // =========================================================================
  // DOM ELEMENT REFERENCES
  // =========================================================================

  // Navigation & Screens
  const navItems = document.querySelectorAll(".workspace-tab-btn, .nav-item");
  const screens = document.querySelectorAll(".screen");
  const subtabBtns = document.querySelectorAll(".subtab-btn");
  const btnSidebarHome = document.getElementById("btn-sidebar-home");
  const btnStatusDrawer = document.getElementById("btn-status-drawer");

  // Contract Banner Elements
  const bannerContractTitle = document.getElementById("banner-contract-title");
  const bannerPartiesSubtitle = document.getElementById("banner-parties-subtitle");
  const bannerPages = document.getElementById("banner-pages");
  const bannerDate = document.getElementById("banner-date");
  const bannerDuration = document.getElementById("banner-duration");
  const btnBannerViewOriginal = document.getElementById("btn-banner-view-original");
  const btnBannerMore = document.getElementById("btn-banner-more");

  // Overview KPI Elements
  const kpiScoreNumber = document.getElementById("kpi-score-number");
  const kpiScoreAssessment = document.getElementById("kpi-score-assessment");
  const gaugeFillCircle = document.getElementById("gauge-fill-circle");
  const kpiTotalFindingsCount = document.getElementById("kpi-total-findings-count");
  const tierCountDealbreakers = document.getElementById("tier-count-dealbreakers");
  const tierCountWatchout = document.getElementById("tier-count-watchout");
  const tierCountProtections = document.getElementById("tier-count-protections");
  const tierCountMissing = document.getElementById("tier-count-missing");
  const intelStatPages = document.getElementById("intel-stat-pages");
  const intelStatSections = document.getElementById("intel-stat-sections");
  const intelStatEntities = document.getElementById("intel-stat-entities");
  const intelStatClauses = document.getElementById("intel-stat-clauses");
  const linkHowCalculated = document.getElementById("link-how-calculated");
  const linkViewAnalysisEngine = document.getElementById("link-view-analysis-engine");
  const linkSeeAllFindings = document.getElementById("link-see-all-findings");
  const linkSeeTimeline = document.getElementById("link-see-timeline");

  // Document Preview Mini Controls
  const btnPreviewPrev = document.getElementById("btn-preview-prev");
  const btnPreviewNext = document.getElementById("btn-preview-next");
  const previewPageCounter = document.getElementById("preview-page-counter");
  const miniPageHeader = document.getElementById("mini-page-header");

  // Overview Bottom Grid
  const topFindingsTbody = document.getElementById("top-findings-tbody");
  const overviewDatesList = document.getElementById("overview-dates-list");
  const overviewAiInsightText = document.getElementById("overview-ai-insight-text");

  // Nav badges
  const navCountRisks = document.getElementById("nav-count-risks");
  const navCountMissing = document.getElementById("nav-count-missing");
  const navCountDates = document.getElementById("nav-count-dates");

  // Findings View Elements
  const findingsFullStack = document.getElementById("findings-full-stack");
  const filterPillBtns = document.querySelectorAll(".filter-pill-btn[data-filter]");
  const countPillAll = document.getElementById("count-pill-all");
  const countPillDb = document.getElementById("count-pill-db");
  const countPillWo = document.getElementById("count-pill-wo");
  const countPillPr = document.getElementById("count-pill-pr");
  const btnExportFindingsJson = document.getElementById("btn-export-findings-json");
  const btnCopyAllRedlines = document.getElementById("btn-copy-all-redlines");

  // Contract View Elements
  const contractSectionsList = document.getElementById("contract-sections-list");
  const docVerbatimContent = document.getElementById("doc-verbatim-content");
  const docviewPageTitle = document.getElementById("docview-page-title");
  const btnDocviewPrev = document.getElementById("btn-docview-prev");
  const btnDocviewNext = document.getElementById("btn-docview-next");

  // Missing Clauses Elements
  const missingClausesTbody = document.getElementById("missing-clauses-tbody");

  // Courtroom & Debate Elements
  const courtroomQueryInput = document.getElementById("courtroom-query-input");
  const btnRunCourtroomDebate = document.getElementById("btn-run-courtroom-debate");
  const debateLiveArenaStage = document.getElementById("debate-live-arena-stage");
  const recheckPillBtns = document.querySelectorAll(".recheck-pill-btn");
  let selectedDebateRounds = 2; // Default: 2 Rechecks (Standard)
  let liveDebateAbortCtrl = null;

  // Timeline Elements
  const timelineFullTree = document.getElementById("timeline-full-tree");
  const timelinePartyBtns = document.querySelectorAll(".filter-pill-btn[data-party]");

  // Scanner Elements
  const scannerSigStatus = document.getElementById("scanner-sig-status");
  const scannerSigSubnotes = document.getElementById("scanner-sig-subnotes");
  const scannerTableTabs = document.getElementById("scanner-table-tabs");
  const scannerTableRender = document.getElementById("scanner-table-render");

  // Graph Canvas Elements
  const knowledgeGraphCanvas = document.getElementById("knowledge-graph-canvas");
  const graphViewportBox = document.getElementById("graph-viewport-box");
  const btnResetGraphCanvas = document.getElementById("btn-reset-graph-canvas");
  const btnGraphZoomIn = document.getElementById("btn-graph-zoom-in");
  const btnGraphZoomOut = document.getElementById("btn-graph-zoom-out");
  const btnGraphFit = document.getElementById("btn-graph-fit");
  const graphNodeInspector = document.getElementById("graph-node-inspector");
  const inspectorNodeType = document.getElementById("inspector-node-type");
  const inspectorNodeTitle = document.getElementById("inspector-node-title");
  const inspectorNodeDesc = document.getElementById("inspector-node-desc");
  const inspectorNodeRelations = document.getElementById("inspector-node-relations");
  const btnInspectorAction = document.getElementById("btn-inspector-action");
  const btnCloseInspector = document.getElementById("btn-close-inspector");
  const graphStatsLabel = document.getElementById("graph-stats-label");
  const graphChipFilterBtns = document.querySelectorAll(".graph-chip-btn[data-graph-filter]");

  // Pipeline Engine Elements
  const pipeValChunks = document.getElementById("pipe-val-chunks");

  // Executive Report Elements
  const executiveMemoRendered = document.getElementById("executive-memo-rendered");
  const btnCopyMemoText = document.getElementById("btn-copy-memo-text");
  const btnDownloadMemoFile = document.getElementById("btn-download-memo-file");

  // Global Header Actions
  const btnHeaderNewAudit = document.getElementById("btn-header-new-audit");
  const globalSearchInput = document.getElementById("global-search-input");
  const btnTopbarHelp = document.getElementById("btn-topbar-help");

  // Modals & Dialogs
  const modalEvidenceTrace = document.getElementById("modal-evidence-trace");
  const btnCloseTraceModal = document.getElementById("btn-close-trace-modal");
  const btnCloseTraceFooter = document.getElementById("btn-close-trace-footer");
  const modalTraceTitle = document.getElementById("modal-trace-title");
  const modalTraceSeverity = document.getElementById("modal-trace-severity");
  const modalTraceClause = document.getElementById("modal-trace-clause");
  const modalTraceVerified = document.getElementById("modal-trace-verified");
  const modalTracePlain = document.getElementById("modal-trace-plain");
  const modalTraceWhy = document.getElementById("modal-trace-why");
  const modalTraceQuote = document.getElementById("modal-trace-quote");
  const modalTraceRemedy = document.getElementById("modal-trace-remedy");
  const btnCopyModalTraceRemedy = document.getElementById("btn-copy-modal-trace-remedy");
  const traceStep1Desc = document.getElementById("trace-step-1-desc");

  // Quick Search Palette
  const modalQuickSearch = document.getElementById("modal-quick-search");
  const btnClosePalette = document.getElementById("btn-close-palette");
  const paletteSearchInput = document.getElementById("palette-search-input");
  const paletteResultsList = document.getElementById("palette-results-list");

  // Upload Modal & Direct File Input
  const modalUploadAudit = document.getElementById("modal-upload-audit");
  const btnCloseUploadModal = document.getElementById("btn-close-upload-modal");
  const modalFileInput = document.getElementById("modal-file-input");
  const modalDropArea = document.getElementById("modal-drop-area");
  const btnBrowseModal = document.getElementById("btn-browse-modal");
  const modalUploadProgress = document.getElementById("modal-upload-progress");
  const uploadStageText = document.getElementById("upload-stage-text");
  const uploadStageBar = document.getElementById("upload-stage-bar");
  const modalUploadError = document.getElementById("modal-upload-error");
  const modalUploadErrorMsg = document.getElementById("modal-upload-error-msg");
  const btnDismissUploadError = document.getElementById("btn-dismiss-upload-error");
  const btnRetryUpload = document.getElementById("btn-retry-upload");
  const heroDirectFileInput = document.getElementById("hero-direct-file-input");

  // Asymmetry Modal
  const modalAsymmetry = document.getElementById("modal-asymmetry");
  const btnCloseAsymModal = document.getElementById("btn-close-asym-modal");
  const modalAsymBody = document.getElementById("modal-asym-body");

  // Missing Clause Modal
  const modalMissingClause = document.getElementById("modal-missing-clause");
  const btnCloseMissingClause = document.getElementById("btn-close-missing-clause");
  const missingClauseModalTitle = document.getElementById("missing-clause-modal-title");
  const missingClauseModalWhy = document.getElementById("missing-clause-modal-why");
  const missingClauseModalCode = document.getElementById("missing-clause-modal-code");
  const btnCopyMissingClauseCode = document.getElementById("btn-copy-missing-clause-code");

  const toastContainer = document.getElementById("toast-container");

  // =========================================================================
  // SCREEN SWITCHING & NAVIGATION
  // =========================================================================
  function switchScreen(screenId, tabId) {
    screens.forEach((s) => s.classList.remove("active"));
    navItems.forEach((t) => {
      t.classList.remove("active");
      t.setAttribute("aria-selected", "false");
    });

    const targetScreen = document.getElementById(screenId);
    if (targetScreen) targetScreen.classList.add("active");

    const targetTab = document.getElementById(tabId);
    if (targetTab) {
      targetTab.classList.add("active");
      targetTab.setAttribute("aria-selected", "true");
    }

    // Scroll to top of stage
    const stage = document.getElementById("view-stage-scroll");
    if (stage) stage.scrollTo({ top: 0, behavior: "smooth" });

    // Handle Knowledge Graph canvas redraw when entering graph screen
    if (screenId === "screen-graph" && auditData) {
      setTimeout(() => drawKnowledgeGraph(auditData.graph), 120);
    }
  }

  navItems.forEach((tab) => {
    tab.addEventListener("click", () => {
      const screenId = tab.getAttribute("data-screen");
      switchScreen(screenId, tab.id);
    });
  });

  btnSidebarHome?.addEventListener("click", () => {
    switchScreen("screen-overview", "tab-overview");
  });

  linkSeeAllFindings?.addEventListener("click", () => {
    activeFindingsFilter = "all";
    updateFindingsFilterPills();
    renderFindingsScreen();
    switchScreen("screen-findings", "tab-findings");
  });

  // Universal Back to Overview buttons across all secondary screens
  document.querySelectorAll(".btn-back-overview").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchScreen("screen-overview", "tab-overview");
    });
  });

  // Overview Card 2 Findings Tier Badges -> jump directly to filtered findings
  document.querySelectorAll(".findings-tier-row").forEach((row) => {
    row.style.cursor = "pointer";
    row.setAttribute("title", "Click to view these findings");
    row.addEventListener("click", () => {
      const label = row.querySelector(".tier-label")?.textContent.toLowerCase() || "";
      if (label.includes("deal-breaker")) {
        activeFindingsFilter = "deal_breaker";
        switchFindingsSubView("risks");
      } else if (label.includes("watch")) {
        activeFindingsFilter = "watch_out";
        switchFindingsSubView("risks");
      } else if (label.includes("missing") || label.includes("protection")) {
        switchFindingsSubView("gaps");
      } else {
        activeFindingsFilter = "all";
        switchFindingsSubView("risks");
      }
      updateFindingsFilterPills();
      renderFindingsScreen();
      switchScreen("screen-findings", "tab-findings");
    });
  });

  // Overview Card 4 Document Reader triggers
  const cardDocPreview = document.getElementById("card-doc-preview");
  const btnOpenDocFromCard = document.getElementById("btn-open-doc-from-card");

  cardDocPreview?.addEventListener("click", () => {
    switchScreen("screen-contract", "tab-contract");
  });
  btnOpenDocFromCard?.addEventListener("click", (e) => {
    e.stopPropagation();
    switchScreen("screen-contract", "tab-contract");
  });

  const btnOpenCourtroomFromCard = document.getElementById("btn-open-courtroom-from-card");
  btnOpenCourtroomFromCard?.addEventListener("click", (e) => {
    e.stopPropagation();
    switchScreen("screen-courtroom", "tab-courtroom");
  });

  // Execution & Signatures Status Modal
  const cardSigStatusBadge = document.getElementById("card-sig-status-badge");
  const modalSigStatus = document.getElementById("modal-sig-status");
  const btnCloseSigStatus = document.getElementById("btn-close-sig-status");
  const btnCloseSigStatusFooter = document.getElementById("btn-close-sig-status-footer");

  cardSigStatusBadge?.addEventListener("click", (e) => {
    e.stopPropagation();
    modalSigStatus?.showModal();
  });
  btnCloseSigStatus?.addEventListener("click", () => modalSigStatus?.close());
  btnCloseSigStatusFooter?.addEventListener("click", () => modalSigStatus?.close());
  modalSigStatus?.addEventListener("click", (e) => {
    if (e.target === modalSigStatus) modalSigStatus.close();
  });

  // Overview Key Dates Link -> Jump to Document Reader Timeline
  const linkSeeAllDates = document.getElementById("link-see-all-dates");
  linkSeeAllDates?.addEventListener("click", () => {
    switchScreen("screen-contract", "tab-contract");
    switchReaderSidebarTab("timeline");
  });

  // Findings Segmented Sub-views (Flagged Risks vs Gap Analysis)
  const btnFindingsSubviewRisks = document.getElementById("btn-findings-subview-risks");
  const btnFindingsSubviewGaps = document.getElementById("btn-findings-subview-gaps");
  const findingsRisksWrapper = document.getElementById("findings-risks-wrapper");
  const missingClausesWrapper = document.getElementById("missing-clauses-wrapper");

  function switchFindingsSubView(subview) {
    if (subview === "gaps") {
      btnFindingsSubviewRisks?.classList.remove("active");
      btnFindingsSubviewGaps?.classList.add("active");
      btnFindingsSubviewRisks?.setAttribute("aria-selected", "false");
      btnFindingsSubviewGaps?.setAttribute("aria-selected", "true");
      if (findingsRisksWrapper) findingsRisksWrapper.style.display = "none";
      if (missingClausesWrapper) missingClausesWrapper.style.display = "flex";
    } else {
      btnFindingsSubviewRisks?.classList.add("active");
      btnFindingsSubviewGaps?.classList.remove("active");
      btnFindingsSubviewRisks?.setAttribute("aria-selected", "true");
      btnFindingsSubviewGaps?.setAttribute("aria-selected", "false");
      if (findingsRisksWrapper) findingsRisksWrapper.style.display = "block";
      if (missingClausesWrapper) missingClausesWrapper.style.display = "none";
    }
  }

  btnFindingsSubviewRisks?.addEventListener("click", () => switchFindingsSubView("risks"));
  btnFindingsSubviewGaps?.addEventListener("click", () => switchFindingsSubView("gaps"));

  // Reader Inspector Sidebar Tabs (Sections, Deadlines, Fee Tables)
  const btnReaderTabSections = document.getElementById("btn-reader-tab-sections");
  const btnReaderTabTimeline = document.getElementById("btn-reader-tab-timeline");
  const btnReaderTabTables = document.getElementById("btn-reader-tab-tables");
  const readerPanelSections = document.getElementById("reader-panel-sections");
  const readerPanelTimeline = document.getElementById("reader-panel-timeline");
  const readerPanelTables = document.getElementById("reader-panel-tables");

  function switchReaderSidebarTab(tabName) {
    [btnReaderTabSections, btnReaderTabTimeline, btnReaderTabTables].forEach((b) => b?.classList.remove("active"));
    [readerPanelSections, readerPanelTimeline, readerPanelTables].forEach((p) => {
      if (p) p.style.display = "none";
    });

    if (tabName === "timeline") {
      btnReaderTabTimeline?.classList.add("active");
      if (readerPanelTimeline) readerPanelTimeline.style.display = "flex";
    } else if (tabName === "tables") {
      btnReaderTabTables?.classList.add("active");
      if (readerPanelTables) readerPanelTables.style.display = "flex";
    } else {
      btnReaderTabSections?.classList.add("active");
      if (readerPanelSections) readerPanelSections.style.display = "flex";
    }
  }

  btnReaderTabSections?.addEventListener("click", () => switchReaderSidebarTab("sections"));
  btnReaderTabTimeline?.addEventListener("click", () => switchReaderSidebarTab("timeline"));
  btnReaderTabTables?.addEventListener("click", () => switchReaderSidebarTab("tables"));

  // Score Calculation Modal
  const modalScoreCalc = document.getElementById("modal-score-calc");
  const btnCloseScoreCalc = document.getElementById("btn-close-score-calc");
  const btnCloseScoreCalcFooter = document.getElementById("btn-close-score-calc-footer");

  linkHowCalculated?.addEventListener("click", () => {
    modalScoreCalc?.showModal();
  });
  btnCloseScoreCalc?.addEventListener("click", () => {
    modalScoreCalc?.close();
  });
  btnCloseScoreCalcFooter?.addEventListener("click", () => {
    modalScoreCalc?.close();
  });
  modalScoreCalc?.addEventListener("click", (e) => {
    if (e.target === modalScoreCalc) modalScoreCalc.close();
  });

  // =========================================================================
  // TOAST NOTIFICATIONS & CLIPBOARD HELPERS
  // =========================================================================
  function showToast(message, type = "success") {
    if (!toastContainer) return;
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;

    let iconSymbol = "✓";
    let iconColor = "#10B981";
    if (type === "error" || type === "❌") {
      iconSymbol = "✕";
      iconColor = "#EF4444";
    } else if (type === "warning" || type === "⚠️") {
      iconSymbol = "!";
      iconColor = "#F59E0B";
    } else if (type === "info" || type === "⏳" || type === "📋") {
      iconSymbol = "ℹ";
      iconColor = "#6366F1";
    }

    toast.innerHTML = `<span style="display:inline-flex; align-items:center; justify-content:center; width:18px; height:18px; border-radius:50%; background:rgba(255,255,255,0.15); color:${iconColor}; font-weight:700; font-size:11px;">${iconSymbol}</span> <span>${escapeHtml(message)}</span>`;
    toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(8px) scale(0.96)";
      toast.style.transition = "all 0.22s cubic-bezier(0.16, 1, 0.3, 1)";
      setTimeout(() => toast.remove(), 220);
    }, 2800);
  }

  async function copyToClipboard(text, btnElement, successMsg = "Copied to clipboard!") {
    if (!text) return;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      showToast(successMsg, "success");
      if (btnElement) {
        const origText = btnElement.innerHTML;
        btnElement.innerHTML = `<span>Copied ✓</span>`;
        setTimeout(() => { btnElement.innerHTML = origText; }, 1800);
      }
    } catch (e) {
      showToast("Unable to copy to clipboard", "warning");
    }
  }

  // =========================================================================
  // DATA RENDERING (MAIN PIPELINE)
  // =========================================================================
  function renderAll(data) {
    if (!data) return;
    auditData = data;

    try { renderBanner(data); } catch (e) { console.warn("renderBanner warning:", e); }
    try { updateVerifierBadge((data.findings || []).map((f) => f.verifier_model).find(Boolean)); } catch (e) { console.warn("updateVerifierBadge warning:", e); }
    try { renderOverviewKPIs(data); } catch (e) { console.warn("renderOverviewKPIs warning:", e); }
    try { renderTopFindingsTable(data); } catch (e) { console.warn("renderTopFindingsTable warning:", e); }
    try { renderOverviewKeyDates(data); } catch (e) { console.warn("renderOverviewKeyDates warning:", e); }
    try { renderOverviewAiInsight(data); } catch (e) { console.warn("renderOverviewAiInsight warning:", e); }
    try { renderFindingsScreen(); } catch (e) { console.warn("renderFindingsScreen warning:", e); }
    try { renderContractView(data); } catch (e) { console.warn("renderContractView warning:", e); }
    try { renderMissingProtections(data.missing_clauses); } catch (e) { console.warn("renderMissingProtections warning:", e); }
    try { renderCourtroomArena(data.findings); } catch (e) { console.warn("renderCourtroomArena warning:", e); }
    try { renderTimeline(data.obligations); } catch (e) { console.warn("renderTimeline warning:", e); }
    try { renderScanner(data.signature_status || data.signatures, data.tables); } catch (e) { console.warn("renderScanner warning:", e); }
    try { renderPipelineStats(data); } catch (e) { console.warn("renderPipelineStats warning:", e); }
    try { renderExecutiveReport(data); } catch (e) { console.warn("renderExecutiveReport warning:", e); }
    try { renderNotContractState(data); } catch (e) { console.warn("renderNotContractState warning:", e); }
    try { renderKeyFacts(data); } catch (e) { console.warn("renderKeyFacts warning:", e); }

    // Update nav counter badges
    try {
      const dbCount = data.health?.deal_breakers_count || (data.health?.deal_breakers || []).length || 0;
      const woCount = data.health?.watch_out_count || (data.health?.watch_out || []).length || 0;
      const msCount = data.health?.missing_protections_count || (data.missing_clauses || []).length || 0;
      const dateCount = (data.obligations?.timeline_items || []).length || 0;

      const prCount = data.health?.protections_count || (data.health?.protections || []).length || 0;
      if (navCountRisks) navCountRisks.textContent = dbCount + woCount + prCount;
      if (navCountMissing) navCountMissing.textContent = msCount;
      if (navCountDates) navCountDates.textContent = dateCount;
    } catch (_) {}
  }

  // Uploads and debates answer at once with a job id (202); the work runs on the server and
  // this polls until it is done, so no request outlives a proxy's ~100 s timeout.
  const JOB_POLL_MS = 3000;
  async function jobResult(res, { signal, onProgress } = {}) {
    const errorOf = async (response) => {
      const body = await response.json().catch(() => ({}));
      if (response.status === 524 || response.status === 504) {
        return new Error("The connection to the server timed out. Please try again.");
      }
      return new Error(body.detail || `Server returned HTTP ${response.status}`);
    };
    if (!res.ok) throw await errorOf(res);
    const first = await res.json();
    if (res.status !== 202 || !first.job_id) return first;

    // When the page gives up on this job (a new debate topic), ask the server to drop it if it is
    // still queued, so it does not hold up uploads waiting behind it
    const cancelOnServer = () => {
      fetch(`/api/jobs/${encodeURIComponent(first.job_id)}`, { method: "DELETE" }).catch(() => {});
    };
    if (signal?.aborted) { cancelOnServer(); throw new DOMException("Aborted", "AbortError"); }
    signal?.addEventListener("abort", cancelOnServer, { once: true });

    let failures = 0;
    try {
      for (;;) {
        await new Promise((resolve, reject) => {
          const onAbort = () => { clearTimeout(t); reject(new DOMException("Aborted", "AbortError")); };
          const t = setTimeout(() => { signal?.removeEventListener("abort", onAbort); resolve(); }, JOB_POLL_MS);
          signal?.addEventListener("abort", onAbort, { once: true });
        });
        let job;
        try {
          const poll = await fetch(`/api/jobs/${encodeURIComponent(first.job_id)}`, { signal });
          if (poll.status === 404) throw await errorOf(poll);
          if (!poll.ok) throw new Error(`HTTP ${poll.status}`);
          job = await poll.json();
          failures = 0;
        } catch (err) {
          if (err.name === "AbortError" || /unknown or expired/.test(err.message)) throw err;
          // A dropped poll (network blip, tunnel hiccup) is retried; the job keeps running
          if (++failures >= 10) throw new Error("Lost contact with the server while it was working. Please try again.");
          continue;
        }
        if (job.status === "done") return job.result;
        if (job.status === "error" || job.status === "cancelled") {
          throw new Error(job.error || "The server could not finish this document.");
        }
        onProgress?.(job);
      }
    } finally {
      signal?.removeEventListener("abort", cancelOnServer);
    }
  }

  function isNotContract(data) {
    return data?.contract_profile?.contract_type === "not_a_contract" || data?.health?.rating === "Not a Contract";
  }

  const JOB_TYPES = new Set(["job_offer", "job_description"]);
  function isJobDocument(data) {
    return JOB_TYPES.has(data?.contract_profile?.contract_type);
  }

  // Offer letters and job descriptions: pay, role, dates and eligibility, each backed by a quote
  function renderKeyFacts(data) {
    const card = document.getElementById("key-facts-card");
    const grid = document.getElementById("key-facts-grid");
    if (!card || !grid) return;
    const facts = (data.key_facts || []).filter((f) => f.value && f.value !== "Not stated");
    card.hidden = !facts.length;
    grid.innerHTML = "";
    if (!facts.length) return;

    const notStated = (data.key_facts || []).filter((f) => !f.value || f.value === "Not stated").map((f) => f.label);
    const subtitle = document.getElementById("key-facts-subtitle");
    if (subtitle) {
      subtitle.textContent = "Read from the document; every fact is quoted word for word. Select one to see the quote."
        + (notStated.length ? ` Not stated: ${notStated.join(", ")}.` : "");
    }

    facts.forEach((fact) => {
      const item = document.createElement("div");
      item.className = "key-fact";
      const term = document.createElement("dt");
      term.textContent = fact.label;
      const value = document.createElement("dd");
      if (fact.quote) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = fact.value;
        const quote = document.createElement("blockquote");
        quote.className = "key-fact-quote";
        quote.textContent = `“${fact.quote}”` + (fact.page && pagesAreReal() ? ` (page ${fact.page})` : "");
        details.append(summary, quote);
        value.appendChild(details);
      } else {
        value.textContent = fact.value;
      }
      item.append(term, value);
      grid.appendChild(item);
    });
  }

  // A job ad or notice gets a plain explanation, not an empty audit with contract-only labels
  function renderNotContractState(data) {
    const notContract = isNotContract(data);
    const notice = document.getElementById("not-contract-notice");
    if (notice) notice.hidden = !notContract;
    // A job description or notice is never signed, so its signature status means nothing
    const unsigned = notContract || data?.contract_profile?.contract_type === "job_description";
    const sigBadge = document.getElementById("card-sig-status-badge");
    if (sigBadge) sigBadge.style.display = unsigned ? "none" : "flex";
    const scoreTitle = document.getElementById("kpi-score-title");
    if (scoreTitle) {
      scoreTitle.textContent = data?.contract_profile?.contract_type === "job_offer" ? "Offer Safety Score" : "Contract Safety Score";
    }
    if (notContract && bannerPartiesSubtitle) {
      bannerPartiesSubtitle.textContent = "No contracting parties found";
    }
  }

  document.getElementById("btn-not-contract-upload")?.addEventListener("click", () => openUploadModal());

  // 1. Contract Header Banner
  function renderBanner(data) {
    const contractName = data.display_name || data.document_name;
    if (bannerContractTitle) {
      bannerContractTitle.textContent = contractName ? formatDocumentTitle(contractName) : "Audited Agreement";
    }

    if (bannerPartiesSubtitle) {
      const cust = data.parties?.customer;
      const prov = data.parties?.provider;
      if (cust && prov) {
        bannerPartiesSubtitle.innerHTML = `${escapeHtml(cust)} <span class="parties-x">×</span> ${escapeHtml(prov)}`;
      } else if (cust || prov) {
        bannerPartiesSubtitle.textContent = cust || prov;
      } else {
        bannerPartiesSubtitle.textContent = "Parties: Unspecified in Agreement";
      }
    }

    // Which kind of contract was detected, which decides the clause checklist used
    const bannerFormat = document.getElementById("banner-format");
    if (bannerFormat && data.contract_profile?.contract_type_label) {
      bannerFormat.textContent = data.contract_profile.contract_type_label + (data.contract_profile.is_template ? " (unfilled template)" : "");
    }

    if (bannerDate) {
      // The date the contract says it takes effect; older reports do not have it
      bannerDate.textContent = data.contract_profile?.effective_date || "Date not stated";
    }

    if (bannerPages) {
      const p = data.num_pages || (data.pages ? data.pages.length : 0);
      bannerPages.textContent = p > 0 ? `${p} ${p === 1 ? "page" : "pages"}` : "Document Processed";
    }

    if (miniPageHeader) {
      miniPageHeader.textContent = contractName ? formatDocumentTitle(contractName) : "Audited Agreement";
    }

    const miniPageSub = document.getElementById("mini-page-sub");
    if (miniPageSub) {
      const p = data.num_pages || (data.pages ? data.pages.length : 0);
      miniPageSub.textContent = p > 0 ? `${p} ${p === 1 ? "page" : "pages"} audited` : "Audited document";
    }
  }

  function formatDocumentTitle(filename) {
    return filename
      .replace(/\.pdf$/i, "")
      .replace(/\.docx$/i, "")
      .replace(/\.txt$/i, "")
      .replace(/\.md$/i, "")
      .replace(/_/g, " ")
      .replace(/-/g, " ")
      .split(" ")
      .map(w => w.charAt(0).toUpperCase() + w.slice(1))
      .join(" ");
  }

  // 2. Overview 4-KPI Metric Cards
  function renderOverviewKPIs(data) {
    const health = data.health || {};
    const score = typeof health.health_score === "number" ? Math.round(health.health_score) : null;
    const db = health.deal_breakers_count ?? (health.deal_breakers?.length || 0);
    const wo = health.watch_out_count ?? (health.watch_out?.length || 0);
    const pr = health.protections_count ?? (health.protections?.length || 0);
    const ms = health.missing_protections_count ?? (data.missing_clauses?.length || 0);
    // Missing protections are listed separately, so they are not counted as findings
    const total = db + wo + pr;

    // Score Circle & Assessment Text
    if (kpiScoreNumber) kpiScoreNumber.textContent = score ?? "—";

    let scoreColor = "#059669";
    let assessHtml = `<strong>Safe and balanced.</strong> Terms conform to standard enterprise baselines.`;

    // The wording follows the rating calculated by the backend's health score
    const issues = db
      ? `${db} deal-breaker ${db === 1 ? "issue requires" : "issues require"}`
      : `${wo} watch-out ${wo === 1 ? "term requires" : "terms require"}`;
    if (health.rating === "Critical" || health.rating === "High Risk") {
      scoreColor = "#DC2626";
      assessHtml = `<strong>${health.rating}.</strong> ${issues} renegotiation before signing.`;
    } else if (health.rating === "Moderate") {
      scoreColor = "#D97706";
      assessHtml = `<strong>Moderate risk.</strong> ${issues} attention before signing.`;
    } else if (db || wo) {
      assessHtml = `<strong>Strong.</strong> ${issues} a review before signing.`;
    }

    // Unfilled templates and documents that are not contracts get their own warning
    const warnings = health.warnings || [];
    if (health.rating === "Job Description") {
      scoreColor = "#64748B";
      const flags = db + wo;
      assessHtml = `<strong>Job description, not scored.</strong> It binds no one, so there is no safety score. `
        + (flags ? `${flags} ${flags === 1 ? "point needs" : "points need"} checking before you apply or accept.` : "See the key facts above.");
    } else if (health.rating === "Not a Contract") {
      scoreColor = "#64748B";
      assessHtml = `<strong>Not a contract.</strong> ${escapeHtml(warnings[0] || "This document was not scored.")}`;
    } else if (health.rating === "Incomplete Draft") {
      scoreColor = "#D97706";
      assessHtml = `<strong>Incomplete draft.</strong> ${escapeHtml(warnings[0] || "Key terms are left blank.")}`;
    } else if (warnings.length) {
      assessHtml += ` <br><span style="color:#B45309;">⚠️ ${escapeHtml(warnings[0])}</span>`;
    }

    if (kpiScoreAssessment) kpiScoreAssessment.innerHTML = assessHtml;

    // SVG Gauge Dashoffset (circumference = 2 * PI * 40 ≈ 251.32)
    if (gaugeFillCircle) {
      const c = 251.32;
      const offset = c - (Math.min(100, Math.max(0, score ?? 0)) / 100) * c;
      gaugeFillCircle.style.strokeDashoffset = offset;
      gaugeFillCircle.style.stroke = scoreColor;
    }

    // Tier counts
    if (kpiTotalFindingsCount) kpiTotalFindingsCount.textContent = `${total} total findings`;
    if (tierCountDealbreakers) tierCountDealbreakers.textContent = db;
    if (tierCountWatchout) tierCountWatchout.textContent = wo;
    if (tierCountProtections) tierCountProtections.textContent = pr;
    if (tierCountMissing) tierCountMissing.textContent = ms;

    // Intelligence Metrics
    const citedChunks = new Set((data.findings || []).flatMap((f) => (f.evidence || []).map((e) => e.chunk_id)).filter(Boolean));
    if (intelStatPages) intelStatPages.textContent = data.num_pages || (data.pages?.length || 0);
    if (intelStatSections) intelStatSections.textContent = data.num_sections || "—";
    if (intelStatEntities) intelStatEntities.textContent = data.graph?.nodes?.length || 0;
    if (intelStatClauses) intelStatClauses.textContent = citedChunks.size;
  }

  // Severity pill straight from the finding's own severity
  function severityPill(finding) {
    // Severity measures risk, so a protective clause is labelled as such instead
    if (finding.bucket === "protection") return { cls: "pill-medium", label: "Protection" };
    const severity = String(finding.severity || "").toLowerCase();
    if (severity === "critical") return { cls: "pill-critical", label: "Critical" };
    if (severity === "high") return { cls: "pill-high", label: "High" };
    if (severity === "medium") return { cls: "pill-medium", label: "Medium" };
    if (severity === "low") return { cls: "pill-medium", label: "Low" };
    return { cls: "pill-medium", label: "Unrated" };
  }

  // "10. TERMINATION" -> "§10"; falls back to the section text, never to an invented number
  function clauseRef(finding) {
    const section = finding.evidence?.[0]?.section || finding.section || "";
    const number = section.match(/^(\d+(?:\.\d+)*)\./);
    if (number) return `§${number[1]}`;
    return section ? section.slice(0, 24) : "—";
  }

  // Skeptic's verdict and confidence, e.g. "Accepted 95%"
  function verificationLabel(finding) {
    const verdict = String(finding.verdict || "").toUpperCase();
    if (!verdict) return "Not verified";
    const word = verdict.charAt(0) + verdict.slice(1).toLowerCase();
    const conf = finding.verification_confidence;
    return typeof conf === "number" && conf > 0 ? `${word} ${Math.round(conf * 100)}%` : word;
  }

  // 3. Top Findings Table (Overview Lower Left)
  function renderTopFindingsTable(data) {
    if (!topFindingsTbody) return;
    topFindingsTbody.innerHTML = "";

    // Risks first (deal-breakers, then watch-outs), then protections
    const bucketOrder = { deal_breaker: 0, watch_out: 1, protection: 2 };
    const topItems = [...(data.findings || [])]
      .sort((a, b) => (bucketOrder[a.bucket] ?? 3) - (bucketOrder[b.bucket] ?? 3))
      .slice(0, 5);

    if (!topItems.length) {
      topFindingsTbody.innerHTML = `<tr><td colspan="6" style="color: var(--text-muted);">No verified findings for this contract.</td></tr>`;
      return;
    }

    topItems.forEach((finding) => {
      const tr = document.createElement("tr");

      const { cls: sevClass, label: sevLabel } = severityPill(finding);
      const ev = finding.evidence?.[0] || {};
      const sectionCode = clauseRef(finding);
      const pageNum = pagesAreReal() ? (ev.page ?? "—") : "—";
      const verifiedText = verificationLabel(finding);

      tr.innerHTML = `
        <td>
          <span class="pill-severity ${sevClass}">
            <span class="sev-dot"></span>
            ${sevLabel}
          </span>
        </td>
        <td>
          <div style="font-weight: 600; color: var(--text-primary); line-height: 1.3;">
            ${escapeHtml(finding.title || finding.claim || "Contract risk identified")}
          </div>
        </td>
        <td>
          <span class="clause-ref-code">${escapeHtml(sectionCode)}</span>
        </td>
        <td>
          <span class="page-num-cell">${pageNum}</span>
        </td>
        <td>
          <span class="badge-ai-verified btn-trace-trigger" title="Inspect 6-step AI retrieval trace">
            <svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2.5">
              <polyline points="20 6 9 17 4 12"/>
            </svg>
            ${escapeHtml(verifiedText)}
          </span>
        </td>
        <td>
          <button class="btn-view-evidence btn-trace-trigger">
            View evidence →
          </button>
        </td>
      `;

      tr.querySelectorAll(".btn-trace-trigger").forEach((btn) => {
        btn.addEventListener("click", () => {
          openEvidenceTraceModal(finding, sectionCode, pageNum);
        });
      });

      topFindingsTbody.appendChild(tr);
    });
  }

  // 4. Overview Key Dates
  function renderOverviewKeyDates(data) {
    if (!overviewDatesList) return;
    overviewDatesList.innerHTML = "";

    const rawTimeline = data.obligations?.timeline_items || data.obligations?.timeline || [];
    if (!rawTimeline.length) {
      overviewDatesList.innerHTML = `<div class="dates-item-row"><div class="dates-item-details"><span class="dates-item-date">No deadlines or notice periods found in this contract.</span></div></div>`;
      return;
    }

    const colors = ["dates-dot-green", "dates-dot-blue", "dates-dot-amber", "dates-dot-red"];
    const itemsToUse = rawTimeline.slice(0, 4).map((item, i) => {
      const text = item.duty || item.action || "";
      return {
        label: item.timeframe_label || item.period_label || "Milestone",
        value: text.length > 45 ? text.slice(0, 45) + "..." : text,
        color: colors[i],
      };
    });

    itemsToUse.forEach((d) => {
      const row = document.createElement("div");
      row.className = "dates-item-row";
      row.innerHTML = `
        <span class="dates-status-dot ${d.color}"></span>
        <div class="dates-item-details">
          <span class="dates-item-title">${escapeHtml(d.label)}</span>
          <span class="dates-item-date">${escapeHtml(d.value)}</span>
        </div>
      `;
      overviewDatesList.appendChild(row);
    });
  }

  // 5. Overview AI Insight
  function renderOverviewAiInsight(data) {
    if (!overviewAiInsightText) return;
    // Summarise this contract's own verified findings
    const findings = data.findings || [];
    const dealBreakers = findings.filter((f) => f.bucket === "deal_breaker");
    const watchOuts = findings.filter((f) => f.bucket === "watch_out");
    const protections = findings.filter((f) => f.bucket === "protection");
    const titles = (list) => list.map((f) => f.title).filter(Boolean).join("; ");

    const parts = [];
    if (dealBreakers.length) parts.push(`Negotiate before signing: ${titles(dealBreakers)}.`);
    if (watchOuts.length) parts.push(`Review closely: ${titles(watchOuts)}.`);
    if (protections.length) parts.push(`Keep as drafted: ${titles(protections)}.`);
    const firstRedline = dealBreakers[0]?.suggested_negotiation || watchOuts[0]?.suggested_negotiation;
    if (firstRedline) parts.push(`Suggested first redline: ${firstRedline}`);

    overviewAiInsightText.textContent = parts.length
      ? parts.join(" ")
      : "No verified risks or protections were found for the audited topics.";
  }

  // 6. Comprehensive Findings Screen
  function updateFindingsFilterPills() {
    filterPillBtns.forEach((btn) => {
      if (btn.getAttribute("data-filter") === activeFindingsFilter) {
        btn.classList.add("active");
      } else {
        btn.classList.remove("active");
      }
    });
  }

  filterPillBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFindingsFilter = btn.getAttribute("data-filter");
      updateFindingsFilterPills();
      renderFindingsScreen();
    });
  });

  function renderFindingsScreen() {
    if (!findingsFullStack || !auditData) return;
    findingsFullStack.innerHTML = "";

    // Full findings carry the Skeptic's verdict; keep the same bucket order as before
    const bucketOrder = { deal_breaker: 0, watch_out: 1, protection: 2 };
    const all = (auditData.findings || [])
      .filter((f) => f.bucket in bucketOrder)
      .sort((a, b) => bucketOrder[a.bucket] - bucketOrder[b.bucket]);
    const countBucket = (bucket) => all.filter((f) => f.bucket === bucket).length;

    if (countPillAll) countPillAll.textContent = all.length;
    if (countPillDb) countPillDb.textContent = countBucket("deal_breaker");
    if (countPillWo) countPillWo.textContent = countBucket("watch_out");
    if (countPillPr) countPillPr.textContent = countBucket("protection");

    const findingsCountTab = document.getElementById("findings-count-tab");
    if (findingsCountTab) findingsCountTab.textContent = all.length;

    const filtered = all.filter((f) => {
      if (activeFindingsFilter === "all") return true;
      return f.bucket === activeFindingsFilter;
    });

    if (filtered.length === 0) {
      findingsFullStack.innerHTML = `
        <div style="padding: 48px; text-align: center; color: var(--text-muted); background: #FFFFFF; border: 1px dashed var(--border-light); border-radius: var(--radius-md);">
          No findings in this category.
        </div>
      `;
      return;
    }

    filtered.forEach((finding, idx) => {
      const card = document.createElement("div");
      card.className = "detailed-finding-card";

      const isDb = finding.bucket === "deal_breaker";
      const isWo = finding.bucket === "watch_out";
      const sevClass = isDb ? "pill-critical" : isWo ? "pill-high" : "pill-medium";
      const sevText = isDb ? "Deal-Breaker (Critical)" : isWo ? "Watch-Out Warning" : "Protective Clause";

      const ev = finding.evidence?.[0] || {};
      const clauseStr = ev.section || "Section not identified";
      const pageStr = pageText(ev.page);
      const quoteStr = ev.quote || finding.claim || "";
      const remedyStr = finding.suggested_negotiation || finding.recommendation || "";

      card.innerHTML = `
        <div class="card-finding-head">
          <div class="finding-title-and-badges">
            <div class="finding-badges-row">
              <span class="pill-severity ${sevClass}">
                <span class="sev-dot"></span>
                ${sevText}
              </span>
              <span class="finding-meta-location">${escapeHtml(clauseStr)} • ${escapeHtml(pageStr)}</span>
            </div>
            <h3 class="finding-h3-title">${escapeHtml(finding.title || finding.claim)}</h3>
          </div>
          <span class="badge-ai-verified">
            ✓ ${escapeHtml(verificationLabel(finding))}${finding.verifier_model ? ` • ${escapeHtml(describeVerifier(finding.verifier_model))}` : ""}
          </span>
        </div>

        <div class="finding-plain-english-text">
          ${escapeHtml(finding.plain_english || finding.claim)}
        </div>

        <div class="finding-why-box">
          <strong>Why this matters to you:</strong> ${escapeHtml(finding.why_flagged || "Creates legal exposure or unbalanced liability.")}
        </div>

        ${quoteStr ? `
          <div class="finding-evidence-quote-box">
            "${escapeHtml(quoteStr)}"
          </div>
        ` : ""}

        <div class="finding-card-actions-bar">
          <div class="actions-left-trace">
            <button class="btn-view-evidence btn-open-trace" data-index="${idx}">
              Inspect AI Analysis Trace →
            </button>
          </div>
          <div class="actions-right-buttons">
            ${remedyStr ? `
              <button class="btn-outline-legal btn-copy-redline" data-text="${escapeHtml(remedyStr)}">
                Copy Redline Counter-Proposal
              </button>
            ` : ""}
            <button class="btn-dark btn-cross-examine" data-title="${escapeHtml(finding.title || finding.claim)}">
              Cross-Examine in AI Debate →
            </button>
          </div>
        </div>
      `;

      card.querySelector(".btn-open-trace")?.addEventListener("click", () => {
        openEvidenceTraceModal(finding, clauseRef(finding), pageStr);
      });

      card.querySelector(".btn-copy-redline")?.addEventListener("click", (e) => {
        copyToClipboard(remedyStr, e.currentTarget, "Redline copy saved to clipboard!");
      });

      card.querySelector(".btn-cross-examine")?.addEventListener("click", () => {
        switchScreen("screen-courtroom", "tab-courtroom");
        triggerLiveDebate(finding.title || finding.claim);
      });

      findingsFullStack.appendChild(card);
    });
  }

  // 7. Contract View (Reader)
  function renderContractView(data) {
    if (!docVerbatimContent || !contractSectionsList) return;

    const pages = data?.pages || [];
    totalDocPages = Math.max(pages.length, data?.num_pages || 1);

    contractSectionsList.innerHTML = "";
    const outline = Array.isArray(data?.sections) ? data.sections : [];
    if (outline.length > 0) {
      // Section headings with the page each starts on
      outline.forEach((sec) => {
        const pageNum = sec.page || 1;
        const title = String(sec.title || "Section");
        const btn = document.createElement("button");
        btn.className = `outline-item-btn ${pageNum === currentDocPage ? "active" : ""}`;
        btn.innerHTML = `
          <span>${escapeHtml(title.length > 40 ? title.slice(0, 38) + "..." : title)}</span>
          <span style="font-family:var(--font-mono); font-size:11px; color:var(--text-dim);">${pagesAreReal() ? "p." : "part"} ${pageNum}</span>
        `;
        btn.addEventListener("click", () => {
          currentDocPage = pageNum;
          renderContractPage(currentDocPage);
        });
        contractSectionsList.appendChild(btn);
      });
    } else if (pages.length > 0) {
      pages.forEach((p, i) => {
        const pageNum = p.page_number || (i + 1);
        const lines = (p.text || "").split("\n").map(l => l.trim()).filter(l => l.length > 3);
        const firstLine = lines[0] || `${pageWord()} ${pageNum}`;
        const titleSnippet = firstLine.length > 40 ? firstLine.slice(0, 38) + "..." : firstLine;

        const btn = document.createElement("button");
        btn.className = `outline-item-btn ${pageNum === currentDocPage ? "active" : ""}`;
        btn.innerHTML = `
          <span>${escapeHtml(titleSnippet)}</span>
          <span style="font-family:var(--font-mono); font-size:11px; color:var(--text-dim);">${pagesAreReal() ? "p." : "part"} ${pageNum}</span>
        `;
        btn.addEventListener("click", () => {
          currentDocPage = pageNum;
          renderContractPage(currentDocPage);
        });
        contractSectionsList.appendChild(btn);
      });
    } else {
      const btn = document.createElement("button");
      btn.className = "outline-item-btn active";
      btn.innerHTML = `
        <span>${escapeHtml(data?.document_name || "Document Text")}</span>
        <span style="font-family:var(--font-mono); font-size:11px; color:var(--text-dim);">p. 1</span>
      `;
      btn.addEventListener("click", () => {
        currentDocPage = 1;
        renderContractPage(1);
      });
      contractSectionsList.appendChild(btn);
    }

    renderContractPage(currentDocPage);
  }

  function renderContractPage(pageNum) {
    if (!docVerbatimContent) return;
    if (docviewPageTitle) docviewPageTitle.textContent = `${pageWord()} ${pageNum} of ${totalDocPages}`;
    if (previewPageCounter) previewPageCounter.textContent = `${pageWord()} ${pageNum} of ${totalDocPages}`;

    const pages = auditData?.pages || [];
    const targetPage = pages.find((p) => p.page_number === pageNum) || pages[pageNum - 1];

    if (!targetPage || !targetPage.text) {
      docVerbatimContent.innerHTML = `<div style="padding: 40px 20px; text-align: center; color: var(--text-muted); font-size: 13.5px;">No extracted text available for Page ${pageNum}. Please upload a document to view verbatim clauses.</div>`;
      return;
    }

    let pageHtml = escapeHtml(targetPage.text);

    // Highlight any findings quotes found on this page
    const pageFindings = (auditData?.findings || []).filter(
      (f) => f.page_number === pageNum || (!f.page_number && pageNum === 1)
    );

    pageFindings.forEach((f) => {
      const quote = (f.quote || "").trim();
      if (quote && quote.length > 8) {
        const escapedQuote = escapeHtml(quote);
        if (pageHtml.includes(escapedQuote)) {
          const highlighted = `<span class="doc-highlight-risk" data-finding-id="${escapeHtml(f.id || "")}" title="Finding: ${escapeHtml(f.title || f.claim || "")}">${escapedQuote}</span>`;
          pageHtml = pageHtml.replaceAll(escapedQuote, highlighted);
        }
      }
    });

    docVerbatimContent.innerHTML = `<pre style="white-space: pre-wrap; font-family: var(--font-mono); font-size: 12.5px; line-height: 1.65; margin: 0; color: #1E293B;">${pageHtml}</pre>`;

    docVerbatimContent.querySelectorAll(".doc-highlight-risk").forEach((el) => {
      el.addEventListener("click", () => {
        const fid = el.getAttribute("data-finding-id");
        const found = (auditData?.findings || []).find((f) => f.id === fid) || auditData?.health?.deal_breakers?.[0];
        if (found) {
          openEvidenceTraceModal(found, clauseRef(found), pageNum);
        } else {
          showToast("Verbatim evidence selected: Finding cross-referenced", "info");
        }
      });
    });

    // Update outline sidebar active states
    document.querySelectorAll(".outline-item-btn").forEach((btn, idx) => {
      btn.classList.toggle("active", idx + 1 === pageNum);
    });
  }

  btnDocviewPrev?.addEventListener("click", () => {
    if (currentDocPage > 1) {
      currentDocPage--;
      renderContractPage(currentDocPage);
    }
  });

  btnDocviewNext?.addEventListener("click", () => {
    if (currentDocPage < totalDocPages) {
      currentDocPage++;
      renderContractPage(currentDocPage);
    }
  });

  btnPreviewPrev?.addEventListener("click", () => {
    if (currentDocPage > 1) {
      currentDocPage--;
      renderContractPage(currentDocPage);
    }
  });

  btnPreviewNext?.addEventListener("click", () => {
    if (currentDocPage < totalDocPages) {
      currentDocPage++;
      renderContractPage(currentDocPage);
    }
  });

  // 8. Missing Protections Screen (Gap Analysis Subview)
  function renderMissingProtections(missing) {
    const missingCountTab = document.getElementById("missing-count-tab");
    // Present clauses are listed too, but only missing or weak ones count as gaps
    if (missingCountTab) {
      missingCountTab.textContent = (missing || []).filter((m) => String(m.status || "").toUpperCase() !== "PRESENT").length;
    }

    if (!missingClausesTbody || !missing) return;
    missingClausesTbody.innerHTML = "";

    missing.forEach((item) => {
      const tr = document.createElement("tr");

      const isMissing = item.status === "MISSING";
      const isVague = item.status === "VAGUE";
      const statusPillClass = isMissing ? "pill-critical" : isVague ? "pill-high" : "pill-medium";
      const statusText = item.status || "MISSING";

      tr.innerHTML = `
        <td>
          <span class="pill-severity ${statusPillClass}">
            <span class="sev-dot"></span>
            ${statusText}
          </span>
        </td>
        <td>
          <div style="font-weight: 700; color: var(--text-primary); font-size: 13px;">${escapeHtml(item.title)}</div>
        </td>
        <td>
          <span style="font-weight: 600; font-size: 11px; text-transform: uppercase; color: ${item.risk_level === 'critical' ? '#DC2626' : '#D97706'};">
            ${escapeHtml(item.risk_level || "MEDIUM")}
          </span>
        </td>
        <td>
          <div style="font-size: 12.5px; color: var(--text-secondary); line-height: 1.4;">
            ${escapeHtml(item.why_it_matters)}
          </div>
        </td>
        <td>
          <button class="btn-pill-action btn-inspect-missing">
            See Clause ↗
          </button>
        </td>
      `;

      tr.querySelector(".btn-inspect-missing").addEventListener("click", () => {
        openMissingClauseModal(item);
      });

      missingClausesTbody.appendChild(tr);
    });

    const btnDownloadMissingClauses = document.getElementById("btn-download-missing-clauses");
    if (btnDownloadMissingClauses) {
      btnDownloadMissingClauses.onclick = () => {
        let text = `# Institutional Standard Protection Gap Analysis\n\n`;
        text += `Document: ${auditData?.document_name || "Contract Audit"}\n`;
        text += `Audit Date: ${new Date().toLocaleDateString()}\n\n`;
        missing.forEach((m) => {
          text += `### ${m.title} [${m.status || "MISSING"} - Risk: ${m.risk_level || "HIGH"}]\n`;
          text += `**Why It Matters:** ${m.why_it_matters}\n\n`;
          if (m.recommended_clause) {
            text += `**Recommended Baseline Clause:**\n> ${m.recommended_clause}\n\n`;
          }
          text += `---\n\n`;
        });
        const blob = new Blob([text], { type: "text/markdown" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `Protection_Gap_Analysis_${(auditData?.document_name || "contract").replace(/\s+/g, "_")}.md`;
        a.click();
        URL.revokeObjectURL(url);
        showToast("Downloaded Gap Analysis summary", "success");
      };
    }
  }

  // =========================================================================
  // 9. AI COURTROOM / DUAL-MODEL DEBATE ARENA (SUGGESTED TOPICS & LIVE DEBATE)
  // =========================================================================

  // Wire up the Rechecks depth buttons (1 to 4 rounds)
  recheckPillBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      recheckPillBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      selectedDebateRounds = parseInt(btn.getAttribute("data-rounds") || "2", 10);
      showToast(`Debate depth set to ${selectedDebateRounds} recheck${selectedDebateRounds > 1 ? "s" : ""}`, "info");
    });
  });

  // Wire up suggested topic debate buttons
  function initSuggestedTopics() {
    const topicCards = document.querySelectorAll(".suggested-topic-card");
    topicCards.forEach((card) => {
      const btn = card.querySelector(".btn-debate-topic");
      // Called again after each audit render; attach the listener only once
      if (!btn || btn.dataset.debateWired) return;
      btn.dataset.debateWired = "1";

      const title = card.querySelector(".topic-card-title")?.textContent?.trim() || "";
      const query = btn.getAttribute("data-query") || title;
      const cat = card.querySelector(".topic-category-tag")?.textContent?.trim() || "COMMERCIAL RISK";

      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        topicCards.forEach((c) => c.classList.remove("is-debating"));
        card.classList.add("is-debating");
        if (courtroomQueryInput) courtroomQueryInput.value = query;
        launchLiveDebate({ query, title, category: cat }, selectedDebateRounds);
      });
    });
  }

  function renderCourtroomArena(findings) {
    cachedDebateFindings = findings || [];
    initSuggestedTopics();
  }

  // Initialize suggested topic listeners immediately on page ready
  initSuggestedTopics();

  // Typewriter streaming helper with abort support
  function typeTextStream(targetElement, fullText, speed = 14, signal = null) {
    return new Promise(resolve => {
      targetElement.innerHTML = '<span class="typing-cursor"></span>';
      let index = 0;
      const timer = setInterval(() => {
        if (signal?.aborted) {
          clearInterval(timer);
          targetElement.textContent = fullText;
          resolve();
          return;
        }
        index++;
        targetElement.textContent = fullText.slice(0, index);
        const cur = document.createElement("span");
        cur.className = "typing-cursor";
        targetElement.appendChild(cur);

        if (index >= fullText.length) {
          clearInterval(timer);
          cur.remove();
          resolve();
        }
      }, speed);
    });
  }

  function sleepMs(ms, signal = null) {
    return new Promise(resolve => {
      const timer = setTimeout(resolve, ms);
      signal?.addEventListener("abort", () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
    });
  }

  const VERDICT_STYLES = {
    ACCEPTED: { cls: "verdict-accepted", label: "✓ Verdict: Accepted — finding verified" },
    CORRECTED: { cls: "verdict-modified", label: "✎ Verdict: Corrected — finding revised" },
    AMBIGUOUS: { cls: "verdict-modified", label: "? Verdict: Ambiguous — evidence unclear" },
    REJECTED: { cls: "verdict-unsupported", label: "✕ Verdict: Rejected — contradicted by the contract" },
    UNSUPPORTED: { cls: "verdict-unsupported", label: "✕ Verdict: Unsupported — not backed by the contract" },
    UNVERIFIED: { cls: "verdict-unsupported", label: "! Verdict: Unverified — verifier unavailable" },
  };

  // "local:qwen3.5:4b" -> "qwen3.5:4b (local)"; older saved reports name Gemini or OpenAI models
  function updateVerifierBadge(model) {
    const badge = document.getElementById("verifier-model-badge");
    if (badge && model && model !== "none" && model !== "grounding-check") badge.textContent = describeVerifier(model);
  }

  function describeVerifier(model) {
    if (!model || model === "none") return "Skeptic Verifier";
    if (model === "grounding-check") return "Automatic quote check";
    const sep = model.indexOf(":");
    if (sep === -1) return model;
    const provider = model.slice(0, sep);
    const name = model.slice(sep + 1);
    if (provider === "local") return `${name} (local)`;
    // Reports saved before the switch to local models
    if (provider === "openai") return `OpenAI ${name} (backup verifier)`;
    return name.toLowerCase().startsWith(provider) ? name : `Gemini ${name}`;
  }

  function auditorTurnText(finding, roundIndex) {
    if (!finding) {
      return roundIndex === 0
        ? "The Auditor found no clause in the contract that supports a finding for this question."
        : "The Auditor conceded: the finding cannot be supported by the contract text.";
    }
    return [finding.title ? `${finding.title}.` : "", finding.claim || "", finding.reasoning || ""]
      .filter(Boolean)
      .join(" ");
  }

  function skepticTurnText(verification) {
    if (!verification) return "No verification was returned.";
    const confidence = Math.round((verification.confidence || 0) * 100);
    const objections = (verification.contradictions || []).length
      ? ` Objections: ${verification.contradictions.join("; ")}`
      : "";
    return `${verification.verdict || "UNKNOWN"} (confidence ${confidence}%). ${verification.reasoning || ""}${objections}`;
  }

  function citationHtml(finding) {
    const items = (finding?.evidence || []).filter((e) => e.quote);
    return items
      .map((e) => `<strong>Verbatim text (${escapeHtml(e.chunk_id || "chunk")} • ${escapeHtml(citeWhere(e.page, e.section))}):</strong><br>"${escapeHtml(e.quote)}"`)
      .join("<br><br>");
  }

  // Run a real Auditor-vs-Skeptic debate on the backend, then play back what each model said
  async function launchLiveDebate(topic, rounds = 2) {
    if (!debateLiveArenaStage) return;

    if (liveDebateAbortCtrl) liveDebateAbortCtrl.abort();
    liveDebateAbortCtrl = new AbortController();
    const signal = liveDebateAbortCtrl.signal;

    debateLiveArenaStage.style.display = "block";
    debateLiveArenaStage.scrollIntoView({ behavior: "smooth", block: "nearest" });

    const categoryUpper = (topic.category || "CONTRACT RISK").toUpperCase();
    debateLiveArenaStage.innerHTML = `
      <div class="arena-active-card">
        <div class="arena-stage-header">
          <div class="arena-target-info">
            <span class="arena-target-subtag">LIVE ADVERSARIAL DEBATE • ${escapeHtml(categoryUpper)} • UP TO ${rounds} ROUND${rounds > 1 ? "S" : ""}</span>
            <h3 class="arena-target-title">${escapeHtml(topic.title || topic.query)}</h3>
          </div>
          <div class="arena-header-controls">
            <div class="live-speaker-status-pill speaking-openai" id="live-speaker-pill">
              <span class="live-pulse-dot"></span>
              <span id="live-speaker-text">Auditor and Skeptic are debating…</span>
            </div>
            <button class="btn-close-arena" id="btn-close-live-arena" title="Close Live Arena">✕</button>
          </div>
        </div>
        <div id="arena-debate-body">
          <div class="arena-rebuttal-box" style="display: flex;">
            <div style="font-size: 13.5px; color: var(--text-secondary); line-height: 1.5;">
              Retrieving clauses, drafting the Auditor's finding, checking every quote against the contract, and cross-examining it. This usually takes 5–30 seconds.
            </div>
          </div>
        </div>
      </div>
    `;

    document.getElementById("btn-close-live-arena")?.addEventListener("click", () => {
      if (liveDebateAbortCtrl) liveDebateAbortCtrl.abort();
      debateLiveArenaStage.style.display = "none";
      document.querySelectorAll(".suggested-topic-card").forEach(c => c.classList.remove("is-debating"));
    });

    let result;
    try {
      const res = await fetch("/api/debate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // Name the contract on screen: the server's search index may hold another visitor's
        body: JSON.stringify({ query: topic.query, max_rounds: rounds, document: auditData?.document_name || null }),
        signal,
      });
      result = await jobResult(res, { signal });
    } catch (err) {
      if (signal.aborted) return;
      const body = document.getElementById("arena-debate-body");
      const liveText = document.getElementById("live-speaker-text");
      if (liveText) liveText.textContent = "Debate failed";
      if (body) {
        body.innerHTML = `<div class="arena-rebuttal-box" style="display: flex;"><div style="font-size: 13.5px; line-height: 1.5;">The debate could not be run: ${escapeHtml(err.message)}</div></div>`;
      }
      return;
    }

    await playDebate(result, signal);
  }

  async function playDebate(result, signal) {
    const body = document.getElementById("arena-debate-body");
    const livePill = document.getElementById("live-speaker-pill");
    const liveText = document.getElementById("live-speaker-text");
    if (!body) return;

    const history = result.history || [];
    const finding = result.finding || {};
    const verdict = String(result.verdict || "UNSUPPORTED").toUpperCase();
    const style = VERDICT_STYLES[verdict] || VERDICT_STYLES.UNSUPPORTED;
    const balance = finding.clause_balance || {};
    const confidence = Math.round(((result.verification || {}).confidence || 0) * 100);
    const hasFinding = Boolean(finding.title || finding.claim);

    const roundsHtml = history.map((round, i) => `
      <div class="arena-clash-grid" style="margin-bottom: 14px;">
        <div class="arena-speaker-card openai-pillar" id="auditor-card-${i}">
          <div class="arena-speaker-header">
            <div class="speaker-avatar-wrap">
              <div class="speaker-avatar-box">AI</div>
              <div class="speaker-avatar-pulse"></div>
            </div>
            <div class="speaker-meta-wrap">
              <span class="speaker-name">${i === 0 ? "Lead Auditor" : `Auditor Revision (Round ${escapeHtml(String(round.round))})`}</span>
              <span class="speaker-role">Local model • RISK PROSECUTION</span>
            </div>
          </div>
          <div class="arena-speech-bubble" id="auditor-bubble-${i}"></div>
          <div class="arena-citation-box" id="auditor-cite-${i}" style="display: none;">${citationHtml(round.finding)}</div>
        </div>

        <div class="arena-vs-column">
          <div class="arena-vs-line"></div>
          <div class="arena-vs-badge">⚔️</div>
          <div class="arena-vs-line"></div>
        </div>

        <div class="arena-speaker-card gemini-pillar" id="skeptic-card-${i}">
          <div class="arena-speaker-header">
            <div class="speaker-avatar-wrap">
              <div class="speaker-avatar-box">SK</div>
              <div class="speaker-avatar-pulse"></div>
            </div>
            <div class="speaker-meta-wrap">
              <span class="speaker-name">Adversarial Skeptic</span>
              <span class="speaker-role">${escapeHtml(describeVerifier(round.verification?.verifier_model))} • CROSS-EXAMINATION</span>
            </div>
          </div>
          <div class="arena-speech-bubble" id="skeptic-bubble-${i}" style="color: var(--text-muted);">
            <span style="font-style: italic;">Waiting for the Auditor…</span>
          </div>
        </div>
      </div>
    `).join("");

    const redlineHtml = hasFinding && result.suggested_negotiation ? `
          <div class="redline-proposal-box">
            <div>
              <div style="font-size: 11px; font-weight: 700; color: #4F46E5; text-transform: uppercase; letter-spacing: 0.5px;">Recommended Redline Counter-Proposal:</div>
              <div class="redline-proposal-text" style="margin-top: 4px;">${escapeHtml(result.suggested_negotiation)}</div>
            </div>
            <button class="btn-dark" id="btn-arena-copy-redline" style="flex-shrink: 0; height: 34px; font-size: 12px;">
              Copy Counter-Proposal
            </button>
          </div>` : "";

    const noteStyle = "font-size: 12.5px; color: var(--text-secondary); line-height: 1.45; background: #FFFFFF; border: 1px solid var(--border-subtle); border-radius: var(--radius-sm); padding: 10px 12px;";

    body.innerHTML = roundsHtml + `
        <div class="arena-consensus-banner" id="arena-consensus-banner" style="display: none;">
          <div class="consensus-header-row">
            <div style="display: flex; align-items: center; gap: 12px; flex-wrap: wrap;">
              <span class="verdict-stamp-badge ${style.cls}">${escapeHtml(style.label)}</span>
              <span style="font-family: var(--font-mono); font-size: 12px; color: var(--text-secondary); font-weight: 600;">
                Skeptic confidence ${confidence}% • ${history.length} round${history.length === 1 ? "" : "s"} • ${escapeHtml(describeVerifier(result.verifier_model))}${(updateVerifierBadge(result.verifier_model), "")}
              </span>
            </div>
            ${hasFinding ? `
            <div class="consensus-metric-item">
              <span style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted); text-transform: uppercase;">Clause Balance:</span>
              <span style="font-size: 12px; font-weight: 700; color: ${balance.is_asymmetric ? "#DC2626" : "#059669"};">${balance.is_asymmetric ? "Asymmetric" : "Balanced"}</span>
            </div>` : ""}
          </div>
          ${balance.asymmetry_summary ? `<div style="${noteStyle}"><strong>Asymmetry Assessment:</strong> ${escapeHtml(balance.asymmetry_summary)}</div>` : ""}
          ${finding.plain_english ? `<div style="${noteStyle}"><strong>Plain English:</strong> ${escapeHtml(finding.plain_english)}</div>` : ""}
          ${redlineHtml}
          <div class="arena-actions-row">
            <button class="btn-outline-legal" id="btn-replay-debate" style="font-size: 12px; height: 32px;">
              ↺ Replay Debate
            </button>
          </div>
        </div>
    `;

    document.getElementById("btn-arena-copy-redline")?.addEventListener("click", (e) => {
      copyToClipboard(result.suggested_negotiation, e.currentTarget, "Counter-proposal copied!");
    });

    // Replay re-plays the same recorded debate without calling the models again
    document.getElementById("btn-replay-debate")?.addEventListener("click", () => {
      if (liveDebateAbortCtrl) liveDebateAbortCtrl.abort();
      liveDebateAbortCtrl = new AbortController();
      playDebate(result, liveDebateAbortCtrl.signal);
    });

    const setSpeaker = (kind, text) => {
      if (livePill) livePill.className = `live-speaker-status-pill speaking-${kind}`;
      if (liveText) liveText.textContent = text;
    };

    try {
      for (let i = 0; i < history.length; i++) {
        const round = history[i];
        const auditorCard = document.getElementById(`auditor-card-${i}`);
        const skepticCard = document.getElementById(`skeptic-card-${i}`);
        const auditorBubble = document.getElementById(`auditor-bubble-${i}`);
        const skepticBubble = document.getElementById(`skeptic-bubble-${i}`);
        const cite = document.getElementById(`auditor-cite-${i}`);

        setSpeaker("openai", i === 0 ? "Round 1: Auditor presents finding" : `Round ${round.round}: Auditor revises finding`);
        skepticCard?.classList.remove("active-speaker");
        auditorCard?.classList.add("active-speaker");
        if (auditorBubble) await typeTextStream(auditorBubble, auditorTurnText(round.finding, i), 11, signal);
        if (cite && cite.innerHTML.trim()) cite.style.display = "block";

        await sleepMs(500, signal);
        if (signal.aborted) return;

        setSpeaker("gemini", `Round ${round.round}: ${describeVerifier(round.verification?.verifier_model)} cross-examining`);
        auditorCard?.classList.remove("active-speaker");
        skepticCard?.classList.add("active-speaker");
        if (skepticBubble) {
          skepticBubble.style.color = "var(--text-primary)";
          await typeTextStream(skepticBubble, skepticTurnText(round.verification), 11, signal);
        }

        await sleepMs(500, signal);
        if (signal.aborted) return;
        skepticCard?.classList.remove("active-speaker");
      }

      setSpeaker("verdict", `Final verdict: ${verdict}`);
      const banner = document.getElementById("arena-consensus-banner");
      if (banner) banner.style.display = "flex";
    } catch (err) {
      console.warn("Live debate playback notice:", err);
    }
  }

  // Trigger live debate from query input or preset inquiry
  async function triggerLiveDebate(queryText) {
    if (!queryText || !queryText.trim()) return;
    const cleanQ = queryText.trim();

    // Reuse the title/category of a suggested topic if the query matches one
    let title = cleanQ;
    let category = "CUSTOM INQUIRY";
    const cards = document.querySelectorAll(".suggested-topic-card");
    cards.forEach(card => {
      const cardTitle = card.querySelector(".topic-card-title")?.textContent?.trim() || "";
      const cardQuery = card.querySelector(".btn-debate-topic")?.getAttribute("data-query") || "";
      if (cardTitle && (cardTitle.toLowerCase().includes(cleanQ.toLowerCase()) || cleanQ.toLowerCase().includes(cardTitle.toLowerCase()) || cardQuery.toLowerCase().includes(cleanQ.toLowerCase()))) {
        title = cardTitle;
        category = card.querySelector(".topic-category-tag")?.textContent?.trim() || "COMMERCIAL RISK";
        cards.forEach(c => c.classList.remove("is-debating"));
        card.classList.add("is-debating");
      }
    });

    if (btnRunCourtroomDebate) {
      btnRunCourtroomDebate.disabled = true;
      btnRunCourtroomDebate.innerHTML = '<span class="live-pulse-dot"></span> Debating...';
    }

    try {
      await launchLiveDebate({ query: cleanQ, title, category }, selectedDebateRounds);
    } finally {
      if (btnRunCourtroomDebate) {
        btnRunCourtroomDebate.disabled = false;
        btnRunCourtroomDebate.innerHTML = '<span class="btn-debate-icon">⚡</span> Run AI Debate';
      }
    }
  }

  btnRunCourtroomDebate?.addEventListener("click", () => {
    if (courtroomQueryInput) triggerLiveDebate(courtroomQueryInput.value);
  });

  courtroomQueryInput?.addEventListener("keypress", (e) => {
    if (e.key === "Enter") triggerLiveDebate(courtroomQueryInput.value);
  });

  // 10. Key Dates & Obligations Timeline (Integrated in Document Reader Sidebar)
  function renderTimeline(obligations) {
    const readerDeadlinesCount = document.getElementById("reader-deadlines-count");
    const rawItems = obligations?.timeline_items || obligations?.timeline || [];
    const items = rawItems.map((it) => ({
      party: it.party === "Either Party" ? "Mutual" : it.party,
      originalParty: it.party,
      kind: it.kind === "right" ? "right" : "duty",
      timeframe_label: it.timeframe_label || it.period_label || "Milestone",
      duty: it.duty || it.action || "Contract obligation",
      page: it.page || 1,
      section: it.section || "Clause",
      quote: it.quote || ""
    }));

    if (readerDeadlinesCount) readerDeadlinesCount.textContent = items.length;
    relabelPartyFilters();

    if (!timelineFullTree) return;
    timelineFullTree.innerHTML = "";

    const filtered = items.filter((item) => {
      if (activeTimelineParty === "all") return true;
      // Terms that bind both sides appear under either party's filter
      return item.party === activeTimelineParty || item.party === "Mutual";
    });

    if (filtered.length === 0) {
      timelineFullTree.innerHTML = `<div style="padding: 16px; color: var(--text-muted); font-size: 12.5px;">No obligations found for selected filter.</div>`;
      return;
    }

    filtered.forEach((item, idx) => {
      const node = document.createElement("div");
      node.className = "timeline-node";

      const isCustomer = item.party === "Customer";
      const isProvider = item.party === "Provider";
      const partyClass = isCustomer ? "party-customer" : isProvider ? "party-provider" : "party-mutual";
      const who = isCustomer || isProvider ? roleLabel(item.party) : item.party === "Mutual" ? "Both Parties" : "Contract";
      // "may" gives an option (a right); "shall" / "must" set a deadline to meet (a duty)
      const tagText = `${who} ${item.kind === "right" ? "Right" : "Duty"}`;

      node.innerHTML = `
        <div class="timeline-dot"></div>
        <div class="timeline-time-badge">${escapeHtml(item.timeframe_label || "Milestone")}</div>
        <div class="timeline-content-card" style="cursor: pointer;" title="${pagesAreReal() ? `Click to view Page ${item.page || 1} in Reader` : "Click to view in Reader"}">
          <div class="timeline-row-top">
            <span class="timeline-party-tag ${partyClass}">${tagText}</span>
            <span class="timeline-section-cite">${pagesAreReal() ? `p. ${item.page || 1} • ` : ""}${escapeHtml(item.section || "Clause")}</span>
          </div>
          <div class="timeline-duty">${escapeHtml(item.duty)}</div>
        </div>
      `;

      node.querySelector(".timeline-content-card")?.addEventListener("click", () => {
        currentDocPage = item.page || 1;
        renderContractPage(currentDocPage);
        showToast(`Jumped to Page ${currentDocPage} for ${item.timeframe_label || "milestone"}`, "info");
      });

      timelineFullTree.appendChild(node);
    });
  }

  document.querySelectorAll("#timeline-party-filter-group .filter-pill-btn, .filter-pill-btn[data-party]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#timeline-party-filter-group .filter-pill-btn, .filter-pill-btn[data-party]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeTimelineParty = btn.getAttribute("data-party");
      if (auditData) renderTimeline(auditData.obligations);
    });
  });

  function executionLabel(signatures) {
    const status = signatures?.overall_status;
    if (status === "FULLY_EXECUTED") return "Fully Executed";
    if (status === "PARTIALLY_EXECUTED") return "Partially Executed";
    if (status === "NOT_ASSESSED") return "Not Assessed (converted file)";
    return "Unexecuted Draft";
  }

  // 11. Signatures & Fee Schedule (Integrated in Overview & Reader Sidebar)
  function renderScanner(signatures, tables) {
    const readerTablesCount = document.getElementById("reader-tables-count");
    if (readerTablesCount) readerTablesCount.textContent = (tables || []).length;

    // Overview Card & Modal Update
    const cardSigStatusText = document.getElementById("card-sig-status-text");
    const sigModalHeadline = document.getElementById("sig-modal-headline");
    const sigModalSubnotes = document.getElementById("sig-modal-subnotes");
    const sigModalProvName = document.getElementById("sig-modal-prov-name");
    const sigModalCustName = document.getElementById("sig-modal-cust-name");

    if (signatures) {
      const isExecuted = signatures.overall_status === "FULLY_EXECUTED";
      const label = executionLabel(signatures);
      const sigPage = signatures.signature_page ? ` (Page ${signatures.signature_page})` : "";
      if (cardSigStatusText) {
        cardSigStatusText.textContent = `${isExecuted ? "✓" : (signatures.overall_status === "NOT_ASSESSED" ? "ℹ️" : "⚠️")} ${label}${sigPage}`;
      }
      if (sigModalHeadline) {
        sigModalHeadline.textContent = label.toUpperCase();
      }
      if (sigModalSubnotes && signatures.visual_notes) {
        sigModalSubnotes.textContent = signatures.visual_notes;
      }
      const partyStatus = (role) => {
        const party = (signatures.parties || []).find((p) => p.party_role === role);
        if (!party) return "Status: No signing block found";
        return `Status: ${party.signature_detected ? "Signed" : "Not signed"}`;
      };
      const sigModalProvStatus = document.getElementById("sig-modal-prov-status");
      const sigModalCustStatus = document.getElementById("sig-modal-cust-status");
      if (sigModalProvStatus) sigModalProvStatus.textContent = partyStatus("Provider");
      if (sigModalCustStatus) sigModalCustStatus.textContent = partyStatus("Customer");
      const sigModalRisk = document.getElementById("sig-modal-risk-note");
      if (sigModalRisk) sigModalRisk.style.display = (isExecuted || signatures.overall_status === "NOT_ASSESSED") ? "none" : "block";
      if (auditData?.parties) {
        if (sigModalProvName) sigModalProvName.textContent = auditData.parties.provider || "—";
        if (sigModalCustName) sigModalCustName.textContent = auditData.parties.customer || "—";
      }
      if (scannerSigStatus) {
        scannerSigStatus.textContent = label.toUpperCase();
        scannerSigStatus.className = `pill-severity ${isExecuted ? "pill-critical" : "pill-high"}`;
      }
    }

    if (tables && scannerTableTabs && scannerTableRender) {
      scannerTableTabs.innerHTML = "";
      tables.forEach((t, i) => {
        const btn = document.createElement("button");
        btn.className = `table-subtab-btn ${i === activeTableIndex ? "active" : ""}`;
        btn.textContent = pagesAreReal() && t.page_number ? `Table ${i + 1} (p. ${t.page_number})` : `Table ${i + 1}`;
        btn.addEventListener("click", () => {
          activeTableIndex = i;
          renderScanner(signatures, tables);
        });
        scannerTableTabs.appendChild(btn);
      });

      const activeTable = tables[activeTableIndex] || tables[0];
      if (activeTable) {
        const risks = (activeTable.risks || []).map((r) => `
          <div style="background: #FFFBEB; border: 1px solid #FDE68A; border-radius: 6px; padding: 10px; margin-top: 10px; font-size: 12.5px; line-height: 1.45;">
            <strong>${escapeHtml(r.risk_title)}:</strong> ${escapeHtml(r.observation)}
            <div style="margin-top: 4px;"><strong>Suggested fix:</strong> ${escapeHtml(r.recommendation)}</div>
          </div>
        `).join("");
        scannerTableRender.innerHTML = formatMarkdownTable(activeTable.markdown || "") + risks;
      } else {
        scannerTableRender.innerHTML = formatMarkdownTable("");
      }
    }
  }

  function formatMarkdownTable(md) {
    if (!md) return "<p>No tables detected in agreement text.</p>";
    const lines = md.trim().split("\n").filter((l) => l.trim().length > 0);
    if (lines.length < 2) return `<pre style="font-family: var(--font-mono); font-size: 12px;">${escapeHtml(md)}</pre>`;

    let html = `<div class="table-responsive"><table class="findings-table"><thead><tr>`;
    const headers = lines[0].split("|").map((c) => c.trim()).filter(Boolean);
    headers.forEach((h) => { html += `<th>${escapeHtml(h)}</th>`; });
    html += `</tr></thead><tbody>`;

    for (let i = 2; i < lines.length; i++) {
      const cells = lines[i].split("|").map((c) => c.trim()).filter(Boolean);
      if (cells.length > 0) {
        html += `<tr>`;
        cells.forEach((c) => { html += `<td>${escapeHtml(c)}</td>`; });
        html += `</tr>`;
      }
    }
    html += `</tbody></table></div>`;
    return html;
  }

  // =========================================================================
  // 12. INTERACTIVE KNOWLEDGE GRAPH ENGINE
  // =========================================================================
  const KnowledgeGraphEngine = {
    canvas: null,
    ctx: null,
    viewportBox: null,
    nodes: [],
    edges: [],
    filter: "all",
    zoom: 1.0,
    panX: 0,
    panY: 0,
    isDragging: false,
    dragNode: null,
    isPanning: false,
    panStart: { x: 0, y: 0 },
    hoveredNode: null,
    selectedNode: null,
    animId: null,
    isSimulating: false,
    hasInitialized: false,
    width: 800,
    height: 540,

    init(canvasEl, viewportEl) {
      if (!canvasEl) return;
      this.canvas = canvasEl;
      this.ctx = canvasEl.getContext("2d");
      this.viewportBox = viewportEl || canvasEl.parentElement;

      this.setupCanvasDPI();
      this.bindEvents();
      this.hasInitialized = true;
    },

    setupCanvasDPI() {
      if (!this.canvas || !this.viewportBox) return;
      const rect = this.viewportBox.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;

      const width = Math.max(rect.width || 800, 400);
      const height = Math.max(rect.height || 540, 360);

      this.canvas.width = width * dpr;
      this.canvas.height = height * dpr;
      this.canvas.style.width = `${width}px`;
      this.canvas.style.height = `${height}px`;

      if (this.ctx.resetTransform) {
        this.ctx.resetTransform();
      }
      this.ctx.scale(dpr, dpr);
      this.width = width;
      this.height = height;
    },

    loadData(rawGraphData, contractData) {
      this.setupCanvasDPI();
      const parsed = this.parseGraphData(rawGraphData, contractData);
      this.nodes = parsed.nodes;
      this.edges = parsed.edges;

      const cx = this.width / 2;
      const cy = this.height / 2;

      this.nodes.forEach((n, i) => {
        let baseRadius = 140;
        let angle = (i / Math.max(this.nodes.length, 1)) * Math.PI * 2;

        if (n.type === "party") {
          baseRadius = 180;
        } else if (n.type === "risk") {
          baseRadius = 110;
        } else if (n.type === "clause") {
          baseRadius = 145;
        } else if (n.type === "asset") {
          baseRadius = 85;
        }

        n.x = cx + Math.cos(angle) * baseRadius + (Math.random() - 0.5) * 40;
        n.y = cy + Math.sin(angle) * baseRadius + (Math.random() - 0.5) * 40;
        n.vx = 0;
        n.vy = 0;
      });

      this.updateStatsLabel();
      this.panX = 0;
      this.panY = 0;
      this.zoom = 1.0;
      this.startSimulation();
    },

    parseGraphData(rawGraph, contractData) {
      let rawNodes = rawGraph?.nodes || [];
      let rawLinks = rawGraph?.links || [];

      // Filter out raw evidence chunks to keep graph high-level & clean
      const filteredRawNodes = rawNodes.filter((n) => n.node_type !== "evidence");

      let nodes = [];
      let edges = [];

      if (filteredRawNodes.length > 0) {
        const nodeMap = new Map();
        filteredRawNodes.forEach((rn) => {
          let type = "clause";
          let color = "#4F46E5";
          let radius = 16;
          let badgeText = "CLAUSE";

          if (rn.node_type === "party") {
            type = "party";
            color = "#059669";
            radius = 22;
            badgeText = "PARTY";
          } else if (rn.node_type === "risk_finding" || rn.node_type === "risk") {
            type = "risk";
            color = "#DC2626";
            radius = 18;
            badgeText = "RISK FINDING";
          } else if (rn.node_type === "missing_safeguard") {
            type = "risk";
            color = "#D97706";
            radius = 16;
            badgeText = "MISSING SAFEGUARD";
          } else if (rn.node_type === "asset" || rn.node_type === "contract") {
            type = "asset";
            color = rn.node_type === "contract" ? "#4F46E5" : "#0284C7";
            radius = rn.node_type === "contract" ? 20 : 16;
            badgeText = rn.node_type === "contract" ? "CONTRACT" : "GOVERNED ASSET";
          } else if (rn.node_type === "term_metric" || rn.node_type === "concept" || rn.node_type === "obligation") {
            type = "asset";
            color = "#0891B2";
            radius = 14;
            badgeText = "TERM / OBLIGATION";
          }

          const node = {
            id: rn.id,
            label: rn.label || rn.id,
            type,
            color,
            radius,
            badgeText,
            properties: rn.properties || {},
            connectedNodeIds: new Set()
          };
          nodes.push(node);
          nodeMap.set(node.id, node);
        });

        rawLinks.forEach((rl) => {
          const src = nodeMap.get(rl.source);
          const tgt = nodeMap.get(rl.target);
          if (src && tgt && src.id !== tgt.id) {
            src.connectedNodeIds.add(tgt.id);
            tgt.connectedNodeIds.add(src.id);
            edges.push({
              source: src,
              target: tgt,
              label: (rl.relationship || "").replace(/_/g, " ").toLowerCase(),
              rawRel: rl.relationship,
              quote: rl.quote || "",
              page: rl.page_number
            });
          }
        });
      }

      return { nodes, edges };
    },

    startSimulation() {
      if (this.isSimulating) return;
      this.isSimulating = true;
      let iterations = 0;

      const step = () => {
        if (!this.isSimulating) return;
        iterations++;

        const totalEnergy = this.updatePhysics();
        this.render();

        if (totalEnergy < 0.04 && !this.isDragging && iterations > 40) {
          this.isSimulating = false;
          this.render();
          return;
        }

        this.animId = requestAnimationFrame(step);
      };

      this.animId = requestAnimationFrame(step);
    },

    updatePhysics() {
      const cx = this.width / 2;
      const cy = this.height / 2;
      let totalEnergy = 0;

      // 1. Repulsion between all node pairs
      const kRepulsion = 4200;
      for (let i = 0; i < this.nodes.length; i++) {
        const n1 = this.nodes[i];
        for (let j = i + 1; j < this.nodes.length; j++) {
          const n2 = this.nodes[j];
          const dx = n2.x - n1.x;
          const dy = n2.y - n1.y;
          const distSq = dx * dx + dy * dy + 1;
          const dist = Math.sqrt(distSq);

          if (dist < 320) {
            const force = kRepulsion / distSq;
            const fx = (dx / dist) * force;
            const fy = (dy / dist) * force;

            if (n1 !== this.dragNode) { n1.vx -= fx; n1.vy -= fy; }
            if (n2 !== this.dragNode) { n2.vx += fx; n2.vy += fy; }
          }
        }
      }

      // 2. Spring attraction along edges
      const kSpring = 0.028;
      const defaultLength = 130;
      this.edges.forEach((edge) => {
        const s = edge.source;
        const t = edge.target;
        const dx = t.x - s.x;
        const dy = t.y - s.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        const disp = dist - defaultLength;
        const force = disp * kSpring;

        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;

        if (s !== this.dragNode) { s.vx += fx; s.vy += fy; }
        if (t !== this.dragNode) { t.vx -= fx; t.vy -= fy; }
      });

      // 3. Center gravity & integrate velocity
      const kGravity = 0.0035;
      const maxSpeed = 7.0;

      this.nodes.forEach((n) => {
        if (n === this.dragNode) {
          n.vx = 0;
          n.vy = 0;
          return;
        }

        n.vx += (cx - n.x) * kGravity;
        n.vy += (cy - n.y) * kGravity;

        n.vx *= 0.82;
        n.vy *= 0.82;

        const speed = Math.sqrt(n.vx * n.vx + n.vy * n.vy);
        if (speed > maxSpeed) {
          n.vx = (n.vx / speed) * maxSpeed;
          n.vy = (n.vy / speed) * maxSpeed;
        }

        n.x += n.vx;
        n.y += n.vy;

        totalEnergy += speed;
      });

      return totalEnergy;
    },

    render() {
      if (!this.ctx) return;
      const ctx = this.ctx;
      const w = this.width;
      const h = this.height;

      ctx.clearRect(0, 0, w, h);
      this.drawBackgroundGrid(ctx, w, h);

      if (this.nodes.length === 0) {
        ctx.save();
        ctx.fillStyle = "#64748B";
        ctx.font = "14px Inter, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("No relationship entities to display. Upload a contract to view dynamic relationship map.", w / 2, h / 2);
        ctx.restore();
        return;
      }

      ctx.save();
      ctx.translate(this.panX, this.panY);
      ctx.scale(this.zoom, this.zoom);

      this.edges.forEach((edge) => {
        this.drawEdge(ctx, edge);
      });

      this.nodes.forEach((node) => {
        this.drawNode(ctx, node);
      });

      ctx.restore();
    },

    drawBackgroundGrid(ctx, w, h) {
      const dotSpacing = 28;
      const dotRadius = 1;
      ctx.fillStyle = "#E2E8F0";

      const startX = (this.panX % (dotSpacing * this.zoom));
      const startY = (this.panY % (dotSpacing * this.zoom));
      const step = dotSpacing * this.zoom;

      for (let x = startX; x < w; x += step) {
        for (let y = startY; y < h; y += step) {
          ctx.beginPath();
          ctx.arc(x, y, dotRadius, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    },

    drawEdge(ctx, edge) {
      const s = edge.source;
      const t = edge.target;

      const isMatchingFilter = this.isNodeMatchingFilter(s) && this.isNodeMatchingFilter(t);
      const isHovered = this.hoveredNode && (s === this.hoveredNode || t === this.hoveredNode);
      const isDimmed = !isMatchingFilter || (this.hoveredNode && !isHovered);

      ctx.save();
      ctx.globalAlpha = isDimmed ? 0.15 : (isHovered ? 1.0 : 0.65);

      ctx.beginPath();
      ctx.moveTo(s.x, s.y);
      ctx.lineTo(t.x, t.y);
      ctx.strokeStyle = isHovered ? "#4F46E5" : "#94A3B8";
      ctx.lineWidth = isHovered ? 2.5 : 1.5;
      ctx.stroke();

      const angle = Math.atan2(t.y - s.y, t.x - s.x);
      const arrowDist = t.radius + 7;
      const ax = t.x - Math.cos(angle) * arrowDist;
      const ay = t.y - Math.sin(angle) * arrowDist;
      const headlen = 7;

      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - headlen * Math.cos(angle - Math.PI / 7), ay - headlen * Math.sin(angle - Math.PI / 7));
      ctx.lineTo(ax - headlen * Math.cos(angle + Math.PI / 7), ay - headlen * Math.sin(angle + Math.PI / 7));
      ctx.closePath();
      ctx.fillStyle = isHovered ? "#4F46E5" : "#94A3B8";
      ctx.fill();

      if (edge.label && this.zoom >= 0.65) {
        const midX = (s.x + t.x) / 2;
        const midY = (s.y + t.y) / 2;

        ctx.font = "500 9.5px 'JetBrains Mono', monospace";
        const labelText = edge.label;
        const textMetrics = ctx.measureText(labelText);
        const paddingX = 6;
        const pillW = textMetrics.width + paddingX * 2;
        const pillH = 15;

        ctx.fillStyle = isHovered ? "#EEF2FF" : "#FFFFFF";
        ctx.strokeStyle = isHovered ? "#818CF8" : "#E2E8F0";
        ctx.lineWidth = 1;

        ctx.beginPath();
        if (ctx.roundRect) {
          ctx.roundRect(midX - pillW / 2, midY - pillH / 2, pillW, pillH, 4);
        } else {
          ctx.rect(midX - pillW / 2, midY - pillH / 2, pillW, pillH);
        }
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = isHovered ? "#3730A3" : "#475569";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(labelText, midX, midY);
      }

      ctx.restore();
    },

    drawNode(ctx, node) {
      const isMatching = this.isNodeMatchingFilter(node);
      const isHovered = this.hoveredNode === node;
      const isSelected = this.selectedNode === node;
      const isNeighborOfHovered = this.hoveredNode && this.hoveredNode.connectedNodeIds.has(node.id);
      const isDimmed = !isMatching || (this.hoveredNode && !isHovered && !isNeighborOfHovered);

      ctx.save();
      ctx.globalAlpha = isDimmed ? 0.2 : 1.0;

      if (isHovered || isSelected) {
        ctx.beginPath();
        ctx.arc(node.x, node.y, node.radius + 9, 0, Math.PI * 2);
        ctx.fillStyle = `${node.color}25`;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(node.x, node.y, node.radius + 5, 0, Math.PI * 2);
        ctx.strokeStyle = node.color;
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      ctx.beginPath();
      ctx.arc(node.x, node.y, node.radius, 0, Math.PI * 2);
      ctx.fillStyle = node.color;
      ctx.fill();
      ctx.strokeStyle = "#FFFFFF";
      ctx.lineWidth = 2.5;
      ctx.stroke();

      ctx.font = "600 11.5px 'Plus Jakarta Sans', sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";

      const textY = node.y + node.radius + 6;
      const labelText = node.label.length > 24 ? node.label.substring(0, 22) + "…" : node.label;
      const textMetrics = ctx.measureText(labelText);
      const pillW = textMetrics.width + 10;
      const pillH = 17;

      ctx.fillStyle = "rgba(255, 255, 255, 0.94)";
      ctx.strokeStyle = "rgba(226, 232, 240, 0.85)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      if (ctx.roundRect) {
        ctx.roundRect(node.x - pillW / 2, textY - 2, pillW, pillH, 4);
      } else {
        ctx.rect(node.x - pillW / 2, textY - 2, pillW, pillH);
      }
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = "#0F172A";
      ctx.fillText(labelText, node.x, textY);

      ctx.restore();
    },

    isNodeMatchingFilter(node) {
      if (this.filter === "all") return true;
      if (this.filter === "party") return node.type === "party";
      if (this.filter === "risk") return node.type === "risk";
      if (this.filter === "clause") return node.type === "clause";
      if (this.filter === "asset") return node.type === "asset";
      return true;
    },

    bindEvents() {
      const canvas = this.canvas;
      if (!canvas) return;

      canvas.addEventListener("wheel", (e) => {
        e.preventDefault();
        const rect = canvas.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const mouseY = e.clientY - rect.top;

        const zoomFactor = e.deltaY < 0 ? 1.12 : 0.88;
        const newZoom = Math.min(Math.max(this.zoom * zoomFactor, 0.35), 2.5);

        this.panX = mouseX - (mouseX - this.panX) * (newZoom / this.zoom);
        this.panY = mouseY - (mouseY - this.panY) * (newZoom / this.zoom);
        this.zoom = newZoom;

        this.startSimulation();
      }, { passive: false });

      canvas.addEventListener("mousedown", (e) => {
        const rect = canvas.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const mouseY = e.clientY - rect.top;
        const worldX = (mouseX - this.panX) / this.zoom;
        const worldY = (mouseY - this.panY) / this.zoom;

        const hitNode = this.hitTestNode(worldX, worldY);

        if (hitNode) {
          this.isDragging = true;
          this.dragNode = hitNode;
          this.selectedNode = hitNode;
          this.showNodeInspector(hitNode);
          canvas.style.cursor = "grabbing";
          this.startSimulation();
        } else {
          this.isPanning = true;
          this.panStart = { x: mouseX - this.panX, y: mouseY - this.panY };
          canvas.style.cursor = "grabbing";
        }
      });

      window.addEventListener("mousemove", (e) => {
        if (!this.canvas) return;
        const rect = this.canvas.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const mouseY = e.clientY - rect.top;

        if (this.isDragging && this.dragNode) {
          this.dragNode.x = (mouseX - this.panX) / this.zoom;
          this.dragNode.y = (mouseY - this.panY) / this.zoom;
          this.dragNode.vx = 0;
          this.dragNode.vy = 0;
          this.startSimulation();
        } else if (this.isPanning) {
          this.panX = mouseX - this.panStart.x;
          this.panY = mouseY - this.panStart.y;
          this.render();
        } else {
          const worldX = (mouseX - this.panX) / this.zoom;
          const worldY = (mouseY - this.panY) / this.zoom;
          const hitNode = this.hitTestNode(worldX, worldY);

          if (hitNode !== this.hoveredNode) {
            this.hoveredNode = hitNode;
            this.canvas.style.cursor = hitNode ? "pointer" : "grab";
            this.render();
          }
        }
      });

      window.addEventListener("mouseup", () => {
        if (this.isDragging) {
          this.isDragging = false;
          this.dragNode = null;
          if (this.canvas) this.canvas.style.cursor = "grab";
          this.startSimulation();
        }
        if (this.isPanning) {
          this.isPanning = false;
          if (this.canvas) this.canvas.style.cursor = "grab";
          this.render();
        }
      });

      window.addEventListener("resize", () => {
        this.setupCanvasDPI();
        this.render();
      });
    },

    hitTestNode(worldX, worldY) {
      for (let i = this.nodes.length - 1; i >= 0; i--) {
        const n = this.nodes[i];
        const dx = worldX - n.x;
        const dy = worldY - n.y;
        if (dx * dx + dy * dy <= (n.radius + 8) * (n.radius + 8)) {
          return n;
        }
      }
      return null;
    },

    zoomBy(factor) {
      const cx = this.width / 2;
      const cy = this.height / 2;
      const newZoom = Math.min(Math.max(this.zoom * factor, 0.35), 2.5);
      this.panX = cx - (cx - this.panX) * (newZoom / this.zoom);
      this.panY = cy - (cy - this.panY) * (newZoom / this.zoom);
      this.zoom = newZoom;
      this.startSimulation();
    },

    fitView() {
      if (!this.nodes.length) return;
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      this.nodes.forEach((n) => {
        minX = Math.min(minX, n.x - n.radius);
        maxX = Math.max(maxX, n.x + n.radius);
        minY = Math.min(minY, n.y - n.radius);
        maxY = Math.max(maxY, n.y + n.radius);
      });

      const padding = 70;
      const graphW = (maxX - minX) || 200;
      const graphH = (maxY - minY) || 200;

      const scaleX = (this.width - padding * 2) / graphW;
      const scaleY = (this.height - padding * 2) / graphH;
      this.zoom = Math.min(Math.max(Math.min(scaleX, scaleY), 0.5), 1.4);

      const midX = (minX + maxX) / 2;
      const midY = (minY + maxY) / 2;
      this.panX = (this.width / 2) - midX * this.zoom;
      this.panY = (this.height / 2) - midY * this.zoom;

      this.startSimulation();
    },

    setFilter(filterType) {
      this.filter = filterType;
      this.startSimulation();
    },

    showNodeInspector(node) {
      const drawer = document.getElementById("graph-node-inspector");
      const badge = document.getElementById("inspector-node-type");
      const title = document.getElementById("inspector-node-title");
      const desc = document.getElementById("inspector-node-desc");
      const rels = document.getElementById("inspector-node-relations");
      const actionBtn = document.getElementById("btn-inspector-action");

      if (!drawer) return;
      drawer.style.display = "block";

      if (badge) {
        badge.textContent = node.badgeText || "ENTITY";
        badge.style.background = node.color;
        badge.style.color = "#FFFFFF";
      }

      if (title) title.textContent = node.label;

      if (desc) {
        const p = node.properties || {};
        let d = p.quote ? `"${p.quote}"` : (p.description || p.role || "Governed contract element.");
        if (p.section) d = `[${p.section}] ${d}`;
        if (p.page_number && pagesAreReal()) d += ` (Page ${p.page_number})`;
        desc.textContent = d;
      }

      if (rels) {
        const connectedEdges = this.edges.filter((e) => e.source === node || e.target === node);
        if (connectedEdges.length === 0) {
          rels.innerHTML = `<span style="color: var(--text-muted);">No direct contractual links found.</span>`;
        } else {
          rels.innerHTML = connectedEdges.slice(0, 4).map((e) => {
            const isOutgoing = e.source === node;
            const other = isOutgoing ? e.target : e.source;
            const prefix = isOutgoing ? "→" : "←";
            return `
              <div class="relation-item">
                <span style="font-family: var(--font-mono); font-size: 10px; color: #4F46E5; font-weight: 700;">${prefix} ${escapeHtml(e.label || "relates to")}</span>
                <span style="color: var(--text-primary); font-weight: 600;">${escapeHtml(other.label)}</span>
              </div>
            `;
          }).join("");
        }
      }

      if (actionBtn) {
        if (node.type === "risk") {
          actionBtn.textContent = "View in Risk Audit →";
          actionBtn.onclick = () => switchScreen("screen-findings", "tab-findings");
        } else if (node.type === "clause") {
          actionBtn.textContent = "Open in Document Reader →";
          actionBtn.onclick = () => switchScreen("screen-contract", "tab-contract");
        } else if (node.type === "party") {
          actionBtn.textContent = "Filter Timeline by Party →";
          actionBtn.onclick = () => {
            switchScreen("screen-timeline", "tab-timeline");
            const provName = (auditData?.parties?.provider || "").toLowerCase();
            const isProv = provName ? node.label.toLowerCase().includes(provName) : (node.properties?.role?.toLowerCase()?.includes("provider") || false);
            filterTimelineByParty(isProv ? "provider" : "customer");
          };
        } else {
          actionBtn.textContent = "View Document Context →";
          actionBtn.onclick = () => switchScreen("screen-contract", "tab-contract");
        }
      }
    },

    updateStatsLabel() {
      const stats = document.getElementById("graph-stats-label");
      if (stats) {
        stats.textContent = `${this.nodes.length} Entities • ${this.edges.length} Relationships • Drag or scroll to explore`;
      }
    }
  };

  function drawKnowledgeGraph(graph) {
    if (!knowledgeGraphCanvas) return;
    if (!KnowledgeGraphEngine.hasInitialized) {
      KnowledgeGraphEngine.init(knowledgeGraphCanvas, graphViewportBox);
    }
    KnowledgeGraphEngine.loadData(graph, auditData);
  }

  // Wire up Knowledge Graph Canvas Controls
  btnGraphZoomIn?.addEventListener("click", () => KnowledgeGraphEngine.zoomBy(1.25));
  btnGraphZoomOut?.addEventListener("click", () => KnowledgeGraphEngine.zoomBy(0.8));
  btnGraphFit?.addEventListener("click", () => KnowledgeGraphEngine.fitView());
  btnResetGraphCanvas?.addEventListener("click", () => {
    if (auditData) KnowledgeGraphEngine.loadData(auditData.graph, auditData);
  });
  btnCloseInspector?.addEventListener("click", () => {
    if (graphNodeInspector) graphNodeInspector.style.display = "none";
    KnowledgeGraphEngine.selectedNode = null;
    KnowledgeGraphEngine.render();
  });
  graphChipFilterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      graphChipFilterBtns.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const f = btn.getAttribute("data-graph-filter") || "all";
      KnowledgeGraphEngine.setFilter(f);
    });
  });

  // 13. Pipeline Stats
  function renderPipelineStats(data) {
    if (pipeValChunks) {
      const count = data.num_sections || (data.findings ? data.findings.length : 0);
      pipeValChunks.textContent = `${count} Chunks`;
    }
  }

  // 14. Executive Report Render
  function renderExecutiveReport(data) {
    if (!executiveMemoRendered) return;

    const cust = data.parties?.customer || "First Party";
    const prov = data.parties?.provider || "Counterparty";
    const score = typeof data.health?.health_score === "number" ? Math.round(data.health.health_score) : "—";
    const dbCount = (data.health?.deal_breakers || []).length;
    const woCount = (data.health?.watch_out || []).length;
    const baseline = data.missing_clauses || [];
    const missingGaps = baseline.filter((m) => m.status === "MISSING");
    const vagueGaps = baseline.filter((m) => m.status === "VAGUE");
    const gapList = [...missingGaps, ...vagueGaps];
    const oneSided = data.clause_balance || [];

    const memoMetaLine = document.getElementById("memo-meta-line");
    if (memoMetaLine) {
      memoMetaLine.textContent = `Prepared for Executive Review • ${cust !== "First Party" ? cust : (data.display_name || data.document_name || "Contract Audit")}`;
    }

    const html = `
      <h2>1. Executive Summary & Verdict</h2>
      <p>This audit evaluates the commercial contract <strong>${escapeHtml(data.display_name || data.document_name || "Commercial Agreement")}</strong> between <strong>${escapeHtml(cust)}</strong> and <strong>${escapeHtml(prov)}</strong>. Execution status: <strong>${escapeHtml(executionLabel(data.signature_status))}</strong>.</p>
      <blockquote>
        <strong>Final Contract Safety Score: ${score}/100</strong> — ${escapeHtml(data.health?.rating || "Unrated")}. Detected ${dbCount} deal-breaker terms and ${woCount} watch-out warning items to resolve.
      </blockquote>
      ${(data.health?.warnings || []).map((w) => `<p style="color:#B45309;"><strong>⚠️ ${escapeHtml(w)}</strong></p>`).join("")}

      <h2>2. Key Deal-Breakers Requiring Revision</h2>
      ${(data.health?.deal_breakers || []).map((db, i) => `
        <div style="margin-bottom: 16px;">
          <h3>${i + 1}. ${escapeHtml(db.title || db.claim)}</h3>
          <p><strong>Plain English:</strong> ${escapeHtml(db.plain_english || db.claim)}</p>
          <p><strong>Contract Evidence:</strong> <em>"${escapeHtml(db.evidence?.[0]?.quote || "")}"</em></p>
          <div style="background: #F8FAFC; border: 1px solid #E2E8F0; padding: 10px; border-radius: 6px; margin-top: 6px;">
            <strong>Proposed Counter-Proposal:</strong> ${escapeHtml(db.suggested_negotiation || db.recommendation || "")}
          </div>
        </div>
      `).join("")}

      <h2>3. Protective Baseline Gap Analysis</h2>
      <p>The contract was scanned against ${baseline.length} standard protections for a ${escapeHtml((data.contract_profile?.contract_type_label || "commercial agreement").toLowerCase())}: ${baseline.filter((m) => m.status === "PRESENT").length} present, ${vagueGaps.length} vague and ${missingGaps.length} missing.</p>
      ${gapList.length ? `<ul>${gapList.map((m) => `<li><strong>${escapeHtml(m.status)}:</strong> ${escapeHtml(m.title)}</li>`).join("")}</ul>` : ""}
      ${oneSided.length ? `<p>One-sided terms were identified in: ${oneSided.map((c) => escapeHtml(c.title)).join("; ")}.</p>` : ""}
    `;

    executiveMemoRendered.innerHTML = html;
  }

  btnCopyMemoText?.addEventListener("click", () => {
    if (executiveMemoRendered) {
      copyToClipboard(executiveMemoRendered.innerText, btnCopyMemoText, "Audit Memo text copied!");
    }
  });

  btnDownloadMemoFile?.addEventListener("click", () => {
    if (!auditData?.document_name) {
      showToast("No audit memo available to download", "error");
      return;
    }
    window.open(`/api/download/memo?document=${encodeURIComponent(auditData.document_name)}`, "_blank");
  });

  btnBannerViewOriginal?.addEventListener("click", () => {
    switchScreen("screen-contract", "tab-contract");
  });

  // Export Findings as structured JSON file
  btnExportFindingsJson?.addEventListener("click", () => {
    if (!auditData) {
      showToast("No audit findings available to export", "error");
      return;
    }
    const exportTitle = auditData.display_name || auditData.document_name || "Contract Audit";
    const exportPayload = {
      contract_title: exportTitle,
      audit_date: new Date().toISOString(),
      safety_score: auditData.health?.health_score ?? null,
      findings_breakdown: {
        deal_breakers: auditData.health?.deal_breakers_count ?? 0,
        watch_out: auditData.health?.watch_out_count ?? 0,
        protections: auditData.health?.protections_count ?? 0,
        missing_protections: auditData.health?.missing_protections_count ?? 0
      },
      findings: auditData.findings || []
    };
    const blob = new Blob([JSON.stringify(exportPayload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `contract_findings_${exportTitle.toLowerCase().replace(/[^a-z0-9]+/g, "_")}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast("Findings exported as JSON", "success");
  });

  // Copy All Proposed Counter-Proposals to Clipboard
  btnCopyAllRedlines?.addEventListener("click", () => {
    if (!auditData || !auditData.findings || auditData.findings.length === 0) {
      showToast("No counter-proposals available to copy", "error");
      return;
    }
    const redlines = auditData.findings
      .filter((f) => f.suggested_negotiation || f.recommendation)
      .map(
        (f, i) =>
          `### ${i + 1}. ${f.title || f.claim} (${f.clause_reference || "General Provision"})\n- Issue: ${f.why_flagged || f.plain_english || ""}\n- Proposed Counter-Proposal / Redline: ${f.suggested_negotiation || f.recommendation}`
      )
      .join("\n\n");

    copyToClipboard(redlines, btnCopyAllRedlines, "All Counter-Proposals copied!");
    showToast("Counter-proposals copied to clipboard", "success");
  });

  // =========================================================================
  // MODALS & TRACE CONTROLLERS
  // =========================================================================
  function openEvidenceTraceModal(finding, clauseStr, pageStr) {
    if (!modalEvidenceTrace) return;

    if (modalTraceTitle) modalTraceTitle.textContent = finding.title || finding.claim;
    if (modalTraceClause) modalTraceClause.textContent = clauseStr || clauseRef(finding);
    if (modalTraceSeverity) {
      const { cls, label } = severityPill(finding);
      modalTraceSeverity.className = `pill-severity ${cls}`;
      modalTraceSeverity.textContent = label.toUpperCase();
    }
    if (modalTraceVerified) modalTraceVerified.textContent = `✓ ${verificationLabel(finding)}`;
    if (modalTracePlain) modalTracePlain.textContent = finding.plain_english || finding.claim || "";
    if (modalTraceWhy) modalTraceWhy.textContent = finding.why_flagged || "This provision creates significant legal or financial exposure.";

    const ev = finding.evidence?.[0] || {};
    if (modalTraceQuote) modalTraceQuote.textContent = `"${ev.quote || finding.claim || ""}"`;

    const remedy = finding.suggested_negotiation || finding.recommendation || "Align with mutual commercial standard.";
    if (modalTraceRemedy) modalTraceRemedy.textContent = remedy;

    if (traceStep1Desc) {
      const pageLabel = pagesAreReal()
        ? (ev.page ? `Page ${ev.page}` : (pageStr ? `Page ${pageStr}` : "Document Clause"))
        : citeWhere(ev.page, ev.section);
      traceStep1Desc.textContent = `Extracted from document coordinates (${pageLabel}, Chunk ${ev.chunk_id || "indexed"}).`;
    }

    btnCopyModalTraceRemedy.onclick = () => {
      copyToClipboard(remedy, btnCopyModalTraceRemedy, "Redline copied to clipboard!");
    };

    modalEvidenceTrace.showModal();
  }

  [btnCloseTraceModal, btnCloseTraceFooter].forEach((btn) => {
    btn?.addEventListener("click", () => modalEvidenceTrace?.close());
  });

  // Quick Search Palette (⌘K)
  function openQuickSearch() {
    if (!modalQuickSearch) return;
    modalQuickSearch.showModal();
    if (paletteSearchInput) {
      paletteSearchInput.value = "";
      paletteSearchInput.focus();
      renderPaletteResults("");
    }
  }

  function renderPaletteResults(query) {
    if (!paletteResultsList) return;
    paletteResultsList.innerHTML = "";

    const items = [
      { title: "Overview (Dashboard & Executive KPIs)", action: () => switchScreen("screen-overview", "tab-overview") },
      {
        title: "Risk Findings & Counter-Proposals",
        action: () => {
          activeFindingsFilter = "all";
          updateFindingsFilterPills();
          renderFindingsScreen();
          switchScreen("screen-findings", "tab-findings");
        }
      },
      {
        title: "Deal-Breaker Risks (High Exposure)",
        action: () => {
          activeFindingsFilter = "deal_breaker";
          updateFindingsFilterPills();
          renderFindingsScreen();
          switchScreen("screen-findings", "tab-findings");
        }
      },
      {
        title: "Watch-Out Terms (Close Attention)",
        action: () => {
          activeFindingsFilter = "watch_out";
          updateFindingsFilterPills();
          renderFindingsScreen();
          switchScreen("screen-findings", "tab-findings");
        }
      },
      { title: "Contract Document Reader (Full Text)", action: () => switchScreen("screen-contract", "tab-contract") },
      { title: "AI Debate & Verification Arena (Dual-Model Cross-Examination)", action: () => switchScreen("screen-courtroom", "tab-courtroom") },
      { title: "Contract Relationship Map (Knowledge Graph)", action: () => switchScreen("screen-graph", "tab-graph") },
      { title: "Executive Audit Memo (Report)", action: () => switchScreen("screen-report", "tab-report") }
    ];

    const q = query.toLowerCase().trim();
    const filtered = items.filter(it => !q || it.title.toLowerCase().includes(q));

    filtered.forEach((it) => {
      const row = document.createElement("button");
      row.className = "outline-item-btn";
      row.style.cssText = "width: 100%; border: none; padding: 10px 14px; text-align: left;";
      row.innerHTML = `<span>${escapeHtml(it.title)}</span> <span style="font-size: 11px; color: var(--text-dim);">Jump →</span>`;
      row.addEventListener("click", () => {
        modalQuickSearch.close();
        it.action();
      });
      paletteResultsList.appendChild(row);
    });
  }

  paletteSearchInput?.addEventListener("input", (e) => {
    renderPaletteResults(e.target.value);
  });

  btnClosePalette?.addEventListener("click", () => modalQuickSearch?.close());

  globalSearchInput?.addEventListener("focus", () => {
    openQuickSearch();
    globalSearchInput.blur();
  });

  window.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openQuickSearch();
    }
  });

  // Upload Modal Controllers
  function openUploadModal() {
    if (!modalUploadAudit) return;
    if (modalUploadError) modalUploadError.style.display = "none";
    if (modalUploadProgress) modalUploadProgress.style.display = "none";
    if (modalDropArea) modalDropArea.style.display = "block";
    if (uploadStageBar) uploadStageBar.style.width = "10%";
    if (uploadStageText) uploadStageText.textContent = "Ingesting document and extracting clauses...";
    try {
      if (!modalUploadAudit.open) modalUploadAudit.showModal();
    } catch (_) {}
  }

  function showUploadError(msg) {
    if (modalUploadProgress) modalUploadProgress.style.display = "none";
    if (modalDropArea) modalDropArea.style.display = "block";
    if (modalUploadError) {
      modalUploadError.style.display = "block";
      if (modalUploadErrorMsg) modalUploadErrorMsg.textContent = msg;
    }
    showToast("Upload failed: " + msg, "error");
  }

  btnHeaderNewAudit?.addEventListener("click", openUploadModal);
  btnCloseUploadModal?.addEventListener("click", () => {
    if (modalUploadAudit) modalUploadAudit.close();
  });

  btnDismissUploadError?.addEventListener("click", () => {
    if (modalUploadError) modalUploadError.style.display = "none";
  });

  btnRetryUpload?.addEventListener("click", () => {
    if (modalUploadError) modalUploadError.style.display = "none";
    if (modalFileInput) {
      modalFileInput.value = "";
      modalFileInput.click();
    }
  });

  const btnLoadSampleDemo = document.getElementById("btn-load-sample-demo");
  async function loadSampleDemo() {
    try {
      showToast("Loading sample agreement audit...", "info");
      const res = await fetch("/api/sample/demo");
      if (!res.ok) throw new Error("Sample report not available");
      const data = await res.json();
      if (data && data.report) {
        renderAll(data.report);
        try { modalUploadAudit?.close(); } catch (_) {}
        showToast("Loaded sample contract demonstration!", "success");
        enterAuditorApp("all");
      }
    } catch (err) {
      showToast("Could not load sample demo: " + err.message, "error");
    }
  }
  btnLoadSampleDemo?.addEventListener("click", loadSampleDemo);

  // Clicking browse button or drop area (fallback if label default is overridden)
  btnBrowseModal?.addEventListener("click", (e) => {
    // If it's a span or button, trigger the file input
    if (modalFileInput) {
      modalFileInput.value = "";
      modalFileInput.click();
    }
  });

  modalFileInput?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) executeUpload(file);
  });

  heroDirectFileInput?.addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) executeUpload(file);
  });

  modalDropArea?.addEventListener("dragover", (e) => {
    e.preventDefault();
    modalDropArea.style.borderColor = "#111518";
  });

  modalDropArea?.addEventListener("dragleave", () => {
    modalDropArea.style.borderColor = "#CBD5E1";
  });

  modalDropArea?.addEventListener("drop", (e) => {
    e.preventDefault();
    modalDropArea.style.borderColor = "#CBD5E1";
    const file = e.dataTransfer?.files?.[0];
    if (file) executeUpload(file);
  });

  // Global window drag-and-drop: dropping a document anywhere opens the upload modal and runs the audit
  ["dragenter", "dragover"].forEach((evt) => {
    window.addEventListener(evt, (e) => e.preventDefault());
  });

  window.addEventListener("drop", (e) => {
    e.preventDefault();
    const file = e.dataTransfer?.files?.[0];
    if (file && /\.(pdf|docx|txt|md)$/i.test(file.name)) {
      openUploadModal();
      executeUpload(file);
    }
  });

  async function executeUpload(file) {
    if (!file) return;

    // Validate file extension
    const validExts = [".pdf", ".docx", ".txt", ".md"];
    const fileName = file.name || "contract";
    const dotIdx = fileName.lastIndexOf(".");
    const ext = dotIdx !== -1 ? fileName.slice(dotIdx).toLowerCase() : "";
    if (!validExts.includes(ext)) {
      openUploadModal();
      showUploadError(`Unsupported file format "${ext || 'unknown'}". Supported formats: PDF, DOCX, TXT, MD.`);
      return;
    }

    // Validate file size (max 50MB)
    if (file.size > 50 * 1024 * 1024) {
      openUploadModal();
      showUploadError(`File is too large (${(file.size / (1024 * 1024)).toFixed(1)}MB). Maximum allowed size is 50MB.`);
      return;
    }

    openUploadModal();
    if (modalUploadError) modalUploadError.style.display = "none";
    if (modalDropArea) modalDropArea.style.display = "none";
    if (modalUploadProgress) modalUploadProgress.style.display = "block";

    const stages = [
      { text: `Ingesting "${fileName}" & mapping pages...`, pct: "18%" },
      { text: "Scanning tables, counterparties & signature authenticity...", pct: "36%" },
      { text: "Constructing section-aware semantic chunks...", pct: "52%" },
      { text: "Populating BM25 and dense vector indexes...", pct: "68%" },
      { text: "AI Courtroom: Multi-agent debate cross-examining clauses...", pct: "84%" },
      { text: "Synthesizing executive audit memo & safety score...", pct: "93%" }
    ];

    let sIdx = 0;
    let secondsElapsed = 0;
    // The stages are a guide to the work, not live progress: the AI runs on a local machine and
    // takes about 4 to 15 minutes. The server's job status says when another upload is ahead.
    let queueAhead = 0;
    const timer = setInterval(() => {
      secondsElapsed++;
      const clock = `${Math.floor(secondsElapsed / 60)}:${String(secondsElapsed % 60).padStart(2, "0")}`;
      const stageText = queueAhead > 0
        ? `Waiting for ${queueAhead === 1 ? "another document" : `${queueAhead} other documents`} to finish first...`
        : stages[sIdx].text;
      if (uploadStageText) {
        uploadStageText.innerHTML = `<span>${escapeHtml(stageText)}</span> <span style="font-family: var(--font-mono); font-size: 11px; color: var(--text-muted); float: right;">${clock}</span>`
          + `<div style="font-size: 11.5px; color: var(--text-muted); margin-top: 4px;">This usually takes 4–15 minutes. Keep this tab open.</div>`;
      }
      if (uploadStageBar) uploadStageBar.style.width = stages[sIdx].pct;
      if (queueAhead === 0 && secondsElapsed % 45 === 0 && sIdx < stages.length - 1) {
        sIdx++;
      }
    }, 1000);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch("/api/upload", {
        method: "POST",
        body: formData
      });

      const data = await jobResult(res, { onProgress: (job) => { queueAhead = job.ahead || 0; } });

      if (data && data.report) {
        if (uploadStageBar) uploadStageBar.style.width = "100%";
        if (uploadStageText) uploadStageText.textContent = "Audit complete! Opening workspace...";
        await new Promise((r) => setTimeout(r, 600));

        renderAll(data.report);
        try { modalUploadAudit.close(); } catch (_) {}
        showToast(`Audit complete for "${file.name}"!`, "success");
        enterAuditorApp("all");
      } else {
        throw new Error("Invalid response from auditor backend (no audit report returned).");
      }
    } catch (err) {
      clearInterval(timer);
      showUploadError(err.message || "An unexpected error occurred during document audit.");
    } finally {
      clearInterval(timer);
      if (modalFileInput) modalFileInput.value = "";
      if (heroDirectFileInput) heroDirectFileInput.value = "";
    }
  }

  // Asymmetry Modal (Unilateral Terms Matrix)
  function openAsymmetryModal() {
    if (!modalAsymmetry || !modalAsymBody || !auditData) return;
    modalAsymBody.innerHTML = "";

    const items = auditData.clause_balance || [];
    if (items.length === 0) {
      modalAsymBody.innerHTML = `<div style="padding: 24px; text-align: center; color: var(--text-muted); font-size: 13.5px;">No unilateral terms flagged in this agreement. Terms appear balanced.</div>`;
      modalAsymmetry.showModal();
      return;
    }

    items.forEach((b) => {
      const div = document.createElement("div");
      div.style.cssText = "margin-bottom: 20px; padding-bottom: 16px; border-bottom: 1px solid var(--border-light);";
      div.innerHTML = `
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
          <h4 style="font-size: 14px; font-weight: 700; color: var(--text-primary);">${escapeHtml(b.title)}</h4>
          <span class="clause-ref-code">${b.page && pagesAreReal() ? `Page ${b.page}` : "Clause Matrix"}</span>
        </div>
        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 10px;">
          <div style="background: #FEF2F2; border: 1px solid #FECACA; border-radius: var(--radius-sm); padding: 10px;">
            <strong style="color: #991B1B; font-size: 11px; text-transform: uppercase;">Provider Terms:</strong>
            <p style="font-size: 12.5px; color: #7F1D1D; margin-top: 3px;">${escapeHtml(b.provider_terms)}</p>
          </div>
          <div style="background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: var(--radius-sm); padding: 10px;">
            <strong style="color: #1D4ED8; font-size: 11px; text-transform: uppercase;">Your Terms:</strong>
            <p style="font-size: 12.5px; color: #1E3A8A; margin-top: 3px;">${escapeHtml(b.customer_terms)}</p>
          </div>
        </div>
        <div style="font-size: 12.5px; color: var(--text-secondary); background: #F8FAFC; padding: 8px 12px; border-radius: 4px;">
          <strong>Why Unfair:</strong> ${escapeHtml(b.asymmetry_summary)}
        </div>
      `;
      modalAsymBody.appendChild(div);
    });

    modalAsymmetry.showModal();
  }

  btnCloseAsymModal?.addEventListener("click", () => modalAsymmetry?.close());

  // Missing Clause Inserter Modal
  function openMissingClauseModal(item) {
    if (!modalMissingClause) return;
    if (missingClauseModalTitle) missingClauseModalTitle.textContent = item.title;
    if (missingClauseModalWhy) missingClauseModalWhy.textContent = item.why_it_matters;
    if (missingClauseModalCode) missingClauseModalCode.textContent = item.recommended_clause || "Standard clause text.";

    btnCopyMissingClauseCode.onclick = () => {
      copyToClipboard(item.recommended_clause || "", btnCopyMissingClauseCode, "Clause copied to clipboard!");
    };

    modalMissingClause.showModal();
  }

  btnCloseMissingClause?.addEventListener("click", () => modalMissingClause?.close());

  // Close dialogs on backdrop click
  [modalEvidenceTrace, modalQuickSearch, modalUploadAudit, modalAsymmetry, modalMissingClause].forEach((d) => {
    d?.addEventListener("click", (e) => {
      if (e.target === d) d.close();
    });
  });
  // =========================================================================
  // LANDING PAGE & AUDITOR WORKSPACE TRANSITIONS
  // =========================================================================
  const landingView = document.getElementById("landing-view");
  const appShell = document.getElementById("app-shell");
  const btnReturnHome = document.getElementById("btn-return-home");

  async function enterAuditorApp(filter = "all") {
    if (landingView) landingView.style.display = "none";
    if (appShell) {
      appShell.style.display = "flex";
      if (!auditData) {
        openUploadModal();
        showToast("Please upload a contract (PDF, DOCX, TXT) to begin auditing.", "info");
      }
      if (filter !== "all") {
        activeFindingsFilter = filter;
        updateFindingsFilterPills();
        renderFindingsScreen();
        switchScreen("screen-findings", "tab-findings");
      } else {
        switchScreen("screen-overview", "tab-overview");
      }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function returnToLanding() {
    if (appShell) appShell.style.display = "none";
    if (landingView) {
      landingView.style.display = "flex";
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  // CTAs to Enter the Auditor Workspace (Only processes AFTER click)
  [
    document.getElementById("btn-landing-nav-workspace"),
    document.getElementById("btn-hero-open-workspace"),
    document.getElementById("btn-landing-nav-demo"),
    document.getElementById("btn-hero-launch-demo")
  ].forEach((btn) => {
    btn?.addEventListener("click", () => enterAuditorApp("all"));
  });

  // Topbar and Brand return buttons
  btnReturnHome?.addEventListener("click", returnToLanding);
  document.getElementById("btn-workspace-home")?.addEventListener("click", returnToLanding);
  document.getElementById("landing-logo-btn")?.addEventListener("click", returnToLanding);

  // Upload buttons from Landing Page
  const btnHeroUploadDoc = document.getElementById("btn-hero-upload-doc");
  btnHeroUploadDoc?.addEventListener("click", () => {
    // Direct file picker prompt for immediate interaction
    if (heroDirectFileInput) {
      heroDirectFileInput.value = "";
      heroDirectFileInput.click();
    } else {
      openUploadModal();
    }
  });

  [
    document.getElementById("btn-landing-nav-upload"),
    document.getElementById("btn-footer-upload")
  ].forEach((btn) => {
    btn?.addEventListener("click", () => {
      openUploadModal();
    });
  });

  // =========================================================================
  // EMIL KOWALSKI HOVER DETAIL INTERACTIONS
  // =========================================================================
  const clauseHoverTriggers = document.querySelectorAll(".hover-detail-trigger");
  const clauseHoverTooltip = document.getElementById("clause-hover-tooltip");
  const clauseTooltipBody = document.getElementById("clause-tooltip-body");

  const clauseExplanations = {
    "exposure-asymmetry": "Unilateral Termination Risk: Provider reserves sole discretionary power to terminate upon 30 days' notice without cause, while Customer has zero reciprocal rights. Immediate breach of institutional procurement standard.",
    "exposure-refund": "Fee Forfeiture Trap: Clause permits Provider to retain 100% of unamortized annual subscription payments following their own discretionary termination without cause. Violates standard commercial remedies."
  };

  clauseHoverTriggers.forEach((trigger) => {
    trigger.addEventListener("mouseenter", () => {
      const key = trigger.getAttribute("data-detail");
      if (clauseTooltipBody && clauseExplanations[key]) {
        clauseTooltipBody.textContent = clauseExplanations[key];
        clauseHoverTooltip?.classList.add("active");
      }
    });

    trigger.addEventListener("mouseleave", () => {
      clauseHoverTooltip?.classList.remove("active");
    });
  });



  function escapeHtml(str) {
    if (!str) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  // NOTE: Clean standby mode. We do NOT run initApp() automatically on startup.
  // The system waits until the user uploads a contract document or opens the auditor console.
});
