import {
  extractRunDetail,
  extractRunText,
  isFailureStatus,
  normalizeRunStatus,
  type RunMode,
  type RunStatus,
} from "../lib/run-status";
import {
  streamEvidence,
  streamRunDetail,
  streamRunStatus,
  type StreamRunState,
} from "../lib/run-stream";
import { expectsDiagnosis, readDiagnosis } from "../lib/change-diagnosis";
import type { DataDomain, QueryResult } from "./types";

/**
 * Live response protocol.
 *
 * Business status comes from the payload (never from the HTTP code) and the
 * result carries live provenance. Missing rows/columns and blocked/failed
 * statuses produce an empty, explicitly failed result — live failures must
 * never fall back to demo data.
 */
export function normalizeQueryResult(
  payload: Record<string, unknown>,
): QueryResult {
  const status = normalizeRunStatus(payload.status);
  if (status === "success" && expectsDiagnosis(payload) && !readDiagnosis(payload)) {
    return liveFailureResult("blocked", "The returned diagnosis has incomplete or unresolved evidence.", payload);
  }
  const explanation = String(payload.explanation ?? payload.message ?? "").trim();
  const detail = extractRunDetail(payload);
  const planText = extractRunText(payload);
  const columns = Array.isArray(payload.columns)
    ? payload.columns.map(String)
    : [];
  const rows = Array.isArray(payload.rows)
    ? payload.rows.map((row) =>
        Array.isArray(row)
          ? row.map((cell) =>
              typeof cell === "number" ? cell : String(cell ?? ""),
            )
          : [],
      )
    : [];
  const runId = String(payload.run_id ?? payload.runId ?? "").trim();

  const hasRowShape =
    Array.isArray(payload.rows) || Array.isArray(payload.columns);
  const failed = isFailureStatus(status) || !hasRowShape;
  const resolvedStatus: RunStatus = failed
    ? status === "success"
      ? "failed"
      : status
    : status;

  return {
    provenance: "live",
    mode: "live-request",
    status: resolvedStatus,
    runId: runId || "qf_live",
    explanation:
      explanation || "Live backend returned no explanation for this run.",
    planText,
    detail:
      detail || (hasRowShape ? "" : "Live response contained no rows or columns."),
    sql: typeof payload.sql === "string" ? payload.sql : "",
    columns: failed ? [] : columns,
    rows: failed ? [] : rows,
    rowCount: failed
      ? 0
      : Number(payload.row_count ?? payload.rowCount ?? rows.length),
    output: payload,
  };
}

/** Shown in live mode before the first real run: no live evidence yet. */
export const EMPTY_LIVE_RESULT: QueryResult = {
  provenance: "live",
  mode: "live-request",
  status: "planned",
  runId: "",
  explanation:
    "No live result yet. No run has been executed in this session — ask a governed question to produce a real result table.",
  planText: "",
  detail: "",
  sql: "",
  columns: [],
  rows: [],
  rowCount: 0,
  output: null,
};

/** A live failure or an unavailable backend, always with an honest reason. */
export function liveFailureResult(
  status: RunStatus,
  detail: string,
  output: Record<string, unknown> | null = null,
  mode: RunMode = "live-request",
): QueryResult {
  return {
    provenance: "live",
    mode,
    status,
    runId: "qf_live",
    explanation: "",
    planText: "",
    detail: detail || "Live request failed without an error detail.",
    sql: "",
    columns: [],
    rows: [],
    rowCount: 0,
    output,
  };
}

/** The governed request both transports send; the body is not transport-specific. */
export function queryRequestBody(
  question: string,
  domain?: DataDomain,
): Record<string, unknown> {
  return {
    question,
    ...(domain && !domain.isSample
      ? { domain_id: domain.id }
      : {
          database: "sample_data/anime_streaming/anime_streaming.sqlite",
          semantic_model_path: "sample_data/anime_streaming/semantic_model.yml",
          sql_policy_path: "sample_data/anime_streaming/sql_policy.yml",
        }),
    visualize: true,
    report: true,
    complexity_mode: "auto",
  };
}

/**
 * Merge the protocol outcome with the payload's own status.
 *
 * The terminal outcome is authoritative for *how the run ended*, so a payload
 * can only make the verdict more specific (a plan-only or blocked answer), never
 * better: an outcome of `cancelled`/`failed`/`partial` is never upgraded by a
 * payload that still says `success`.
 */
export function streamMergeStatus(
  payloadStatus: RunStatus,
  outcomeStatus: RunStatus,
): RunStatus {
  return outcomeStatus === "success" ? payloadStatus : outcomeStatus;
}

/**
 * Turn a consumed stream into a Studio run view.
 *
 * Everything here comes from received frames: the outcome from the single
 * terminal frame, rows/SQL/artifacts from that frame's `result` payload, and the
 * reason line from `streamRunDetail`. A stream that ended without a terminal
 * event therefore renders as a failure with the reason "stream ended without a
 * terminal event" — never as a passed run, and never with demo rows.
 */
export function streamQueryResult(state: StreamRunState): QueryResult {
  const terminal = state.terminal;
  const outcomeStatus = streamRunStatus(state);
  const payload = terminal?.result ?? null;
  const base = payload ? normalizeQueryResult(payload) : null;
  const status = base
    ? streamMergeStatus(base.status, outcomeStatus)
    : outcomeStatus;
  const detail = streamRunDetail(state);
  const failed = isFailureStatus(status);
  return {
    provenance: "live",
    mode: "live-stream",
    status,
    runId: terminal?.runId || state.runId || "qf_live",
    explanation: failed
      ? (base && isFailureStatus(base.status) && base.explanation) ||
        terminal?.message ||
        "The streamed run produced no result table. No demo rows were substituted."
      : base?.explanation || "Live stream returned a governed result.",
    planText: base?.planText ?? "",
    detail: failed ? base?.detail || detail || "" : detail,
    sql: failed ? "" : base?.sql ?? "",
    columns: failed ? [] : base?.columns ?? [],
    rows: failed ? [] : base?.rows ?? [],
    rowCount: failed ? 0 : base?.rowCount ?? 0,
    // The streamed facts (frames, tools, artifacts, violations) travel with the
    // result so the Trust Trace shows what the transport really did.
    output: { ...(base?.output ?? {}), event_stream: streamEvidence(state) },
  };
}
