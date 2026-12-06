import { cn, Icon, PageHeader } from "../shared-ui";
import type { DataDomain, View } from "../types";

export function DomainsView({
  domains,
  activeDomainId,
  sourceCounts,
  selectDomain,
  createDomain,
}: {
  domains: DataDomain[];
  activeDomainId: string;
  sourceCounts: Record<string, number>;
  selectDomain: (domain: DataDomain, view?: View) => void;
  createDomain: () => void;
}) {
  return (
    <div className="page domains-page">
      <PageHeader
        eyebrow="GOVERNED CONTEXT"
        title="Data Domains"
        description="Create isolated business contexts, then add each domain’s sources, semantic definitions, policies, and analytical history."
        action={
          <button className="primary-button" onClick={createDomain}>
            <span>
              <Icon value="＋" />
            </span>{" "}
            New data domain
          </button>
        }
      />

      <section className="domain-hero panel">
        <div>
          <h2>A clear context for every answer</h2>
          <p>
            Start with a data domain. Keep its sources, business definitions,
            and analysis together, from the first upload to the final answer.
          </p>
        </div>
        <div className="domain-flow" aria-label="Data domain workflow">
          {[
            ["01", "Create domain"],
            ["02", "Add sources"],
            ["03", "Review semantics"],
            ["04", "Ask with evidence"],
          ].map(([index, label], itemIndex) => (
            <span key={label}>
              <i>{index}</i>
              <strong>{label}</strong>
              {itemIndex < 3 && <b>→</b>}
            </span>
          ))}
        </div>
      </section>

      <div className="domain-grid">
        {domains.map((domain) => {
          const sourceCount = Math.max(
            domain.isSample ? 1 : 0,
            domain.sourceCount,
            sourceCounts[domain.id] ?? 0,
          );
          return (
            <article
              className={cn(
                "domain-card",
                domain.id === activeDomainId && "active",
              )}
              key={domain.id}
            >
              <div className="domain-card-top">
                <span
                  className={cn("domain-card-icon", domain.isSample && "sample")}
                >
                  <Icon value={domain.isSample ? "▦" : "◎"} />
                </span>
                <div>
                  <div className="domain-card-labels">
                    {domain.id === activeDomainId && (
                      <span className="status-pill success">
                        <Icon value="✓" /> Active
                      </span>
                    )}
                    {domain.isSample && (
                      <span className="status-pill neutral">Sample</span>
                    )}
                  </div>
                  <h2>{domain.name}</h2>
                  <code>{domain.slug}</code>
                </div>
              </div>
              <p>{domain.description}</p>
              <div className="domain-card-stats">
                <span>
                  <strong>{sourceCount}</strong>
                  <small>Sources</small>
                </span>
                <span>
                  <strong>{domain.isSample ? 15 : "—"}</strong>
                  <small>Entities</small>
                </span>
                <span>
                  <strong>{domain.isSample ? 11 : "—"}</strong>
                  <small>Metrics</small>
                </span>
                <span>
                  <strong>
                    {domain.isSample
                      ? "82/82"
                      : domain.status === "ready"
                        ? "Published"
                        : "Draft"}
                  </strong>
                  <small>Contract</small>
                </span>
              </div>
              <footer>
                <span>
                  Owner <strong>{domain.owner}</strong>
                </span>
                <button
                  className={
                    domain.id === activeDomainId
                      ? "secondary-button"
                      : "primary-button"
                  }
                  onClick={() => selectDomain(domain)}
                >
                  {domain.id === activeDomainId
                    ? "Open active domain →"
                    : "Select domain →"}
                </button>
              </footer>
            </article>
          );
        })}

        <button className="domain-create-card" onClick={createDomain}>
          <span>
            <Icon value="＋" />
          </span>
          <strong>Create another data domain</strong>
          <p>Start with a clean semantic and governance boundary.</p>
        </button>
      </div>
    </div>
  );
}
