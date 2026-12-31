import { useEffect, useRef, useState } from "react";
import { ENTITIES, GRAPH_LINKS, JOIN_PATHS, METRICS } from "../sample-catalog";
import { cn, Icon, PageHeader } from "../shared-ui";
import type { DataDomain, Entity, SemanticTab } from "../types";

export function SemanticView({
  domain,
  hasSources,
  openUpload,
  tab,
  setTab,
  entityFilter,
  setEntityFilter,
  filteredEntities,
  selectedEntity,
  selectEntity,
  activeEntity,
  toast,
  openAsk,
}: {
  domain: DataDomain;
  hasSources: boolean;
  openUpload: () => void;
  tab: SemanticTab;
  setTab: (tab: SemanticTab) => void;
  entityFilter: string;
  setEntityFilter: (value: string) => void;
  filteredEntities: Entity[];
  selectedEntity: string;
  selectEntity: (name: string) => void;
  activeEntity: Entity;
  toast: (message: string) => void;
  openAsk: () => void;
}) {
  const [metricSearch, setMetricSearch] = useState("");
  const [graphZoom, setGraphZoom] = useState(1);
  const graphViewportRef = useRef<HTMLDivElement>(null);

  function fitGraph() {
    const width = graphViewportRef.current?.clientWidth;
    if (width) setGraphZoom(Math.min(1, Math.max(0.5, (width - 16) / 860)));
  }

  useEffect(() => {
    const viewport = graphViewportRef.current;
    if (!viewport) return;
    const observer = new ResizeObserver(() => {
      setGraphZoom(Math.min(1, Math.max(0.5, (viewport.clientWidth - 16) / 860)));
    });
    observer.observe(viewport);
    return () => observer.disconnect();
  }, [tab, domain.id]);

  const visibleMetrics = METRICS.filter((metric) =>
    `${metric.label} ${metric.entity} ${metric.name}`
      .toLowerCase()
      .includes(metricSearch.toLowerCase().trim()),
  );
  const sampleEditNotice =
    "The bundled sample is read only. Author changes in the semantic YAML or upload a source to review its contract.";

  if (!domain.isSample) {
    const published = domain.status === "ready";
    return (
      <div className="page semantic-page">
        <PageHeader
          eyebrow="DOMAIN SEMANTICS"
          title={`${domain.name} · Semantic Studio`}
          description="Review this domain’s business meaning during source onboarding. Its contract stays with its published data."
          action={
            <button className="secondary-button" onClick={openUpload}>
              <Icon value="＋" /> Add data source
            </button>
          }
        />
        <section className="panel semantic-empty-state">
          <span className="semantic-empty-icon">
            <Icon value="⌘" />
          </span>
          <div>
            <span className={cn("status-pill", published ? "success" : "neutral")}>
              {published ? "Published" : "Review required"}
            </span>
            <h2>
              {published
                ? "Your published contract is ready for analysis"
                : hasSources
                  ? "Complete the source and semantic review"
                  : "Start with this domain’s own data"}
            </h2>
            <p>
              {published
                ? "Ask questions against this domain’s published data, or add another source to review its entity, grain, dimensions and metrics."
                : "Upload CSV or Parquet, inspect its columns, and review the business entity, grain, owner, sensitivity and metrics before publishing."}
            </p>
            <p>
              Review source contracts in the upload wizard. Author complete
              relationships, time rules and units in the semantic YAML.
            </p>
          </div>
          <button
            className="primary-button"
            onClick={published ? openAsk : openUpload}
          >
            {published ? "Ask & Analyze" : "Open source onboarding"}
            <Icon value="→" />
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="page semantic-page">
      <PageHeader
        eyebrow="BUSINESS MEANING"
        title={`${domain.name} · Semantic Studio`}
        description="Model entities, metrics, relationships, and safe Join Paths before any analytical query can run."
        action={
          <div className="header-action-group">
            <button className="secondary-button" disabled title={sampleEditNotice}>
              ↓ Export YAML
            </button>
            <button
              className="primary-button success-button"
              onClick={() =>
                toast(
                  "You are viewing the bundled sample model. Its status is separate from live run evidence.",
                )
              }
            >
              Sample model
            </button>
          </div>
        }
      />

      <div className="semantic-health-strip">
        <div className="health-score-mini">
          <strong>86</strong>
          <span>/86</span>
        </div>
        <div>
          <strong>Semantic contract healthy</strong>
          <p>
            All metric, grain, relationship, ownership, sensitivity, and
            physical checks pass.
          </p>
        </div>
        <div className="semantic-health-metrics">
          <span>
            <strong>15</strong> entities
          </span>
          <span>
            <strong>30</strong> relationships
          </span>
          <span>
            <strong>11</strong> metrics
          </span>
          <span>
            <strong>7</strong> Join Paths
          </span>
        </div>
        <span className="status-pill success">NO DRIFT</span>
      </div>

      <div className="semantic-tabs">
        <button
          className={cn(tab === "graph" && "active")}
          aria-pressed={tab === "graph"}
          onClick={() => setTab("graph")}
        >
          Relationship graph
        </button>
        <button
          className={cn(tab === "metrics" && "active")}
          aria-pressed={tab === "metrics"}
          onClick={() => setTab("metrics")}
        >
          Metric catalog <span>11</span>
        </button>
        <button
          className={cn(tab === "paths" && "active")}
          aria-pressed={tab === "paths"}
          onClick={() => setTab("paths")}
        >
          Governed Join Paths <span>7</span>
        </button>
      </div>

      {tab === "graph" && (
        <div className="semantic-workbench">
          <aside className="entity-browser">
            <div className="workbench-header">
              <div>
                <span className="panel-kicker">ENTITIES</span>
                <strong>Business model</strong>
              </div>
              <button aria-label="Add entity" disabled title={sampleEditNotice}>
                <Icon value="＋" />
              </button>
            </div>
            <label className="entity-search">
              <span>
                <Icon value="⌕" />
              </span>
              <input
                value={entityFilter}
                onChange={(event) => setEntityFilter(event.target.value)}
                aria-label="Find an entity"
                placeholder="Find an entity…"
              />
            </label>
            <div className="entity-list">
              {filteredEntities.map((entity) => (
                <button
                  key={entity.name}
                  className={cn(
                    "entity-list-item",
                    entity.name === selectedEntity && "active",
                  )}
                  onClick={() => selectEntity(entity.name)}
                >
                  <span className={cn("entity-type-dot", entity.kind)} />
                  <span>
                    <strong>{entity.label}</strong>
                    <small>{entity.table}</small>
                  </span>
                  <em>{entity.dimensions}</em>
                </button>
              ))}
            </div>
            {filteredEntities.length === 0 && (
              <div className="empty-state" role="status">
                <h3>No matching entities</h3>
                <p>Try a business or table name.</p>
              </div>
            )}
            <div className="entity-legend">
              <span>
                <i className="entity-type-dot dimension" /> Dimension
              </span>
              <span>
                <i className="entity-type-dot fact" /> Fact
              </span>
              <span>
                <i className="entity-type-dot bridge" /> Bridge
              </span>
            </div>
          </aside>

          <section className="graph-stage">
            <div className="graph-toolbar">
              <div>
                <span className="caption-4">Sample relationship map</span>
              </div>
              <div>
                <button
                  aria-label="Zoom out"
                  onClick={() =>
                    setGraphZoom((zoom) => Math.max(0.5, zoom - 0.1))
                  }
                  disabled={graphZoom <= 0.5}
                >
                  <Icon value="−" />
                </button>
                <span className="caption-5" aria-live="polite">
                  {Math.round(graphZoom * 100)}%
                </span>
                <button
                  aria-label="Zoom in"
                  onClick={() =>
                    setGraphZoom((zoom) => Math.min(1.5, zoom + 0.1))
                  }
                  disabled={graphZoom >= 1.5}
                >
                  <Icon value="＋" />
                </button>
                <button aria-label="Fit graph" onClick={fitGraph}>
                  <Icon value="⌗" />
                </button>
              </div>
            </div>
            <div className="graph-scroll" ref={graphViewportRef}>
              <div
                className="graph-canvas"
                style={{ transform: `scale(${graphZoom})` }}
              >
                <div className="graph-domain domain-content">CONTENT</div>
                <div className="graph-domain domain-engagement">ENGAGEMENT</div>
                <div className="graph-domain domain-commerce">COMMERCE</div>
                {GRAPH_LINKS.map((link, index) => (
                  <span
                    className="graph-link"
                    key={index}
                    style={{
                      left: link.x,
                      top: link.y,
                      width: link.width,
                      transform: `rotate(${link.angle}deg)`,
                    }}
                  />
                ))}
                {ENTITIES.map((entity) => (
                  <button
                    className={cn(
                      "graph-node",
                      entity.kind,
                      entity.name === selectedEntity && "selected",
                    )}
                    key={entity.name}
                    style={{ left: entity.x, top: entity.y }}
                    onClick={() => selectEntity(entity.name)}
                  >
                    <span className="graph-node-icon">
                      {entity.kind === "fact"
                        ? "F"
                        : entity.kind === "bridge"
                          ? "B"
                          : "D"}
                    </span>
                    <span>
                      <strong>{entity.label}</strong>
                      <small>{entity.table}</small>
                    </span>
                    {entity.metrics > 0 && <em>{entity.metrics}</em>}
                  </button>
                ))}
              </div>
            </div>
          </section>

          <aside className="entity-inspector">
            <div className="inspector-top">
              <span className={cn("entity-badge", activeEntity.kind)}>
                {activeEntity.kind.toUpperCase()}
              </span>
            </div>
            <h2>{activeEntity.label}</h2>
            <code>{activeEntity.table}</code>
            <p>
              Governed {activeEntity.kind} entity owned by {activeEntity.owner}.
            </p>
            <div className="inspector-section">
              <span className="panel-kicker">CONTRACT</span>
              <label>
                <span>Owner</span>
                <input value={activeEntity.owner} readOnly />
              </label>
              <label>
                <span>Grain</span>
                <input value={activeEntity.grain} readOnly />
              </label>
              <label>
                <span>Sensitivity</span>
                <select defaultValue="internal" disabled title={sampleEditNotice}>
                  <option>public</option>
                  <option>internal</option>
                  <option>restricted</option>
                </select>
              </label>
            </div>
            <div className="inspector-section">
              <div className="inspector-section-heading">
                <span className="panel-kicker">DIMENSIONS</span>
                <button
                  disabled
                  title={sampleEditNotice}
                  aria-label="Add dimension"
                >
                  <Icon value="＋" />
                </button>
              </div>
              {[
                ["Primary key", activeEntity.grain.split(" + ")[0]],
                ["Display name", `${activeEntity.name}_name`],
                ["Event date", "date_key"],
              ].map(([label, field]) => (
                <div className="field-row" key={label}>
                  <span>
                    <strong>{label}</strong>
                    <code>{field}</code>
                  </span>
                  <button
                    disabled
                    title={sampleEditNotice}
                    aria-label="Edit dimension"
                  >
                    <Icon value="···" />
                  </button>
                </div>
              ))}
            </div>
            <div className="inspector-section compact">
              <div>
                <span>Metrics</span>
                <strong>{activeEntity.metrics}</strong>
              </div>
              <div>
                <span>Dimensions</span>
                <strong>{activeEntity.dimensions}</strong>
              </div>
              <div>
                <span>Quality rules</span>
                <strong>4</strong>
              </div>
            </div>
            <button
              className="save-entity-button"
              disabled
              title={sampleEditNotice}
            >
              Sample model is read only
            </button>
          </aside>
        </div>
      )}

      {tab === "metrics" && (
        <div className="metric-catalog">
          <div className="catalog-toolbar">
            <label className="entity-search">
              <span>
                <Icon value="⌕" />
              </span>
              <input
                value={metricSearch}
                onChange={(event) => setMetricSearch(event.target.value)}
                aria-label="Search metrics"
                placeholder="Search metrics…"
              />
            </label>

            <button
              className="secondary-button"
              disabled
              title={sampleEditNotice}
            >
              <Icon value="＋" /> New metric
            </button>
          </div>
          {visibleMetrics.length === 0 && (
            <div className="empty-state" role="status">
              <Icon value="⌕" />
              <h3>No matching metrics</h3>
              <p>Try revenue, watch or an entity name.</p>
              <button
                className="secondary-button"
                onClick={() => setMetricSearch("")}
              >
                Clear search
              </button>
            </div>
          )}
          <div className="metric-catalog-grid">
            {visibleMetrics.map((metric) => (
              <article className="metric-definition-card" key={metric.name}>
                <div className="metric-definition-top">
                  <span className="metric-function">
                    <Icon value="ƒ" />
                  </span>
                  <div>
                    <h3>{metric.label}</h3>
                    <code>{metric.name}</code>
                  </div>
                  <span className="status-pill success">VALID</span>
                </div>
                <p>{metric.description}</p>
                <div className="metric-expression">
                  <span>{metric.aggregation}</span>
                  <code>{metric.expression}</code>
                </div>
                <footer>
                  <span>
                    Entity <strong>{metric.entity}</strong>
                  </span>
                  <button
                    onClick={() => {
                      selectEntity(metric.entity);
                      setTab("graph");
                    }}
                  >
                    Inspect entity →
                  </button>
                </footer>
              </article>
            ))}
          </div>
        </div>
      )}

      {tab === "paths" && (
        <div className="join-paths-panel">
          <div className="join-paths-intro">
            <div>
              <span className="panel-kicker">Cardinality safety</span>
              <h2>Only reviewed paths reach SQL generation</h2>
              <p>
                Each path declares its hop sequence and cardinality so the agent
                cannot invent joins or silently duplicate facts.
              </p>
            </div>
            <button
              className="secondary-button"
              disabled
              title={sampleEditNotice}
            >
              <Icon value="＋" /> Define Join Path
            </button>
          </div>
          <div className="join-paths-list">
            {JOIN_PATHS.map((path) => (
              <article className="join-path-row" key={path.name}>
                <span className="join-path-icon">↝</span>
                <div className="join-path-name">
                  <strong>{path.label}</strong>
                  <code>{path.name}</code>
                </div>
                <div className="path-flow">
                  {path.steps.map((step, index) => (
                    <span key={step}>
                      <b>{step}</b>
                      {index < path.steps.length - 1 && <i>→</i>}
                    </span>
                  ))}
                </div>
                <span className="hop-count">{path.hops} hops</span>
                <span className="status-pill success">{path.risk}</span>
                <button
                  aria-label={`Edit ${path.label}`}
                  disabled
                  title={sampleEditNotice}
                >
                  <Icon value="···" />
                </button>
              </article>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
