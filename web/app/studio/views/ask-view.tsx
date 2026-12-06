import { useState, type FormEvent } from "react";
import {
  isFailureStatus,
  outcomeLabel,
  runModeLabel,
  statusLabel,
} from "../../lib/run-status";
import {
  EVENT_PROTOCOL_VERSION,
  streamObservability,
  type StreamRunState,
} from "../../lib/run-stream";
import {
  DEMO_TRUST_NOTICE,
  buildTrustTrace,
  trustEvidenceCount,
} from "../../lib/trust-trace";
import { EXAMPLE_QUESTIONS } from "../sample-catalog";
import { cn, Icon, PageHeader } from "../shared-ui";
import type {
  ConnectionState,
  DataDomain,
  QueryResult,
  RunRecord,
} from "../types";

/**
 * Frame-derived evidence of a streamed run.
 *
 * Every number is read from the consumed stream: the frame count, the tool and
 * artifact names seen in frames, the single terminal frame's outcome and
 * sequence, and the usage/latency summary that terminal frame carried. A stream
 * that produced no frames renders nothing, and a stream with no terminal frame
 * says so instead of reporting an outcome.
 */
function StreamEvidenceLine({ state }: { state: StreamRunState | null }) {
  if (!state || state.framesReceived === 0) return null;
  const usage = streamObservability(state);
  const terminal = state.terminal;
  return (
    <p
      className="answer-detail"
      data-observability="terminal-frame"
      data-terminal-outcome={terminal?.outcome ?? (terminal ? "unknown" : "none")}
    >
      Event stream: {state.framesReceived} frame(s),{" "}
      {terminal
        ? `terminal outcome ${outcomeLabel(terminal.outcome)} (sequence ${terminal.sequence})`
        : "no terminal frame received"}{" "}
      · {state.tools.length} tool name(s), {state.artifacts.length} artifact
      type(s)
      {usage
        ? ` · ${usage.modelCalls ?? 0} model call(s), ${usage.totalTokens ?? 0} token(s)`
        : " · no usage summary in the terminal frame"}
      {usage?.estimated ? " (partly estimated)" : ""}
      {usage && usage.endToEndMs !== null
        ? ` · end-to-end ${usage.endToEndMs} ms`
        : ""}
      {usage && !usage.priceTableConfigured
        ? " · cost not reported (no price table)"
        : ""}
    </p>
  );
}

export function AskView({
  domain,
  hasSources,
  query,
  setQuery,
  submitQuery,
  runQuery,
  isRunning,
  runStage,
  streaming,
  useStreaming,
  setUseStreaming,
  streamState,
  cancelStreamRun,
  result,
  copySql,
  downloadResult,
  runs,
  selectRun,
  connection,
}: {
  domain: DataDomain;
  hasSources: boolean;
  query: string;
  setQuery: (value: string) => void;
  submitQuery: (event: FormEvent) => void;
  runQuery: (value?: string) => Promise<void>;
  isRunning: boolean;
  runStage: number;
  /** True when the live transport in flight is the real SSE stream. */
  streaming: boolean;
  useStreaming: boolean;
  setUseStreaming: (value: boolean) => void;
  streamState: StreamRunState | null;
  cancelStreamRun: () => void;
  result: QueryResult;
  copySql: () => void;
  downloadResult: () => void;
  runs: RunRecord[];
  selectRun: (run: RunRecord) => void;
  connection: ConnectionState;
}) {
  const [chartMode, setChartMode] = useState<"bar" | "table">("bar");
  if (!domain.isSample && domain.status !== "ready") {
    return (
      <div className="page domain-analysis-page">
        <PageHeader
          eyebrow="DOMAIN ANALYSIS"
          title={`${domain.name} · Ask & Analyze`}
          description="Questions execute only against the active domain after its semantic contract and runtime connector are published."
          action={
            <span className="status-pill neutral">
              {hasSources ? "SEMANTICS REQUIRED" : "DATA REQUIRED"}
            </span>
          }
        />
        <section className="panel domain-analysis-lock">
          <div className="analysis-lock-visual">
            <span>
              <Icon value="✦" />
            </span>
            <i />
            <b>⌘</b>
            <i />
            <em>SQL</em>
          </div>
          <div>
            <span className="panel-kicker">SAFE BY DEFAULT</span>
            <h2>
              {hasSources
                ? "Publish the semantic contract to unlock questions"
                : "This domain needs data before it can answer"}
            </h2>
            <p>
              QueryForge will not fall back to the Anime Streaming sample or
              invent joins when this domain is incomplete. Domain context,
              meaning, policy, and evidence must travel together.
            </p>
            <div className="analysis-lock-checks">
              {[
                ["Domain selected", true],
                ["Source available", hasSources],
                ["Semantic contract published", false],
                ["Execution connector ready", false],
              ].map(([label, ready]) => (
                <span key={String(label)} className={cn(ready && "ready")}>
                  {ready ? "✓" : "○"} {label}
                </span>
              ))}
            </div>
          </div>
        </section>
      </div>
    );
  }

  const maxValue = Math.max(
    ...result.rows.map((row) => Number(row[1]) || 0),
    1,
  );

  // Trust Trace is rebuilt from the real backend artifacts of this run.
  const trustTrace = buildTrustTrace(result.output, result.provenance);
  const evidenceCount = trustEvidenceCount(trustTrace);

  return (
    <div className="ask-workspace">
      <aside className="conversation-rail">
        <button className="new-query-button" onClick={() => setQuery("")}>
          <span>
            <Icon value="＋" />
          </span>{" "}
          New analysis
        </button>
        <div className="conversation-label">RECENT</div>
        {runs.map((run) => (
          <button
            className="conversation-item"
            key={run.id}
            onClick={() => selectRun(run)}
          >
            <span>
              <Icon value="✦" />
            </span>
            <span>
              <strong>{run.question}</strong>
              <small>{run.isDemo ? `${run.time} · DEMO` : run.time}</small>
            </span>
          </button>
        ))}
        <div className="conversation-bottom">
          <span className="shield-icon">
            <Icon value="◆" />
          </span>
          <div>
            <strong>Governed mode</strong>
            <small>Semantic model required</small>
          </div>
        </div>
      </aside>

      <section className="analysis-canvas">
        <div className="analysis-header">
          <div>
            <div className="eyebrow">
              <span className="pulse-dot" />
              {connection === "live" ? "LIVE ANALYSIS" : "INTERACTIVE DEMO"}
            </div>
            <h1>Ask & Analyze</h1>
          </div>
          <div className="analysis-actions">
            <button className="secondary-button" onClick={downloadResult}>
              ↓ Export
            </button>
          </div>
        </div>

        <form className="ask-composer" onSubmit={submitQuery}>
          <span className="query-spark">
            <Icon value="✦" />
          </span>
          <textarea
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Ask a business question…"
            aria-label="Business question"
            rows={2}
          />
          <div className="composer-options">
            <span className="option-chip">{domain.name}</span>
            <span className="option-chip">Auto complexity</span>
            <span className="option-chip">Report on</span>
            {connection === "live" && (
              <button
                type="button"
                className={cn(
                  "option-chip option-chip-button",
                  useStreaming && "active",
                )}
                aria-pressed={useStreaming}
                data-transport={useStreaming ? "stream" : "request"}
                title={
                  useStreaming
                    ? "Live runs consume the real /ask/stream event protocol (SSE)."
                    : "Live runs use the single-response /ask request."
                }
                onClick={() => setUseStreaming(!useStreaming)}
                disabled={isRunning}
              >
                {useStreaming ? "SSE progress" : "Single response"}
              </button>
            )}
          </div>
          <button type="submit" disabled={isRunning || !query.trim()}>
            {isRunning ? "Running…" : "Run"}
            <span>↵</span>
          </button>
        </form>

        <div className="question-suggestions">
          {EXAMPLE_QUESTIONS.slice(1).map((item) => (
            <button key={item} onClick={() => void runQuery(item)}>
              {item}
            </button>
          ))}
        </div>

        {isRunning ? (
          streaming ? (
            <div
              className="run-progress-panel"
              data-progress="stream"
              data-event-protocol={EVENT_PROTOCOL_VERSION}
              data-stream-status={streamState?.status ?? "streaming"}
            >
              <div className="skeleton-lines" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <h2>Streaming a governed answer</h2>
              <p>
                Live frames from <code>POST /ask/stream</code> (event protocol v
                {EVENT_PROTOCOL_VERSION}
                {streamState?.headerProtocolVersion
                  ? `, header v${streamState.headerProtocolVersion}`
                  : ""}
                ). Every item below comes from a received frame — no progress is
                simulated.
              </p>
              <div className="run-frame-list">
                {streamState && streamState.items.length ? (
                  streamState.items.map((item) => (
                    <div
                      className="run-frame"
                      key={item.eventId || `${item.sequence}-${item.eventType}`}
                      data-event-type={item.eventType}
                      data-sequence={item.sequence}
                    >
                      <span>{item.sequence}</span>
                      <div>
                        <strong>{item.label}</strong>
                        <small>
                          {item.detail ||
                            `frame ${item.eventId || item.sequence}`}
                        </small>
                      </div>
                    </div>
                  ))
                ) : (
                  <div className="run-frame-empty" data-frame-count="0">
                    Waiting for the first frame — nothing is rendered until the
                    stream sends one.
                  </div>
                )}
              </div>
              <div className="run-frame-foot">
                <span data-frame-count={streamState?.framesReceived ?? 0}>
                  {streamState?.framesReceived ?? 0} frame(s) received
                  {streamState?.runId ? ` · ${streamState.runId}` : ""}
                </span>
                <button
                  type="button"
                  className="secondary-button"
                  data-action="cancel-run"
                  onClick={cancelStreamRun}
                >
                  ✕ Cancel run
                </button>
              </div>
              {streamState?.droppedProgressSuspected ? (
                <p className="run-frame-note" role="status" data-note="dropped">
                  Progress frames were dropped by stream backpressure (
                  {streamState.sequenceGaps} sequence gap(s)). The terminal
                  event is never dropped.
                </p>
              ) : null}
              {streamState?.violations.length ? (
                <p
                  className="run-frame-note danger"
                  role="status"
                  data-note="violations"
                >
                  Protocol violation: {streamState.violations.join(", ")}
                </p>
              ) : null}
            </div>
          ) : (
            <div
              className="run-progress-panel"
              data-progress={runStage === 0 ? "indeterminate" : "milestones"}
            >
              <div className="skeleton-lines" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <h2>Building a governed answer</h2>
              <p>
                {connection === "live"
                  ? "Running (live request)… stages advance on real request milestones."
                  : "Preparing demo evidence — this is not a live run."}
              </p>
              <div className="run-stage-list">
                {[
                  ["Resolve semantics", "Matched metrics, entities and grain"],
                  ["Plan Join Paths", "Selected reviewed relationships"],
                  ["Govern SQL", "AST policy and bounded preview"],
                  ["Validate answer", "Result quality and report artifacts"],
                ].map(([label, detail], index) => {
                  const number = index + 1;
                  return (
                    <div
                      className={cn(
                        "run-stage",
                        runStage === number && "active",
                        runStage > number && "complete",
                      )}
                      key={label}
                    >
                      <span>{runStage > number ? "✓" : number}</span>
                      <div>
                        <strong>{label}</strong>
                        <small>{detail}</small>
                      </div>
                      {runStage === number && <i />}
                    </div>
                  );
                })}
              </div>
            </div>
          )
        ) : (
          <>
            {isFailureStatus(result.status) ? (
              <article
                className="answer-card answer-card-failure"
                data-status={result.status}
                data-provenance={result.provenance}
              >
                <div className="answer-avatar">QF</div>
                <div className="answer-content">
                  <div className="answer-meta">
                    <strong>QueryForge</strong>
                    <span
                      className={cn(
                        "status-pill",
                        result.status === "failed" ||
                          result.status === "cancelled"
                          ? "danger"
                          : "neutral",
                      )}
                      data-run-status={result.status}
                    >
                      {result.runId
                        ? statusLabel(result.status).toUpperCase()
                        : "NO LIVE RUN YET"}
                    </span>
                    <span className="status-pill neutral" data-provenance="live">
                      LIVE
                    </span>
                    {result.runId ? (
                      <span
                        className="status-pill neutral"
                        data-run-mode={result.mode}
                        title={`Result produced by: ${runModeLabel(result.mode)}`}
                      >
                        {runModeLabel(result.mode).toUpperCase()}
                      </span>
                    ) : null}
                    <small>{result.runId}</small>
                  </div>
                  <p>
                    {result.explanation
                      ? result.explanation
                      : "This run produced no result table. No demo rows were substituted."}
                  </p>
                  {result.detail ? (
                    <p className="answer-detail" role="status">
                      {result.detail}
                    </p>
                  ) : null}
                  {result.mode === "live-stream" ? (
                    <StreamEvidenceLine state={streamState} />
                  ) : null}
                  {result.planText ? (
                    <pre className="answer-plan">
                      <code>{result.planText}</code>
                    </pre>
                  ) : null}
                  {result.sql ? (
                    <pre className="answer-plan">
                      <code>{result.sql}</code>
                    </pre>
                  ) : null}
                  <div className="answer-actions">
                    <button
                      className="secondary-button"
                      onClick={() => void runQuery()}
                      disabled={isRunning}
                    >
                      ↻ Retry live run
                    </button>
                  </div>
                </div>
              </article>
            ) : (
              <>
                <article className="answer-card">
                  <div className="answer-avatar">QF</div>
                  <div className="answer-content">
                    <div className="answer-meta">
                      <strong>QueryForge</strong>
                      <span className="status-pill success">GOVERNED</span>
                      {result.provenance === "demo" ? (
                        <span
                          className="status-pill demo"
                          data-provenance="demo"
                          title="Sample evidence, not produced by a live run"
                        >
                          DEMO
                        </span>
                      ) : null}
                      {result.runId ? (
                        <span
                          className="status-pill neutral"
                          data-run-mode={result.mode}
                          title={`Result produced by: ${runModeLabel(result.mode)}`}
                        >
                          {runModeLabel(result.mode).toUpperCase()}
                        </span>
                      ) : null}
                      <small>{result.runId}</small>
                    </div>
                    <p>{result.explanation}</p>
                    {result.mode === "live-stream" ? (
                      <StreamEvidenceLine state={streamState} />
                    ) : null}
                    <div className="answer-highlights">
                      <div>
                        <span>{result.columns[0] ?? "Column 1"}</span>
                        <strong>{String(result.rows[0]?.[0] ?? "—")}</strong>
                      </div>
                      <div>
                        <span>{result.columns[1] ?? "Column 2"}</span>
                        <strong>
                          {typeof result.rows[0]?.[1] === "number"
                            ? (result.rows[0][1] as number).toLocaleString()
                            : String(result.rows[0]?.[1] ?? "—")}
                        </strong>
                      </div>
                      <div>
                        <span>{result.columns[2] ?? "Column 3"}</span>
                        <strong>
                          {result.rows.length &&
                          result.rows.every(
                            (row) => typeof row[2] === "number",
                          )
                            ? Math.max(
                                ...result.rows.map(
                                  (row) => Number(row[2]) || 0,
                                ),
                              ).toLocaleString()
                            : "—"}
                        </strong>
                      </div>
                    </div>
                  </div>
                </article>

                {result.rows.length ? (
                  <div className="result-grid">
                    <section className="panel result-chart-panel">
                      <div className="panel-heading">
                        <div>
                          <span className="panel-kicker">
                            RESULT VISUALIZATION
                          </span>
                          <h2>
                            {result.columns[1] ?? "Value"} by{" "}
                            {result.columns[0] ?? "category"}
                          </h2>
                        </div>
                        <div className="segmented small">
                          <button
                            className={cn(chartMode === "bar" && "active")}
                            aria-pressed={chartMode === "bar"}
                            onClick={() => setChartMode("bar")}
                          >
                            Bar
                          </button>
                          <button
                            className={cn(chartMode === "table" && "active")}
                            aria-pressed={chartMode === "table"}
                            onClick={() => setChartMode("table")}
                          >
                            Table
                          </button>
                        </div>
                      </div>
                      {chartMode === "bar" ? (
                        <div className="horizontal-chart">
                          {result.rows.slice(0, 8).map((row, index) => {
                            const value = Number(row[1]) || 0;
                            return (
                              <div
                                className="horizontal-bar-row"
                                key={`${row[0]}-${index}`}
                              >
                                <span>{String(row[0])}</span>
                                <div>
                                  <i
                                    style={{
                                      width: `${(value / maxValue) * 100}%`,
                                    }}
                                  />
                                </div>
                                <strong>{value.toLocaleString()}</strong>
                              </div>
                            );
                          })}
                        </div>
                      ) : (
                        <div className="result-table-wrap">
                          <table className="result-data-table">
                            <caption className="sr-only">
                              Returned query results
                            </caption>
                            <thead>
                              <tr>
                                {result.columns.map((column, index) => (
                                  <th key={`${column}-${index}`} scope="col">
                                    {column}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {result.rows.map((row, index) => (
                                <tr key={index}>
                                  {row.map((value, column) => (
                                    <td key={column}>
                                      {value == null ? "NULL" : String(value)}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                      <div className="chart-footnote">
                        <span>
                          <i className="legend-primary" />{" "}
                          {result.columns[1] ?? "Value"}
                        </span>
                        <span>
                          {result.provenance === "demo"
                            ? "Demo sample data — not a live run"
                            : `${result.rowCount} rows returned by the live run`}
                        </span>
                      </div>
                    </section>

                    <section className="panel sql-panel">
                      <div className="panel-heading">
                        <div>
                          <span className="panel-kicker">GENERATED SQL</span>
                          <h2>Auditable query</h2>
                        </div>
                        <button className="copy-button" onClick={copySql}>
                          ⧉ Copy
                        </button>
                      </div>
                      <pre>
                        <code>{result.sql || "-- no SQL returned"}</code>
                      </pre>
                    </section>
                  </div>
                ) : null}

                <section className="panel result-table-panel">
                  <div className="panel-heading">
                    <div>
                      <span className="panel-kicker">
                        {result.provenance === "demo"
                          ? "DEMO ROWS"
                          : "REVIEWED ROWS"}
                      </span>
                      <h2>Query result</h2>
                    </div>
                    <span className="row-count">{result.rowCount} rows</span>
                  </div>
                  <div className="result-table-scroll">
                    <table>
                      <thead>
                        <tr>
                          {result.columns.map((column) => (
                            <th key={column}>{column}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {result.rows.map((row, index) => (
                          <tr key={index}>
                            {row.map((cell, cellIndex) => (
                              <td key={cellIndex}>
                                {typeof cell === "number"
                                  ? cell.toLocaleString()
                                  : cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {result.rows.length ? null : (
                      <p className="result-empty-note">
                        Empty result set returned by the live run — no demo rows
                        were substituted.
                      </p>
                    )}
                  </div>
                </section>
              </>
            )}
          </>
        )}
      </section>

      <aside className="trust-rail">
        <div className="trust-heading">
          <div>
            <span className="panel-kicker">TRUST TRACE</span>
            <strong>
              {result.provenance === "demo"
                ? "Sample walkthrough"
                : "Why this answer is safe"}
            </strong>
          </div>
          <span
            className={cn("trust-score", result.provenance === "demo" && "demo")}
            data-provenance={result.provenance}
            title={
              result.provenance === "demo"
                ? "Demo evidence — not from a live run"
                : `${evidenceCount} of ${trustTrace.rows.length} checks backed by run artifacts`
            }
          >
            {result.provenance === "demo"
              ? "DEMO"
              : `${evidenceCount}/${trustTrace.rows.length}`}
          </span>
        </div>

        {result.provenance === "demo" ? (
          <>
            <div className="trust-note demo" data-provenance="demo">
              <span>◇</span>
              <p>
                {DEMO_TRUST_NOTICE}
                <small>
                  Sample copy only — every score below is unevaluated.
                </small>
              </p>
            </div>
            <div className="trust-section">
              <span className="trust-section-label">DEMO EVIDENCE</span>
              {trustTrace.rows.map((row) => (
                <div
                  className="policy-check unevidenced"
                  key={row.label}
                  data-evidence={row.evidence}
                >
                  <span>○</span>
                  <strong>{row.label}</strong>
                  <small>{row.value}</small>
                </div>
              ))}
            </div>
            <div className="trust-section">
              <span className="trust-section-label">JOIN PATH · SAMPLE</span>
              <div className="mini-path">
                <span>Watch</span>
                <i>→</i>
                <span>Episode</span>
                <i>→</i>
                <span>Anime</span>
              </div>
              <div className="trust-note demo" data-provenance="demo">
                <span>◇</span>
                <p>
                  Sample path
                  <small>Not verified against a live run</small>
                </p>
              </div>
            </div>
            <div className="trust-section">
              <span className="trust-section-label">QUALITY · SAMPLE</span>
              <div className="quality-score">
                <div>
                  <strong>96</strong>
                  <span>/100</span>
                </div>
                <p>
                  Sample result quality
                  <small>Demo copy — no live evaluation was performed</small>
                </p>
              </div>
            </div>
          </>
        ) : (
          <div className="trust-section">
            <span className="trust-section-label">RUN EVIDENCE</span>
            {trustTrace.rows.map((row) => (
              <div
                className={cn("policy-check", !row.evidence && "unevidenced")}
                key={row.label}
                data-evidence={row.evidence}
              >
                <span>{row.evidence ? "✓" : "○"}</span>
                <strong>{row.label}</strong>
                <small>{row.value}</small>
              </div>
            ))}
            {evidenceCount === 0 ? (
              <div className="trust-note neutral">
                <span>○</span>
                <p>
                  Not evaluated
                  <small>
                    This run returned no policy, reflection or delivery
                    artifacts.
                  </small>
                </p>
              </div>
            ) : null}
          </div>
        )}
        <button className="trace-download" onClick={downloadResult}>
          ↓ Download complete run artifact
        </button>
      </aside>
    </div>
  );
}
