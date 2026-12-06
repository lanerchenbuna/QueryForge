import { EXAMPLE_QUESTIONS } from "../sample-catalog";
import { cn, Icon, MetricCard } from "../shared-ui";
import type { ConnectionState, DataDomain, RunRecord } from "../types";

export function OverviewView({
  domain,
  query,
  setQuery,
  runQuery,
  openSources,
  openSemantic,
  openAsk,
  openRuns,
  connection,
  runs,
}: {
  domain: DataDomain;
  query: string;
  setQuery: (value: string) => void;
  runQuery: (value?: string) => Promise<void>;
  openSources: () => void;
  openSemantic: () => void;
  openAsk: () => void;
  openRuns: () => void;
  connection: ConnectionState;
  runs: RunRecord[];
}) {
  if (!domain.isSample) {
    return (
      <div className="page page-overview">
        <section className="hero-panel domain-onboarding-hero">
          <div className="hero-copy">
            <div className="eyebrow">
              <span className="pulse-dot" />
              ACTIVE DATA DOMAIN
            </div>
            <h1>
              {domain.name}
              <span>Build its trusted analytical language.</span>
            </h1>
            <p>
              This domain is isolated from every other business context.
              {domain.status === "ready"
                ? "Its published data and semantic contract are ready for governed analysis."
                : "Complete the source and semantic contract steps to activate governed analysis."}
            </p>
            <div className="onboarding-actions">
              <button
                className="primary-button"
                onClick={domain.status === "ready" ? openAsk : openSources}
              >
                {domain.status === "ready"
                  ? "Ask & Analyze →"
                  : "Add domain data →"}
              </button>
              <button className="secondary-button" onClick={openSemantic}>
                Open semantic studio
              </button>
            </div>
          </div>
          <div className="domain-readiness">
            <span className="panel-kicker">ACTIVATION PATH</span>
            {[
              ["Data domain created", true],
              ["Source profiled", domain.sourceCount > 0],
              ["Semantic contract reviewed", domain.status === "ready"],
              ["Execution connector ready", domain.status === "ready"],
            ].map(([label, complete], index) => (
              <div key={String(label)} className={cn(complete && "complete")}>
                <span>{complete ? "✓" : index + 1}</span>
                <strong>{label}</strong>
              </div>
            ))}
          </div>
        </section>
        <section className="metric-grid" aria-label="Domain metrics">
          <MetricCard
            label="Connected sources"
            value={String(domain.sourceCount)}
            detail="Scoped to this domain"
            trend={domain.sourceCount ? "Profiled" : "Action required"}
            icon="▦"
            onClick={openSources}
          />
          <MetricCard
            label="Semantic entities"
            value="—"
            detail="Count not loaded"
            trend="Domain isolated"
            icon="⌘"
            onClick={openSemantic}
          />
          <MetricCard
            label="Business metrics"
            value="—"
            detail="Count not loaded"
            trend="No borrowed meaning"
            icon="ƒ"
            onClick={openSemantic}
          />
          <MetricCard
            label="Contract status"
            value={domain.status === "ready" ? "Published" : "Draft"}
            detail={
              domain.status === "ready"
                ? "Executable version available"
                : "Blocking until published"
            }
            trend="Safe by default"
            icon="◇"
            onClick={openSemantic}
          />
        </section>
        <section className="panel domain-empty-panel">
          <span className="domain-card-icon">D</span>
          <div>
            <span className="panel-kicker">NEXT BEST ACTION</span>
            <h2>
              {domain.status === "ready"
                ? "Ask a governed question"
                : domain.sourceCount
                  ? "Finish the semantic contract"
                  : "Upload the first domain-owned source"}
            </h2>
            <p>
              QueryForge will profile physical structure, propose a semantic
              draft, require an owner review, and publish data plus meaning
              atomically.
            </p>
          </div>
          <button
            className="primary-button"
            onClick={
              domain.status === "ready"
                ? openAsk
                : domain.sourceCount
                  ? openSemantic
                  : openSources
            }
          >
            {domain.status === "ready" ? "Ask & Analyze →" : "Continue setup →"}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="page page-overview">
      <section className="hero-panel">
        <div className="hero-copy">
          <div className="eyebrow">
            <span className="pulse-dot" />
            SEMANTIC LAYER ONLINE
          </div>
          <h1>
            Turn your data into trusted answers
            <span>Inspect every decision</span>
          </h1>
          <p>
            <strong>{domain.name}</strong> is the selected sample domain. Ask
            questions with governed metrics, reviewed Join Paths, and a read
            only SQL policy.
          </p>
          <form
            className="hero-query"
            onSubmit={(event) => {
              event.preventDefault();
              void runQuery();
            }}
          >
            <span className="query-spark">
              <Icon value="✦" />
            </span>
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              aria-label="Ask a data question"
              placeholder="Ask a question about your data…"
            />
            <div className="query-shortcut">
              <kbd>⌘</kbd>
              <kbd>↵</kbd>
            </div>
            <button type="submit">Run query</button>
          </form>
          <div className="hero-suggestions">
            <span>Try:</span>
            {EXAMPLE_QUESTIONS.slice(1, 4).map((item) => (
              <button key={item} onClick={() => void runQuery(item)}>
                {item}
              </button>
            ))}
          </div>
        </div>
        <div className="hero-orbit" aria-hidden="true">
          <div className="orbit-ring ring-one" />
          <div className="orbit-ring ring-two" />
          <div className="orbit-core">
            <span>82</span>
            <small>contracts</small>
          </div>
          <span className="orbit-node node-a">SQL</span>
          <span className="orbit-node node-b">METRIC</span>
          <span className="orbit-node node-c">POLICY</span>
          <span className="orbit-node node-d">QA</span>
        </div>
      </section>

      <section className="metric-grid" aria-label="Workspace metrics">
        <MetricCard
          label="Queryable records"
          value="370,762"
          detail="15 governed tables"
          trend="+100% synthetic"
          icon="▦"
          onClick={openSources}
        />
        <MetricCard
          label="Semantic entities"
          value="15"
          detail="30 relationships"
          trend="7 Join Paths"
          icon="⌘"
          onClick={openSemantic}
        />
        <MetricCard
          label="Business metrics"
          value="11"
          detail="6 analytical domains"
          trend="100% owned"
          icon="ƒ"
          onClick={openSemantic}
        />
        <MetricCard
          label="Contract health"
          value="82/82"
          detail="0 blocking failures"
          trend="No drift"
          icon="✓"
          onClick={openSemantic}
        />
      </section>

      <section className="overview-grid">
        <div className="panel engagement-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">ENGAGEMENT</span>
              <h2>Watch hours by genre</h2>
            </div>
            <div className="segmented small">
              <span className="caption-4">30 day sample</span>
            </div>
          </div>
          <div className="chart-summary">
            <strong>9,570.8</strong>
            <span>governed watch hours</span>
            <em>↗ 12.4%</em>
          </div>
          <div className="area-chart" aria-label="Watch hours trend">
            <div className="chart-grid-line line-25" />
            <div className="chart-grid-line line-50" />
            <div className="chart-grid-line line-75" />
            {[42, 48, 45, 59, 54, 69, 63, 76, 72, 85, 81, 94].map(
              (height, index) => (
                <span
                  key={index}
                  className="area-bar"
                  style={{ height: `${height}%` }}
                />
              ),
            )}
          </div>
          <div className="chart-axis">
            <span>Jun 24</span>
            <span>Jul 01</span>
            <span>Jul 08</span>
            <span>Jul 15</span>
            <span>Jul 22</span>
          </div>
          <div className="chart-legend">
            <span>
              <i className="legend-primary" /> Watch hours
            </span>
            <span>
              <i className="legend-secondary" /> Completion rate
            </span>
          </div>
        </div>

        <div className="panel contract-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">GOVERNANCE</span>
              <h2>Semantic contract</h2>
            </div>
            <button className="text-button" onClick={openSemantic}>
              Open studio →
            </button>
          </div>
          <div className="contract-score">
            <div className="score-ring">
              <span>100</span>
              <small>score</small>
            </div>
            <div>
              <strong>Production ready</strong>
              <p>All blocking semantic and physical checks passed.</p>
            </div>
          </div>
          <div className="contract-checks">
            {[
              ["Metric definitions", "11 / 11"],
              ["Relationship integrity", "30 / 30"],
              ["Governed Join Paths", "7 / 7"],
              ["Quality & ownership", "34 / 34"],
            ].map(([label, value]) => (
              <div key={label}>
                <span className="check-mark">✓</span>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          <div className="contract-footer">
            <span>Last validated 4 minutes ago</span>
            <span className="status-pill success">NO DRIFT</span>
          </div>
        </div>
      </section>

      <section className="overview-grid lower">
        <div className="panel recent-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">RECENT ACTIVITY</span>
              <h2>Governed runs</h2>
            </div>
            <button className="text-button" onClick={openRuns}>
              View all →
            </button>
          </div>
          <div className="activity-list">
            {runs.slice(0, 4).map((run) => (
              <button
                key={run.id}
                className="activity-row"
                onClick={() => void runQuery(run.question)}
              >
                <span
                  className={cn(
                    "activity-icon",
                    run.status === "Blocked" && "blocked",
                  )}
                >
                  {run.status === "Blocked" ? "!" : "✓"}
                </span>
                <span className="activity-question">
                  <strong>{run.question}</strong>
                  <small>
                    {run.id} · {run.model}
                    {run.isDemo ? " · DEMO" : ""}
                  </small>
                </span>
                <span className="activity-meta">
                  <strong>{run.duration}</strong>
                  <small>{run.time}</small>
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="panel platform-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">RUNTIME</span>
              <h2>Platform health</h2>
            </div>
            <span
              className={cn(
                "status-pill",
                connection === "live" ? "success" : "neutral",
              )}
            >
              {connection === "live" ? "LIVE" : "DEMO"}
            </span>
          </div>
          <div className="runtime-stack">
            {[
              ["Semantic layer", "Healthy", "82 checks"],
              ["SQL policy", "Enforced", "Read-only"],
              ["Data freshness", "Current", "4 min ago"],
              [
                "Model gateway",
                connection === "live" ? "Connected" : "Demo",
                "Auto",
              ],
            ].map(([label, value, detail]) => (
              <div className="runtime-row" key={label}>
                <span className="runtime-symbol">
                  <Icon value="◆" />
                </span>
                <span>
                  <strong>{label}</strong>
                  <small>{detail}</small>
                </span>
                <b>{value}</b>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
