"use client";

/**
 * UrbanOS City Overview.
 *
 * Layout follows the `urbanos_solid_kpis.html` reference, adapted to the
 * existing dark UrbanOS theme and navigation shell:
 *
 *   1. AI City Situation   - grounded narrative from the backend
 *   2. Active Risk Signals - only coordinator impacts that carry evidence
 *   3. Domain Performance  - live KPI cards, each linking to its domain page
 *
 * The landing view reads cached `/api/overview/city` summaries. The full city
 * coordinator is requested only when the user chooses to run an assessment.
 *
 * No intelligence logic lives here. Every value rendered comes from the API.
 */
import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import {
  fetchCityReport,
  fetchOverviewCity,
  fetchOverviewModule,
  fetchCityNarrative,
  fetchChat,
  ApiError,
} from "@/services/api";
import type { OverviewCityResponse, ModuleDetailResponse } from "@/services/api";
import type { CitySituationReport, DomainStatus } from "@/types/intelligence";
import { useAppStore } from "@/store";
import Alerts from "@/components/city/Alerts";
import CitySituationPanel from "@/components/city/CitySituationPanel";
// import RiskSignals from "@/components/city/RiskSignals";  // Removed per requirement 3
import DomainKpiGrid from "@/components/city/DomainKpiGrid";
import KpiInsightPanel from "@/components/city/KpiInsightPanel";
import { formatTimestamp, substantiveFindings } from "@/components/city/presentation";
import { Send, X, MessageSquare, TriangleAlert, AlertTriangle } from "lucide-react";
import AssistantAnswer from "@/components/city/AssistantAnswer";

/** Starter questions shown in the empty chat. */
const CHAT_SUGGESTIONS = [
  "What is happening in the city right now?",
  "What is the air quality right now?",
  "How are HDB resale prices?",
];

export default function OverviewPage() {
  const setReport = useAppStore((s) => s.setReport);

  const [overview, setOverview] = useState<OverviewCityResponse | null>(null);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);

  const [report, setCityReport] = useState<CitySituationReport | null>(null);
  const [reportError, setReportError] = useState<string | null>(null);
  const [reportLoading, setReportLoading] = useState(false);

  const [insightDomain, setInsightDomain] = useState<string | null>(null);

  const [selectedModule, setSelectedModule] = useState<string | null>(null);
  const [moduleDetail, setModuleDetail] = useState<ModuleDetailResponse | null>(null);
  const [moduleError, setModuleError] = useState<string | null>(null);
  const [moduleLoading, setModuleLoading] = useState(false);

  const [chatOpen, setChatOpen] = useState(false);
  const [chatMessages, setChatMessages] = useState<
    Array<{ role: "user" | "assistant"; text: string }>
  >([]);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  // ------------------------------------------------------------- data loading
  // Loading flags start as `true` in useState, so this never needs a
  // synchronous setState before the first await (which the lint rules and
  // React both discourage inside an effect).
  const load = useCallback(async () => {
    const overviewResult = await Promise.allSettled([fetchOverviewCity()]).then((r) => r[0]);

    if (overviewResult.status === "fulfilled") {
      setOverview(overviewResult.value);
      setOverviewError(null);
    } else {
      const reason = overviewResult.reason;
      setOverviewError(
        reason instanceof ApiError
          ? `API error ${reason.status}`
          : reason instanceof Error
            ? reason.message
            : "Unknown error"
      );
    }

    setOverviewLoading(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    // `load` performs its setState only after an `await`, so no render is
    // triggered synchronously inside this effect.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (!cancelled) void load();
    return () => {
      cancelled = true;
    };
  }, [load]);

  // Slow sources can miss the first summary's time budget while still loading
  // in the background, so read once more when a card came back empty.
  const retried = useRef(false);
  useEffect(() => {
    const missing = overview?.modules?.some((m) => m.data_state === "unavailable");
    if (!missing || retried.current) return;
    const timer = setTimeout(() => {
      retried.current = true;
      void load();
    }, 45_000);
    return () => clearTimeout(timer);
  }, [overview, load]);

  const requestCityReport = useCallback(async () => {
    setReportLoading(true);
    setReportError(null);
    try {
      const result = await fetchCityReport();
      setCityReport(result);
      setReport(result);
      try {
        const narrative = await fetchCityNarrative();
        if (narrative.city_assessment_ready && narrative.ai_brief) {
          setOverview((prev) => prev ? {
            ...prev,
            ai_brief: narrative.ai_brief,
            city_assessment_ready: true,
          } : prev);
        }
      } catch {
        // The coordinator report remains usable without optional narration.
      }
      // The coordinator cache is now warm: re-read the Overview summaries so
      // the domain cards, findings and assessment-ready flag reflect the run
      // the user just paid for, instead of staying on the cold-cache view.
      try {
        await load();
      } catch {
        // The report above is already rendered; a failed summary refresh
        // leaves the previous cards in place rather than blanking them.
      }
    } catch (reason) {
      setReportError(
        reason instanceof ApiError
          ? `API error ${reason.status}`
          : reason instanceof Error
            ? reason.message
            : "Unknown error"
      );
    } finally {
      setReportLoading(false);
    }
  }, [setReport, load]);

  const loadModuleDetail = useCallback(async (moduleId: string) => {
    setSelectedModule(moduleId);
    setModuleLoading(true);
    setModuleError(null);
    try {
      setModuleDetail(await fetchOverviewModule(moduleId));
    } catch (e) {
      setModuleDetail(null);
      setModuleError(e instanceof Error ? e.message : "Unknown error");
    } finally {
      setModuleLoading(false);
    }
  }, []);

  // -------------------------------------------------------------- derived data
  const domainStatus = useMemo(
    () => (overview?.domain_status ?? {}) as Record<string, DomainStatus>,
    [overview?.domain_status]
  );

  const domainsWithFindings = useMemo(() => {
    const set = new Set<string>();
    for (const [id, status] of Object.entries(domainStatus)) {
      if (substantiveFindings(status?.findings).length > 0) set.add(id);
    }
    return set;
  }, [domainStatus]);

  const activeInsight = insightDomain ? domainStatus[insightDomain] : null;

  const submitChat = async (suggestion?: string) => {
    const message = (suggestion ?? chatInput).trim();
    if (!message || chatLoading) return;
    setChatInput("");
    setChatLoading(true);
    setChatError(null);

    // Forward bounded history so the Copilot has conversational context.
    // It can never introduce a fact the coordinator report does not contain.
    const history = chatMessages.slice(-6);
    setChatMessages((prev) => [...prev, { role: "user", text: message }]);

    try {
      const res = await fetchChat(message, selectedModule ?? undefined, history);
      setChatMessages((prev) => [...prev, { role: "assistant", text: res.response }]);
    } catch (e) {
      const detail = e instanceof Error ? e.message : "Unknown error";
      setChatError(detail);
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text:
            "I could not reach the UrbanOS assistant. The deterministic city " +
            "status and KPI values on this page are unaffected.",
        },
      ]);
    } finally {
      setChatLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[var(--color-background)]">
      <div className="max-w-6xl mx-auto px-4 lg:px-10 py-8 space-y-8">
        {/* 1. Alerts - moved to top per requirement 1 */}
        {overview && (
          <Alerts
            alerts={overview.alerts}
            onDismiss={(id) => {
              // In a real implementation, this would call an API to dismiss the alert
              console.log("Dismiss alert:", id);
            }}
          />
        )}

        {/* 2. City Situation - now comes after Alerts */}
        <CitySituationPanel
          narrative={overview?.ai_brief ?? null}
          report={report}
          assessmentReady={overview?.city_assessment_ready ?? false}
          loading={overviewLoading || reportLoading}
          error={overviewError}
          onRequestReport={requestCityReport}
        />

        {/* 3. Domain Performance */}
        <DomainKpiGrid
          modules={overview?.modules}
          loading={overviewLoading}
          domainsWithFindings={domainsWithFindings}
          onOpenInsight={(id) => setInsightDomain(id)}
        />

        {/* Module detail (existing behaviour, preserved) */}
        {selectedModule && (
          <section
            data-testid="module-detail"
            className="card-panel p-6"
          >
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-heading font-bold text-sm text-slate-800">
                {moduleDetail?.module_name ?? selectedModule} Detail
              </h3>
              <button
                type="button"
                onClick={() => setSelectedModule(null)}
                className="text-slate-500 hover:text-slate-800"
                aria-label="Close module detail"
              >
                <X size={16} />
              </button>
            </div>

            {moduleLoading && (
              <p data-testid="module-detail-loading" className="text-sm text-slate-500 animate-pulse">
                Loading module detail...
              </p>
            )}
            {moduleError && (
              <p data-testid="module-detail-error" className="text-sm text-rose-800 flex items-center gap-2">
                <TriangleAlert size={14} /> {moduleError}
              </p>
            )}
            {moduleDetail && !moduleLoading && (
              <div className="space-y-2 text-sm text-slate-700">
                <p data-testid="module-detail-summary">{moduleDetail.summary}</p>
                <p className="text-xs text-slate-500 font-mono">
                  status: {moduleDetail.status}
                  {moduleDetail.updated_at
                    ? ` · updated ${formatTimestamp(moduleDetail.updated_at)}`
                    : ""}
                </p>
              </div>
            )}
          </section>
        )}

        <div className="h-24" />
      </div>

      {/* KPI insight - opened by the card's sparkles action, never by the card */}
      {insightDomain && (
        <KpiInsightPanel
          domainId={insightDomain}
          status={activeInsight}
          onClose={() => setInsightDomain(null)}
        />
      )}

      {/* Copilot (existing behaviour; Phase 5 grounds it) */}
      <button
        type="button"
        onClick={() => setChatOpen((v) => !v)}
        data-testid="copilot-toggle"
        aria-label="Toggle assistant"
        className="fixed bottom-6 right-6 w-14 h-14 bg-primary text-obsidian rounded-full shadow-lg hover:scale-105 transition-transform z-[100] flex items-center justify-center ring-4 ring-slate-200"
      >
        <MessageSquare size={22} />
      </button>

      {chatOpen && (
        <div
          data-testid="copilot-panel"
          className="fixed bottom-24 right-6 w-[420px] max-w-[calc(100vw-3rem)] h-[580px] max-h-[calc(100vh-8rem)] bg-card border border-[#3d485b] rounded-2xl shadow-2xl flex flex-col z-[90] overflow-hidden"
        >
          <div className="flex items-center justify-between px-4 h-14 bg-obsidian border-b-2 border-primary shrink-0">
            <span className="flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-obsidian">
                <MessageSquare size={16} />
              </span>
              <span className="flex flex-col leading-tight">
                <span className="font-bold text-white text-sm">Assistant</span>
                <span className="text-[10px] text-white/70">UrbanOS city data</span>
              </span>
            </span>
            <button
              type="button"
              onClick={() => setChatOpen(false)}
              className="text-white/70 hover:text-[#c6e75a]"
              aria-label="Close assistant"
            >
              <X size={16} />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-4 space-y-3 custom-scrollbar">
            {chatMessages.length === 0 && (
              <div data-testid="copilot-intro" className="space-y-3">
                <p className="text-sm font-semibold text-white">
                  Ask about traffic, weather, flooding, air quality, HDB prices
                  and other UrbanOS data.
                </p>
                <p className="text-xs text-white/70 leading-relaxed">
                  Answers use the city data UrbanOS can retrieve, which may be
                  incomplete or not current. What-if simulation and operational
                  actions are not supported.
                </p>
                <div className="flex flex-col gap-2 pt-1">
                  {CHAT_SUGGESTIONS.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => void submitChat(suggestion)}
                      className="text-left text-xs text-white rounded-lg border border-white/20 bg-white/10 px-3 py-2 hover:border-primary hover:text-[#c6e75a] transition-colors"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {chatMessages.map((m, i) => (
              <div key={i} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                <div
                  className={`text-xs rounded-2xl px-3 py-2 leading-relaxed ${
                    m.role === "user"
                      ? "max-w-[85%] bg-primary text-obsidian rounded-tr-sm"
                      : "max-w-[95%] bg-white/10 text-white border-l-2 border-primary rounded-tl-sm py-2.5"
                  }`}
                >
                  {m.role === "user" ? m.text : <AssistantAnswer text={m.text} />}
                </div>
              </div>
            ))}
            {chatLoading && (
              <p data-testid="copilot-loading" className="text-xs text-[#c6e75a] animate-pulse">
                Checking validated city intelligence...
              </p>
            )}
            {chatError && (
              <p data-testid="copilot-error" className="text-xs text-rose-300 /* on solid card */">
                {chatError}
              </p>
            )}
          </div>

          <div className="p-3 bg-obsidian flex gap-2 shrink-0">
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submitChat();
              }}
              placeholder="Ask about UrbanOS data"
              data-testid="copilot-input"
              className="flex-1 bg-white/10 border border-white/20 text-white placeholder:text-white/50 text-xs rounded-lg px-3 py-2 focus:outline-none focus:border-primary"
            />
            <button
              type="button"
              onClick={() => void submitChat()}
              disabled={chatLoading || !chatInput.trim()}
              data-testid="copilot-send"
              className="px-3 bg-primary text-obsidian rounded-lg disabled:bg-white/10 disabled:text-white/40"
              aria-label="Send"
            >
              <Send size={14} />
            </button>
          </div>
        </div>
      )}

    </div>
  );
}
