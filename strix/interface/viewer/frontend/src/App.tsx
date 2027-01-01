import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { ArrowLeft, Bot, Download, FileText, History, LayoutDashboard, Radar, RotateCw, ShieldAlert, Wrench } from "lucide-react";
import type { Vulnerability } from "@/types/issues";
import { severityCounts } from "@/lib/local-run-parser";
import { runTitle } from "@/lib/target-utils";
import { downloadRunJson, downloadRunMarkdown } from "@/lib/download";
import {
  fetchAll,
  fetchAuthStatus,
  fetchCapabilities,
  fetchRunSummary,
  fetchRuns,
  fetchTranscript,
  fetchVulnerabilities,
  type AuthStatus,
  type LoadedRun,
  type RunsPayload,
} from "@/data/serverSource";
import { ObservabilityDashboard } from "@/components/ObservabilityDashboard";
import { RunDetails } from "@/components/RunDetails";
import VulnerabilityDetail from "@/components/vulnerability/VulnerabilityDetail";
import { ActionApprovalsProvider, ActionApprovalBanner } from "@/components/live/ActionApprovals";
import PastRunsView from "@/components/PastRunsView";
import { EmptyState, Spinner } from "@/components/ui";
import { RunSwitcher } from "@/components/shell/RunSwitcher";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { FindingsView } from "@/components/views/FindingsView";
import { AgentsView } from "@/components/views/AgentsView";
import { CoverageView } from "@/components/views/CoverageView";
import { ReportsView } from "@/components/views/ReportsView";
import { ToolsView } from "@/components/views/ToolsView";
import { GraphPage } from "@/components/views/GraphPage";
import { AgentTracePage } from "@/components/views/AgentTracePage";
import { CliCommandCard } from "@/components/views/CliCommandCard";

gsap.registerPlugin(useGSAP);

export type View = "overview" | "issues" | "agents" | "coverage" | "tools" | "reports" | "history";

const POLL_MS = 1000;

export default function App() {
  // A graph or agent trace opened in a new tab carries its run in the hash.
  const [activeRun, setActiveRun] = useState<string | null>(() => {
    const hash = window.location.hash;
    const graphRun = hash.match(/^#graph=(.+)/)?.[1];
    const agentRun = hash.match(/^#agent=[^:]*:(.*)$/)?.[1];
    return decodeURIComponent(graphRun ?? agentRun ?? "") || null;
  });
  const [run, setRun] = useState<LoadedRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>("overview");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [auth, setAuth] = useState<AuthStatus | null>(null);
  const [runs, setRuns] = useState<RunsPayload | null>(null);
  const [canSteer, setCanSteer] = useState(false);

  const finishedRef = useRef(false);
  const [hash, setHash] = useState(() => window.location.hash);

  useEffect(() => {
    const onHash = () => setHash(window.location.hash);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [attempt, setAttempt] = useState(0);
  const contentRef = useRef<HTMLDivElement>(null);

  const refreshAuth = useCallback(async () => {
    try {
      setAuth(await fetchAuthStatus());
    } catch {
      setAuth(null);
    }
  }, []);

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await fetchRuns());
    } catch {
      setRuns(null);
    }
  }, []);

  useEffect(() => {
    void refreshAuth();
    void refreshRuns();
    void fetchCapabilities()
      .then((c) => setCanSteer(c.can_steer))
      .catch(() => setCanSteer(false));
  }, [refreshAuth, refreshRuns]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    finishedRef.current = false;

    const schedule = () => {
      if (!cancelled) timer = setTimeout(() => void tick(), POLL_MS);
    };

    const tick = async () => {
      if (cancelled) return;
      try {
        const { summary, raw, finished } = await fetchRunSummary(activeRun);
        if (cancelled) return;
        if (finished && !finishedRef.current) {
          finishedRef.current = true;
          const full = await fetchAll(activeRun);
          if (!cancelled) {
            setRun(full);
            setError(null);
          }
          return;
        }
        const [transcript, vulnerabilities] = await Promise.all([
          fetchTranscript(activeRun).catch(() => ({ agents: [], events: [] })),
          fetchVulnerabilities(summary.runId, activeRun).catch(() => [] as Vulnerability[]),
        ]);
        if (cancelled) return;
        setError(null);
        setRun((prev) => ({
          summary,
          raw,
          finished,
          transcript,
          vulnerabilities,
          reportMarkdown: prev?.reportMarkdown ?? null,
        }));
        schedule();
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Could not load run data.");
        schedule();
      }
    };

    void (async () => {
      try {
        const full = await fetchAll(activeRun);
        if (cancelled) return;
        setRun(full);
        setError(null);
        if (full.finished) {
          finishedRef.current = true;
        } else {
          schedule();
        }
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Could not load run data.");
        schedule();
      }
    })();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [activeRun, attempt]);

  const counts = useMemo(
    () => (run ? severityCounts(run.vulnerabilities) : { critical: 0, high: 0, medium: 0, low: 0 }),
    [run]
  );

  const selectedFinding = run?.vulnerabilities.find((v) => v.id === selectedId) ?? null;
  const agentCount = run?.transcript.agents.length ?? 0;
  const targetLabel = run
    ? runTitle(run.summary.targets[0] ?? null, run.summary.runName ?? run.summary.runId ?? "Active run")
    : "Loading…";

  const selectRun = useCallback((name: string) => {
    setActiveRun(name);
    setSelectedId(null);
    setRun(null);
    setError(null);
    setView("overview");
  }, []);

  const viewKey = `${activeRun ?? "current"}:${view}:${selectedId ?? ""}`;
  const loaded = run !== null;

  // Page transition on view changes only, so live polling never re-animates.
  useGSAP(
    () => {
      gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
        const root = contentRef.current;
        if (!root) return;
        gsap.from(root, { autoAlpha: 0, y: 8, duration: 0.25, ease: "power2.out", clearProps: "all" });
        const items = Array.from(root.querySelectorAll("[data-reveal]")).slice(0, 12);
        if (items.length) {
          gsap.from(items, { autoAlpha: 0, y: 12, duration: 0.35, stagger: 0.05, ease: "power2.out", clearProps: "all" });
        }
      });
    },
    { dependencies: [viewKey, loaded], revertOnUpdate: true }
  );

  const openView = (id: View) => {
    setSelectedId(null);
    setView(id);
  };

  const navItems: Array<{ id: View; label: string; icon: React.ElementType; badge?: number }> = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "issues", label: "Findings", icon: ShieldAlert, badge: run?.vulnerabilities.length || undefined },
    { id: "agents", label: "Agents", icon: Bot, badge: agentCount || undefined },
    { id: "coverage", label: "Coverage", icon: Radar },
    { id: "tools", label: "Tools", icon: Wrench },
    { id: "reports", label: "Report", icon: FileText },
    { id: "history", label: "History", icon: History, badge: runs?.count || undefined },
  ];

  const title = navItems.find((item) => item.id === view)?.label;

  if (hash.startsWith("#graph")) {
    return (
      <ActionApprovalsProvider runName={activeRun} enabled={canSteer && !(run?.finished ?? true)} transcript={run?.transcript}>
        <ActionApprovalBanner />
        <GraphPage run={run} runName={activeRun} title={targetLabel} canSteer={canSteer} />
      </ActionApprovalsProvider>
    );
  }

  const agentMatch = hash.match(/^#agent=([^:]*):/);
  if (agentMatch) {
    return (
      <ActionApprovalsProvider runName={activeRun} enabled={canSteer && !(run?.finished ?? true)} transcript={run?.transcript}>
        <ActionApprovalBanner />
        <AgentTracePage run={run} agentId={decodeURIComponent(agentMatch[1])} title={targetLabel} canSteer={canSteer} />
      </ActionApprovalsProvider>
    );
  }

  return (
    <ActionApprovalsProvider
      runName={activeRun}
      enabled={canSteer && !(run?.finished ?? true)}
      transcript={run?.transcript}
    >
      <div className="min-h-dvh">
        <a href="#main" className="btn btn-primary sr-only z-50 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
          Skip to content
        </a>

        <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-line bg-surface px-4 sm:gap-3 lg:px-6">
          <button type="button" onClick={() => openView("overview")} className="flex min-h-12 shrink-0 items-center gap-2.5">
            <img src="./logo.png" alt="" width={36} height={36} className="object-contain" />
            <span className="sr-only font-semibold sm:not-sr-only">BloodHunter</span>
          </button>

          <div className="flex min-w-0 flex-1 items-center gap-3 sm:border-l sm:border-line sm:pl-4">
            <span className="hidden min-w-0 truncate font-mono text-sm text-muted md:block">{targetLabel}</span>
            {run && (
              <span className={`flex shrink-0 items-center gap-1.5 text-sm ${run.finished ? "text-success" : "text-primary"}`}>
                <span className={`h-2 w-2 rounded-full bg-current ${run.finished ? "" : "animate-pulse"}`} aria-hidden="true" />
                {run.finished ? "Complete" : "Live"}
              </span>
            )}
          </div>

          {runs && !runs.locked && runs.runs.length > 0 && (
            <RunSwitcher runs={runs} activeRun={activeRun} fallback={targetLabel} onSelect={selectRun} />
          )}
          {run && (
            <div className="hidden gap-2 xl:flex">
              <button type="button" onClick={() => downloadRunMarkdown(run)} className="btn btn-secondary">
                <Download className="h-4 w-4" aria-hidden="true" />
                Markdown
              </button>
              <button type="button" onClick={() => downloadRunJson(run)} className="btn btn-secondary">
                <Download className="h-4 w-4" aria-hidden="true" />
                JSON
              </button>
            </div>
          )}
          <ThemeToggle />
        </header>

        <div className="md:flex">
          {/* Bottom bar on phones, rail on tablets, sidebar on desktop. */}
          <nav
            aria-label="Main"
            className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-7 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:sticky md:top-16 md:flex md:h-[calc(100dvh-4rem)] md:w-24 md:shrink-0 md:flex-col md:gap-1 md:border-t-0 md:border-r md:p-2 lg:w-60 lg:p-3"
          >
            {navItems.map(({ id, label, icon: Icon, badge }) => {
              const active = view === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => openView(id)}
                  aria-current={active ? "page" : undefined}
                  className={`flex min-h-14 min-w-0 flex-col items-center justify-center gap-1 rounded-control text-xs font-medium transition-colors lg:min-h-12 lg:flex-row lg:justify-start lg:gap-3 lg:px-3 lg:text-sm ${
                    active ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-fg"
                  }`}
                >
                  <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                  <span className="max-w-full truncate">{label}</span>
                  {badge !== undefined && <span className="ml-auto hidden text-subtle tabular-nums lg:inline">{badge}</span>}
                </button>
              );
            })}
          </nav>

          <main id="main" className="min-h-[calc(100dvh-4rem)] min-w-0 flex-1 bg-surface px-4 pt-6 pb-28 md:px-6 md:pb-10 xl:px-8">
            <ActionApprovalBanner />

            {error && view !== "history" && (
              <div role="alert" className="panel mb-4 flex flex-wrap items-center gap-3 border-critical/40 p-4">
                <p className="min-w-0 flex-1 text-sm text-critical">
                  {run ? "Live updates failed, still retrying. " : "Could not load this run. "}
                  {error}
                </p>
                {!run && (
                  <button
                    type="button"
                    onClick={() => {
                      setError(null);
                      setAttempt((n) => n + 1);
                    }}
                    className="btn btn-secondary"
                  >
                    <RotateCw className="h-4 w-4" aria-hidden="true" />
                    Try again
                  </button>
                )}
              </div>
            )}

            <h1 className="mb-4 text-2xl font-semibold">{title}</h1>

            <div key={viewKey} ref={contentRef} className="space-y-4">
              {view === "history" ? (
                <PastRunsView
                  runs={runs}
                  activeRun={activeRun}
                  onSelectRun={selectRun}
                />
              ) : !run ? (
                error ? (
                  <EmptyState title="Nothing to show" body="Check that the run folder still exists, then try again." />
                ) : (
                  <div role="status" className="flex items-center justify-center gap-3 py-24 text-muted">
                    <Spinner className="h-5 w-5" />
                    Loading run data
                  </div>
                )
              ) : view === "overview" ? (
                <>
                  <ObservabilityDashboard run={run} counts={counts} />
                  <RunDetails raw={run.raw} durationSeconds={run.summary.durationSeconds} />
                  <CliCommandCard target={run.summary.targets[0] ?? "./"} />
                </>
              ) : view === "issues" ? (
                selectedFinding ? (
                  <div className="space-y-4">
                    <button type="button" onClick={() => setSelectedId(null)} className="btn btn-secondary">
                      <ArrowLeft className="h-4 w-4" aria-hidden="true" />
                      Back to findings
                    </button>
                    <VulnerabilityDetail vulnerability={selectedFinding} />
                  </div>
                ) : (
                  <FindingsView vulnerabilities={run.vulnerabilities} finished={run.finished} onSelect={setSelectedId} />
                )
              ) : view === "agents" ? (
                <AgentsView run={run} runName={activeRun} canSteer={canSteer} />
              ) : view === "coverage" ? (
                <CoverageView run={run} runName={activeRun} />
              ) : view === "tools" ? (
                <ToolsView run={run} />
              ) : (
                <ReportsView run={run} />
              )}
            </div>
          </main>
        </div>
      </div>
    </ActionApprovalsProvider>
  );
}
