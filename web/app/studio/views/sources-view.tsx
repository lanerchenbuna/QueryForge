import { useState } from "react";
import { TABLES } from "../sample-catalog";
import { cn, Icon, PageHeader } from "../shared-ui";
import type { DataDomain, UploadedSource } from "../types";

export function SourcesView({
  domain,
  uploadedSources,
  openUpload,
  openSemantic,
}: {
  domain: DataDomain;
  uploadedSources: UploadedSource[];
  openUpload: () => void;
  openSemantic: () => void;
}) {
  const [tableSearch, setTableSearch] = useState("");
  const visibleTables = TABLES.filter((row) =>
    row[0].toLowerCase().includes(tableSearch.toLowerCase().trim()),
  );
  return (
    <div className="page">
      <PageHeader
        eyebrow="DATA FOUNDATION"
        title={`${domain.name} · Data Sources`}
        description="Sources are isolated inside the active data domain and can publish only with a reviewed semantic contract."
        action={
          <button className="primary-button" onClick={openUpload}>
            <span>
              <Icon value="＋" />
            </span>{" "}
            Add data source
          </button>
        }
      />

      <div className={cn("source-summary-grid", !domain.isSample && "single")}>
        {domain.isSample && (
          <div className="source-feature-card">
            <div className="source-card-header">
              <span className="source-logo sqlite">SQL</span>
              <div>
                <span className="status-pill success">ACTIVE</span>
                <h3>Anime Streaming</h3>
                <p>SQLite · synthetic product analytics</p>
              </div>
            </div>
            <div className="source-stats">
              <div>
                <span>Tables</span>
                <strong>15</strong>
              </div>
              <div>
                <span>Rows</span>
                <strong>370,762</strong>
              </div>
              <div>
                <span>Size</span>
                <strong>33.4 MB</strong>
              </div>
              <div>
                <span>Last profile</span>
                <strong>Bundled sample</strong>
              </div>
            </div>
            <div className="source-contract-row">
              <span className="check-mark">✓</span>
              <span>
                <strong>Semantic model published</strong>
                <small>15 entities · 11 metrics · 82/82 checks</small>
              </span>
              <button onClick={openSemantic}>Inspect →</button>
            </div>
          </div>
        )}

        <button className="add-source-card" onClick={openUpload}>
          <span className="add-source-icon">
            <Icon value="＋" />
          </span>
          <strong>
            {domain.isSample
              ? "Connect another source"
              : "Add the first domain source"}
          </strong>
          <p>CSV or Parquet</p>
          <span className="tiny-label">SEMANTICS REQUIRED</span>
        </button>
      </div>

      {!domain.isSample && uploadedSources.length === 0 && (
        <section className="panel domain-source-empty">
          <span className="domain-card-icon">D</span>
          <div>
            <span className="panel-kicker">EMPTY DOMAIN</span>
            <h2>No data has entered {domain.name}</h2>
            <p>
              Upload files here to profile them inside this domain. QueryForge
              will not borrow entities or metrics from the Anime Streaming
              sample.
            </p>
          </div>
          <button className="primary-button" onClick={openUpload}>
            Upload domain data →
          </button>
        </section>
      )}

      {uploadedSources.length > 0 && (
        <section className="panel uploaded-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">NEWLY PUBLISHED</span>
              <h2>Your uploaded sources</h2>
            </div>
          </div>
          <div className="uploaded-source-grid">
            {uploadedSources.map((source) => (
              <div className="uploaded-source-card" key={source.id}>
                <span className="source-logo file">↑</span>
                <div>
                  <strong>{source.name}</strong>
                  <span>
                    {source.type} · {source.size}
                  </span>
                </div>
                <span
                  className={`status-pill ${source.status === "Ready" ? "success" : "neutral"}`}
                >
                  {source.status}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <div className={cn("sources-layout", !domain.isSample && "domain-only")}>
        {domain.isSample && (
          <section className="panel table-inventory">
            <div className="panel-heading">
              <div>
                <span className="panel-kicker">PHYSICAL MODEL</span>
                <h2>Table inventory</h2>
              </div>
              <div className="table-search">
                <span>
                  <Icon value="⌕" />
                </span>
                <input
                  value={tableSearch}
                  onChange={(event) => setTableSearch(event.target.value)}
                  placeholder="Filter tables…"
                  aria-label="Filter tables"
                />
              </div>
            </div>
            <div className="data-table">
              <div className="data-table-head four">
                <span>Table</span>
                <span>Rows</span>
                <span>Role</span>
                <span>Semantic coverage</span>
              </div>
              {visibleTables.map(([table, rows, role, coverage]) => (
                <div className="data-table-row four" key={table}>
                  <span className="table-name">
                    <i>{role === "Fact" ? "F" : "D"}</i>
                    <strong>{table}</strong>
                  </span>
                  <span className="mono">{rows}</span>
                  <span>
                    <span
                      className={cn(
                        "type-pill",
                        role === "Fact" ? "fact" : "dimension",
                      )}
                    >
                      {role}
                    </span>
                  </span>
                  <span className="coverage-cell">
                    <i>
                      <b style={{ width: "100%" }} />
                    </i>
                    {coverage}
                  </span>
                </div>
              ))}
              {visibleTables.length === 0 && (
                <div className="empty-state" role="status">
                  <Icon value="⌕" />
                  <h3>No matching tables</h3>
                  <p>Try a table name such as anime or watch.</p>
                  <button
                    className="secondary-button"
                    onClick={() => setTableSearch("")}
                  >
                    Clear search
                  </button>
                </div>
              )}
              <button className="table-more" onClick={openSemantic}>
                Explore all 15 semantic entities →
              </button>
            </div>
          </section>
        )}

        <aside className="panel pipeline-panel">
          <div className="panel-heading">
            <div>
              <span className="panel-kicker">PUBLICATION PIPELINE</span>
              <h2>Atomic by design</h2>
            </div>
          </div>
          <div className="pipeline-steps">
            {[
              ["01", "Upload", "Bytes accepted and fingerprinted"],
              ["02", "Profile", "Columns and sample values inspected"],
              ["03", "Review semantics", "Owner confirms business meaning"],
              ["04", "Validate", "Blocking contracts enforced"],
              ["05", "Publish", "Data + semantics commit together"],
            ].map(([index, label, detail], itemIndex) => (
              <div className="pipeline-step" key={label}>
                <span>{index}</span>
                <div>
                  <strong>{label}</strong>
                  <small>{detail}</small>
                </div>
                {itemIndex < 4 && <i />}
              </div>
            ))}
          </div>
          <div className="pipeline-note">
            <span>!</span>
            <p>
              If any semantic or quality check fails, no data is published and
              no watermark advances.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
