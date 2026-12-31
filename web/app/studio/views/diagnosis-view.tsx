import type { readDiagnosis } from "../../lib/change-diagnosis";

type Diagnosis = NonNullable<ReturnType<typeof readDiagnosis>>;
const numbers = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const signed = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2, signDisplay: "exceptZero" });

export function DiagnosisView({ diagnosis }: { diagnosis: Diagnosis }) {
  const { current, baseline, delta, percent, findings, sources } = diagnosis;
  const anomalyLabel =
    diagnosis.anomaly === null
      ? "Insufficient history"
      : diagnosis.anomaly
        ? "Flagged"
        : "Not flagged";

  return (
    <section className="change-diagnosis" aria-label="Monthly change diagnosis">
      <div className="diagnosis-header">
        <h2>Monthly change · {diagnosis.metric}</h2>
        <div className="diagnosis-badges">
          <span className="status-pill neutral">
            Period coverage · {diagnosis.coverage}
          </span>
          <span className={diagnosis.anomaly ? "status-pill demo" : "status-pill neutral"}>
            Anomaly · {anomalyLabel}
          </span>
        </div>
      </div>

      {diagnosis.directionConflict && (
        <div className="diagnosis-warning" role="status">
          <strong>Premise check</strong>
          <span>The observed direction differs from the question.</span>
        </div>
      )}

      <div className="answer-highlights diagnosis-kpis">
        <div>
          <span>Baseline</span>
          <strong>{numbers.format(baseline)}</strong>
        </div>
        <div>
          <span>Current</span>
          <strong>{numbers.format(current)}</strong>
        </div>
        <div>
          <span>Change</span>
          <strong>
            {signed.format(delta)} ·{" "}
            {percent === null ? "Rate undefined" : signed.format(percent) + "%"}
          </strong>
        </div>
      </div>

      <ol className="diagnosis-findings">
        {findings.map(({ kind, statement, refs }, index) => (
          <li key={index}>
            <span className="finding-kind">{kind.replaceAll("_", " ")}</span>
            <p>
              {statement}{" "}
              {refs.map((id) => {
                const source = sources.findIndex((item) => item.id === id);
                return (
                  <a
                    key={id}
                    className="citation-chip"
                    href={"#source-" + id}
                    title={sources[source].kind}
                    onClick={() => {
                      const detail = document.getElementById("source-" + id);
                      if (detail instanceof HTMLDetailsElement) detail.open = true;
                    }}
                  >
                    [{source + 1}]
                  </a>
                );
              })}
            </p>
          </li>
        ))}
      </ol>

      {(diagnosis.assumptions.length > 0 || diagnosis.limitations.length > 0) && (
        <details className="diagnosis-accordion">
          <summary>Assumptions and limitations</summary>
          <div className="diagnosis-notes">
            {[...diagnosis.assumptions, ...diagnosis.limitations].map((line, i) => (
              <p key={i}>{line}</p>
            ))}
          </div>
        </details>
      )}

      <div className="diagnosis-sources">
        <h3>Supporting evidence</h3>
        {sources.map(({ id, kind, payload }, i) => (
          <details key={id} id={"source-" + id} className="diagnosis-accordion">
            <summary>
              <span className="citation-chip">[{i + 1}]</span>
              <strong>{kind.replaceAll("_", " ")}</strong>
              <code>{id}</code>
            </summary>
            <pre>{JSON.stringify(payload, null, 2)}</pre>
          </details>
        ))}
      </div>
    </section>
  );
}
