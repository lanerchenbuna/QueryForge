"use client";

import {
  type ChangeEvent,
  type FormEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { publicationOutcome } from "../lib/publication-status";
import {
  extractRunDetail,
  isFailureStatus,
  normalizeRunStatus,
  persistableRunStatus,
  provenanceOf,
  runRecordStatus,
  statusLabel,
  type Provenance,
} from "../lib/run-status";
import {
  consumeAskStream,
  initialStreamState,
  type StreamRunState,
} from "../lib/run-stream";
import { profileSourceFiles, type SourceProfile } from "../lib/source-profile";
import { sourceStatus } from "../lib/source-status";
import {
  EMPTY_LIVE_RESULT,
  liveFailureResult,
  normalizeQueryResult,
  queryRequestBody,
  streamQueryResult,
} from "./query-runtime";
import {
  DEMO_RESULT,
  ENTITIES,
  EXAMPLE_QUESTIONS,
  INITIAL_DOMAINS,
  INITIAL_RUNS,
  INITIAL_SEMANTIC_DRAFT,
  SAMPLE_DOMAIN_ID,
} from "./sample-catalog";
import { downloadJson, formatBytes } from "./shared-ui";
import type {
  ConnectionState,
  DataDomain,
  QueryResult,
  RunRecord,
  SemanticDraft,
  SemanticTab,
  UploadedSource,
  View,
} from "./types";

export function useStudioWorkspace() {
  const [activeView, setActiveView] = useState<View>("domains");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const navigationRef = useRef<HTMLElement>(null);
  const domainMenuRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const domainButtonRef = useRef<HTMLButtonElement>(null);
  const [connection, setConnection] = useState<ConnectionState>("checking");
  const [query, setQuery] = useState(EXAMPLE_QUESTIONS[0]);
  const [isRunning, setIsRunning] = useState(false);
  const [runStage, setRunStage] = useState(0);
  const [useStreaming, setUseStreaming] = useState(true);
  const [streamState, setStreamState] = useState<StreamRunState | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);
  const selectionEpochRef = useRef(0);
  const [result, setResult] = useState<QueryResult>(DEMO_RESULT);
  const [runs, setRuns] = useState<RunRecord[]>(INITIAL_RUNS);
  const [selectedEntity, setSelectedEntity] = useState("watch_session");
  const [semanticTab, setSemanticTab] = useState<SemanticTab>("graph");
  const [entityFilter, setEntityFilter] = useState("");
  const [toast, setToast] = useState("");
  const [domains, setDomains] = useState<DataDomain[]>(INITIAL_DOMAINS);
  const [activeDomainId, setActiveDomainId] = useState(SAMPLE_DOMAIN_ID);
  const [domainMenuOpen, setDomainMenuOpen] = useState(false);
  const [createDomainOpen, setCreateDomainOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [uploadStep, setUploadStep] = useState(1);
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [isProfiling, setIsProfiling] = useState(false);
  const [sourceProfile, setSourceProfile] = useState<SourceProfile | null>(null);
  const [semanticReviewed, setSemanticReviewed] = useState(false);
  const [semanticValidated, setSemanticValidated] = useState(false);
  const [semanticDraft, setSemanticDraft] = useState<SemanticDraft>(
    INITIAL_SEMANTIC_DRAFT,
  );
  const [uploadedSources, setUploadedSources] = useState<UploadedSource[]>([]);
  const [runFilter, setRunFilter] = useState<"All" | "Passed" | "Blocked">(
    "All",
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  const activeDomain =
    domains.find((domain) => domain.id === activeDomainId) ??
    INITIAL_DOMAINS[0];

  useEffect(() => {
    let frame = 0;
    try {
      const saved = localStorage.getItem("queryforge-theme");
      if (saved === "light" || saved === "dark") {
        document.documentElement.dataset.theme = saved;
        frame = requestAnimationFrame(() => setTheme(saved));
      }
    } catch {
      /* Appearance remains usable when browser storage is unavailable. */
    }
    return () => cancelAnimationFrame(frame);
  }, []);

  function toggleTheme() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("queryforge-theme", next);
    } catch {
      /* Optional preference. */
    }
  }

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const links =
      navigationRef.current?.querySelectorAll<HTMLButtonElement>(
        "button:not(:disabled)",
      );
    links?.[0]?.focus();
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileMenuOpen(false);
        menuButtonRef.current?.focus();
      }
      if (event.key === "Tab" && links?.length) {
        const first = links[0],
          last = links[links.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [mobileMenuOpen]);

  useEffect(() => {
    if (!domainMenuOpen) return;
    domainMenuRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    function dismiss(event: PointerEvent) {
      if (
        !domainMenuRef.current?.contains(event.target as Node) &&
        !domainButtonRef.current?.contains(event.target as Node)
      ) {
        setDomainMenuOpen(false);
      }
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setDomainMenuOpen(false);
        domainButtonRef.current?.focus();
      }
    }
    window.addEventListener("pointerdown", dismiss);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("pointerdown", dismiss);
      window.removeEventListener("keydown", onKey);
    };
  }, [domainMenuOpen]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 2500);

    fetch("/api/queryforge/health", { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error("Backend unavailable");
        return response.json();
      })
      .then(() => setConnection("live"))
      .catch(() => setConnection("demo"))
      .finally(() => window.clearTimeout(timer));

    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    fetch("/api/studio/domains")
      .then((response) => {
        if (!response.ok) throw new Error("Persistence unavailable");
        return response.json() as Promise<{
          domains?: Array<Record<string, unknown>>;
        }>;
      })
      .then((payload) => {
        const persisted = (payload.domains ?? []).map((domain) => ({
          id: String(domain.id),
          name: String(domain.name),
          slug: String(domain.slug),
          description: String(domain.description ?? ""),
          owner: String(domain.owner ?? "Workspace admin"),
          status:
            String(domain.status) === "ready"
              ? ("ready" as const)
              : ("draft" as const),
          isSample: Boolean(domain.is_sample),
          sourceCount: Number(domain.source_count ?? 0),
          runCount: Number(domain.run_count ?? 0),
        }));
        if (persisted.length) {
          setDomains(persisted);
          setActiveDomainId((current) =>
            persisted.some((domain) => domain.id === current)
              ? current
              : persisted[0].id,
          );
        }
      })
      .catch(() => undefined);

    fetch("/api/studio/upload")
      .then((response) => {
        if (!response.ok) throw new Error("Persistence unavailable");
        return response.json() as Promise<{
          sources?: Array<Record<string, unknown>>;
        }>;
      })
      .then((payload) => {
        const persisted = (payload.sources ?? []).map((source) => ({
          id: String(source.id),
          domainId: String(source.domain_id ?? SAMPLE_DOMAIN_ID),
          name: String(source.name),
          type: String(source.source_type ?? "DATA"),
          size: formatBytes(Number(source.size_bytes ?? 0)),
          tables: Number(source.table_count ?? 1),
          rows: "Not retained",
          status: sourceStatus(source.status),
        }));
        if (persisted.length) setUploadedSources(persisted);
      })
      .catch(() => undefined);

    fetch("/api/studio/runs")
      .then((response) => {
        if (!response.ok) throw new Error("Persistence unavailable");
        return response.json() as Promise<{
          runs?: Array<Record<string, unknown>>;
        }>;
      })
      .then((payload) => {
        const persisted = (payload.runs ?? []).map((run) => ({
          id: String(run.id),
          domainId: String(run.domain_id ?? SAMPLE_DOMAIN_ID),
          question: String(run.question),
          status: runRecordStatus(normalizeRunStatus(run.status)),
          isDemo: run.is_demo === true || run.is_demo === 1,
          model: String(run.model ?? "configured model"),
          rows: Number(run.row_count ?? 0),
          duration: String(run.duration ?? "live"),
          time: "saved",
        }));
        if (persisted.length) {
          setRuns((current) => [
            ...persisted,
            ...current.filter(
              (item) => !persisted.some((saved) => saved.id === item.id),
            ),
          ]);
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 2600);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const filteredEntities = useMemo(
    () =>
      ENTITIES.filter((entity) =>
        `${entity.label} ${entity.table}`
          .toLowerCase()
          .includes(entityFilter.toLowerCase()),
      ),
    [entityFilter],
  );

  const activeEntity =
    ENTITIES.find((entity) => entity.name === selectedEntity) ?? ENTITIES[0];

  const displayedResult = useMemo(
    () =>
      connection === "live" && result.provenance === "demo"
        ? EMPTY_LIVE_RESULT
        : result,
    [connection, result],
  );

  const filteredRuns = runs.filter(
    (run) =>
      run.domainId === activeDomain.id &&
      (runFilter === "All" || run.status === runFilter),
  );
  const activeDomainSources = uploadedSources.filter(
    (source) => source.domainId === activeDomain.id,
  );
  const activeDomainRuns = runs.filter(
    (run) => run.domainId === activeDomain.id,
  );

  async function runLiveStream(submitted: string): Promise<QueryResult> {
    const controller = new AbortController();
    streamAbortRef.current = controller;
    setStreamState(initialStreamState());
    try {
      const state = await consumeAskStream({
        url: "/api/queryforge/ask/stream",
        body: queryRequestBody(submitted, activeDomain),
        signal: controller.signal,
        onUpdate: (next) => setStreamState({ ...next, items: [...next.items] }),
      });
      setStreamState({ ...state, items: [...state.items] });
      return streamQueryResult(state);
    } finally {
      streamAbortRef.current = null;
    }
  }

  function cancelStreamRun() {
    streamAbortRef.current?.abort();
    setToast("Cancelling the live stream…");
  }

  async function runQuery(nextQuestion?: string) {
    const submitted = (nextQuestion ?? query).trim();
    if (!submitted || isRunning) return;
    if (
      !activeDomain.isSample &&
      (activeDomain.status !== "ready" || connection !== "live")
    ) {
      setActiveView("ask");
      setToast(
        activeDomainSources.length
          ? "Publish an executable connector for this domain before running analysis."
          : "Upload data and publish its semantic contract before running analysis.",
      );
      return;
    }

    selectionEpochRef.current++;
    setQuery(submitted);
    setActiveView("ask");
    setIsRunning(true);
    setRunStage(0);
    setStreamState(initialStreamState());

    const provenance: Provenance = provenanceOf(
      connection === "live" ? "live" : "demo",
    );
    let nextResult: QueryResult;

    if (provenance === "live" && useStreaming) {
      nextResult = await runLiveStream(submitted);
    } else if (provenance === "live") {
      setRunStage(1);
      try {
        const response = await fetch("/api/queryforge/ask", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(queryRequestBody(submitted, activeDomain)),
        });
        setRunStage(2);
        let payload: unknown = null;
        try {
          payload = await response.json();
        } catch {
          payload = null;
        }
        const record =
          typeof payload === "object" && payload !== null
            ? (payload as Record<string, unknown>)
            : null;
        if (!response.ok) {
          nextResult = liveFailureResult(
            "failed",
            extractRunDetail(record) ||
              `Live request failed with HTTP ${response.status} ${response.statusText}`.trim(),
            record,
          );
        } else if (!record) {
          nextResult = liveFailureResult(
            "failed",
            "Live response was not valid JSON.",
          );
        } else {
          nextResult = normalizeQueryResult(record);
        }
      } catch (error) {
        // live failures must never fall back to demo: keep live provenance
        // and surface the real error detail instead.
        nextResult = liveFailureResult(
          "failed",
          error instanceof Error
            ? `Live request failed: ${error.message}`
            : "Live request failed: the backend could not be reached.",
        );
      }
      setRunStage(3);
    } else {
      setRunStage(4);
      nextResult = { ...DEMO_RESULT, provenance: "demo" };
    }

    const persistedRunId =
      /^(qf_[a-f0-9]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i.test(
        nextResult.runId,
      )
        ? nextResult.runId
        : `qf_${crypto.randomUUID().replaceAll("-", "")}`;
    nextResult = { ...nextResult, runId: persistedRunId };
    setRunStage(4);
    setResult(nextResult);
    setRuns((current) => [
      {
        id: nextResult.runId,
        domainId: activeDomain.id,
        question: submitted,
        status: runRecordStatus(nextResult.status),
        isDemo: provenance === "demo",
        model: provenance === "live" ? "configured model" : "demo-model",
        rows: nextResult.rowCount,
        duration: provenance === "live" ? "live" : "1.84s",
        time: "just now",
      },
      ...current.filter((item) => item.id !== nextResult.runId),
    ]);
    void fetch("/api/studio/runs", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        id: persistedRunId,
        domainId: activeDomain.id,
        question: submitted,
        status: persistableRunStatus(nextResult.status),
        model: provenance === "live" ? "configured model" : "demo-model",
        rowCount: nextResult.rowCount,
        duration: provenance === "live" ? "live" : "1.84s",
        isDemo: provenance === "demo",
        snapshot: { ...nextResult, runId: persistedRunId },
        dataVersion: String(
          (nextResult.output?.domain as Record<string, unknown> | undefined)
            ?.data_version ?? "",
        ),
      }),
    })
      .then(async (response) => {
        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as {
            detail?: string;
          } | null;
          throw new Error(
            body?.detail ?? `History storage returned ${response.status}.`,
          );
        }
      })
      .catch((error) => {
        setToast(
          `Query result is available, but history was not saved: ${error instanceof Error ? error.message : String(error)}`,
        );
      });
    setIsRunning(false);
    if (isFailureStatus(nextResult.status)) {
      setToast(`${statusLabel(nextResult.status)} — ${nextResult.detail}`);
    } else if (provenance === "demo") {
      setToast("Demo evidence rendered — this is not a live run.");
    } else {
      setToast("Governed query completed.");
    }
  }

  function submitQuery(event: FormEvent) {
    event.preventDefault();
    void runQuery();
  }

  function copySql() {
    void navigator.clipboard.writeText(displayedResult.sql);
    setToast("SQL copied to clipboard.");
  }

  function downloadResult() {
    downloadJson(
      {
        question: query,
        ...displayedResult,
      },
      `${displayedResult.runId}.json`,
    );
    setToast("Run artifact downloaded.");
  }

  function handleFiles(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    if (!files.length) return;
    setUploadFiles(files);
    setSourceProfile(null);
    setSemanticReviewed(false);
    setSemanticValidated(false);
    setSemanticDraft({
      ...INITIAL_SEMANTIC_DRAFT,
      description: `One governed business record represented by data uploaded to ${activeDomain.name}.`,
      owner: activeDomain.owner,
    });
  }

  async function profileFiles() {
    if (!uploadFiles.length) return;
    setIsProfiling(true);
    try {
      const profile = await profileSourceFiles(uploadFiles);
      setSourceProfile(profile);
      setUploadStep(2);
    } catch (error) {
      setToast(
        error instanceof Error
          ? error.message
          : "Could not inspect the source files.",
      );
    } finally {
      setIsProfiling(false);
    }
  }

  async function validateUploadSemantic() {
    if (!semanticReviewed) return;
    const requiredFields = [
      semanticDraft.entity,
      semanticDraft.description,
      semanticDraft.owner,
      semanticDraft.grain,
      semanticDraft.primaryKey,
    ];
    const metricsValid =
      semanticDraft.metrics.length > 0 &&
      semanticDraft.metrics.every(
        (metric) =>
          metric.name.trim() &&
          metric.description.trim() &&
          metric.expression.trim(),
      );
    if (
      requiredFields.some((value) => !value.trim()) ||
      !metricsValid ||
      !semanticDraft.dimensions.length ||
      semanticDraft.dimensions.some((value) => !value.trim())
    ) {
      setSemanticValidated(false);
      setToast("Complete the entity, grain, owner, and metric contract first.");
      return;
    }
    setSemanticValidated(true);
    setToast(
      "Draft fields checked. Publication will verify the physical and semantic contracts.",
    );
  }

  async function publishUpload() {
    if (!semanticReviewed || !semanticValidated || !uploadFiles.length) return;
    const totalBytes = uploadFiles.reduce((sum, file) => sum + file.size, 0);
    const payload = new FormData();
    uploadFiles.forEach((file) => payload.append("files", file));
    payload.append("domain_id", activeDomain.id);
    payload.append("reviewed", "true");
    payload.append("reviewed_by", "local-workspace");
    payload.append(
      "semantic_contract",
      JSON.stringify({
        ...semanticDraft,
        reviewed: true,
        version: 1,
      }),
    );

    let publication: ReturnType<typeof publicationOutcome>;
    try {
      const response = await fetch("/api/studio/upload", {
        method: "POST",
        body: payload,
      });
      publication = publicationOutcome(await response.json(), response.ok);
      if (!publication.published) {
        setToast(publication.detail);
        return;
      }
    } catch (error) {
      setToast(
        error instanceof Error
          ? error.message
          : "Publication failed. Retry when the backend is available.",
      );
      return;
    }

    setUploadedSources((current) => [
      {
        id: publication.sourceId || crypto.randomUUID(),
        domainId: activeDomain.id,
        name:
          uploadFiles.length === 1
            ? uploadFiles[0].name
            : `${uploadFiles[0].name} + ${uploadFiles.length - 1}`,
        type: uploadFiles
          .map((file) => file.name.split(".").pop()?.toUpperCase() ?? "FILE")
          .filter((value, index, list) => list.indexOf(value) === index)
          .join(" · "),
        size: formatBytes(totalBytes),
        tables: uploadFiles.length,
        rows: "Profiled",
        status: "Ready",
      },
      ...current,
    ]);
    setDomains((current) =>
      current.map((domain) =>
        domain.id === activeDomain.id
          ? {
              ...domain,
              sourceCount: domain.sourceCount + 1,
              status: "ready",
            }
          : domain,
      ),
    );
    setUploadOpen(false);
    setUploadStep(1);
    setUploadFiles([]);
    setSemanticReviewed(false);
    setSemanticValidated(false);
    setToast(publication.detail);
  }

  async function selectRun(run: RunRecord) {
    if (isRunning) {
      setToast("Cancel or finish the current run before replaying history.");
      return;
    }
    const epoch = ++selectionEpochRef.current;
    setActiveDomainId(run.domainId);
    setQuery(run.question);
    setActiveView("ask");
    if (run.isDemo) {
      setResult(DEMO_RESULT);
      setToast("Offline demo selected.");
      return;
    }
    try {
      const response = await fetch(
        `/api/studio/runs?run_id=${encodeURIComponent(run.id)}&domain_id=${encodeURIComponent(run.domainId)}`,
      );
      const payload = (await response.json()) as {
        run: QueryResult;
        detail?: string;
        data_version?: string;
      };
      if (!response.ok) throw new Error(payload.detail ?? "Saved run unavailable.");
      if (epoch !== selectionEpochRef.current) return;
      setResult(payload.run);
      setStreamState(null);
      setToast(
        `Saved run replayed${payload.data_version ? ` · data version ${payload.data_version}` : ""}.`,
      );
    } catch (error) {
      if (epoch !== selectionEpochRef.current) return;
      setResult({
        ...EMPTY_LIVE_RESULT,
        runId: run.id,
        status: "failed",
        detail: error instanceof Error ? error.message : "Saved run unavailable.",
      });
    }
  }

  function selectDomain(domain: DataDomain, view: View = "overview") {
    if (isRunning) {
      setToast("Cancel or finish the current run before switching data domains.");
      return;
    }
    selectionEpochRef.current++;
    setResult(EMPTY_LIVE_RESULT);
    setStreamState(null);
    setActiveDomainId(domain.id);
    setDomainMenuOpen(false);
    setActiveView(view);
    setQuery(
      domain.isSample
        ? EXAMPLE_QUESTIONS[0]
        : "Ask a governed question about this data domain",
    );
    setToast(`${domain.name} is now the active data domain.`);
  }

  async function createDomain(input: {
    name: string;
    description: string;
    owner: string;
  }) {
    if (isRunning) {
      setToast("Cancel or finish the current run before creating a data domain.");
      return;
    }
    let created: DataDomain = {
      id: `domain_${crypto.randomUUID().replaceAll("-", "")}`,
      name: input.name,
      slug: input.name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-+|-+$/g, ""),
      description: input.description,
      owner: input.owner || "Workspace admin",
      status: "draft",
      isSample: false,
      sourceCount: 0,
      runCount: 0,
    };
    try {
      const response = await fetch("/api/studio/domains", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(input),
      });
      const payload = (await response.json()) as {
        domain?: DataDomain;
        detail?: string;
      };
      if (!response.ok || !payload.domain) {
        throw new Error(payload.detail ?? "Data domain storage unavailable.");
      }
      created = payload.domain;
    } catch (error) {
      setToast(
        error instanceof Error
          ? error.message
          : "Could not save the data domain.",
      );
      return;
    }
    selectionEpochRef.current++;
    setResult(EMPTY_LIVE_RESULT);
    setStreamState(null);
    setDomains((current) => [...current, created]);
    setActiveDomainId(created.id);
    setCreateDomainOpen(false);
    setActiveView("sources");
    setToast(`${created.name} created. Add its first governed data source.`);
  }

  return {
    activeView,
    setActiveView,
    mobileMenuOpen,
    setMobileMenuOpen,
    theme,
    toggleTheme,
    navigationRef,
    domainMenuRef,
    menuButtonRef,
    domainButtonRef,
    connection,
    query,
    setQuery,
    isRunning,
    runStage,
    useStreaming,
    setUseStreaming,
    streamState,
    cancelStreamRun,
    displayedResult,
    selectedEntity,
    setSelectedEntity,
    semanticTab,
    setSemanticTab,
    entityFilter,
    setEntityFilter,
    filteredEntities,
    activeEntity,
    toast,
    setToast,
    domains,
    activeDomain,
    domainMenuOpen,
    setDomainMenuOpen,
    createDomainOpen,
    setCreateDomainOpen,
    uploadOpen,
    setUploadOpen,
    settingsOpen,
    setSettingsOpen,
    uploadStep,
    setUploadStep,
    uploadFiles,
    isProfiling,
    sourceProfile,
    semanticReviewed,
    setSemanticReviewed,
    semanticValidated,
    setSemanticValidated,
    semanticDraft,
    setSemanticDraft,
    uploadedSources,
    activeDomainSources,
    activeDomainRuns,
    filteredRuns,
    runFilter,
    setRunFilter,
    fileInputRef,
    runQuery,
    submitQuery,
    copySql,
    downloadResult,
    handleFiles,
    profileFiles,
    validateUploadSemantic,
    publishUpload,
    selectRun,
    selectDomain,
    createDomain,
  };
}
