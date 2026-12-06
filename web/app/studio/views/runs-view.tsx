import { useState } from "react";
import { cn, Icon, PageHeader } from "../shared-ui";
import type { RunRecord } from "../types";

export function RunsView({
  runs,
  allRuns,
  filter,
  setFilter,
  selectRun,
  downloadResult,
}: {
  runs: RunRecord[];
  /** All runs of the active domain, unfiltered, for the honest summary. */
  allRuns: RunRecord[];
  filter: "All" | "Passed" | "Blocked";
  setFilter: (filter: "All" | "Passed" | "Blocked") => void;
  selectRun: (run: RunRecord) => void;
  downloadResult: () => void;
}) {
  const [search, setSearch] = useState("");
  const visibleRuns = runs.filter((run) =>
    `${run.question} ${run.id}`
      .toLowerCase()
      .includes(search.toLowerCase().trim()),
  );
  const passed = allRuns.filter((run) => run.status === "Passed").length;
  const blocked = allRuns.filter((run) => run.status === "Blocked").length;
  // Summary is computed from stored runs; nothing is scaled up or estimated.
  const summary: Array<[string, string, string]> = [
    [
      "Runs on record",
      String(allRuns.length),
      `${allRuns.filter((run) => run.isDemo).length} labelled demo`,
    ],
    [
      "Pass rate",
      allRuns.length ? `${((passed / allRuns.length) * 100).toFixed(1)}%` : "—",
      `${passed} success of ${allRuns.length}`,
    ],
    ["Policy blocks", String(blocked), "Blocked runs remain visible"],
    ["Median latency", "—", "Not yet measured"],
  ];

  return (
    <div className="page">
      <PageHeader
        eyebrow="AUDITABILITY"
        title="Run History"
        description="Every route, semantic match, policy decision, SQL candidate, and quality result is preserved as evidence."
        action={
          <button className="secondary-button" onClick={downloadResult}>
            ↓ Export history
          </button>
        }
      />

      <div className="run-summary-grid">
        {summary.map(([label, value, detail]) => (
          <div className="run-summary-card" key={label}>
            <span>{label}</span>
            <strong>{value}</strong>
            <small>{detail}</small>
          </div>
        ))}
      </div>

      <section className="panel runs-panel">
        <div className="runs-toolbar">
          <div className="segmented">
            {(["All", "Passed", "Blocked"] as const).map((item) => (
              <button
                key={item}
                className={cn(filter === item && "active")}
                aria-pressed={filter === item}
                onClick={() => setFilter(item)}
              >
                {item}
              </button>
            ))}
          </div>
          <label className="table-search wide">
            <span>
              <Icon value="⌕" />
            </span>
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              aria-label="Search run history"
              placeholder="Search questions or run IDs…"
            />
          </label>
          <span className="caption-5">
            {visibleRuns.length} of {allRuns.length} runs
          </span>
        </div>
        <div className="runs-table">
          <div className="runs-table-head">
            <span>Status</span>
            <span>Question</span>
            <span>Model</span>
            <span>Rows</span>
            <span>Duration</span>
            <span>When</span>
            <span />
          </div>
          {visibleRuns.map((run) => (
            <button
              className="runs-table-row"
              key={run.id}
              onClick={() => selectRun(run)}
            >
              <span>
                <span
                  className={cn(
                    "status-pill",
                    run.status === "Passed"
                      ? "success"
                      : run.status === "Failed" ||
                          run.status === "Blocked" ||
                          run.status === "Cancelled"
                        ? "danger"
                        : "neutral",
                  )}
                >
                  {run.status}
                </span>
                {run.isDemo ? (
                  <span className="status-pill neutral" data-provenance="demo">
                    DEMO
                  </span>
                ) : null}
              </span>
              <span className="run-question-cell">
                <strong>{run.question}</strong>
                <code>{run.id}</code>
              </span>
              <span>{run.model}</span>
              <span className="mono">{run.rows}</span>
              <span className="mono">{run.duration}</span>
              <span>{run.time}</span>
              <span>→</span>
            </button>
          ))}
        </div>
        {visibleRuns.length === 0 && (
          <div className="empty-state" role="status">
            <Icon value="↺" />
            <h3>
              {allRuns.length
                ? "No matching runs"
                : "Your analysis history starts here"}
            </h3>
            <p>
              {allRuns.length
                ? "Try another question, run ID or status filter."
                : "Run an analysis in Ask & Analyze to keep its evidence here."}
            </p>
            {allRuns.length > 0 && (
              <button
                className="secondary-button"
                onClick={() => {
                  setSearch("");
                  setFilter("All");
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
