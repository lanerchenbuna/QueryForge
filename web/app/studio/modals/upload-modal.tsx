import type { ChangeEvent, RefObject } from "react";
import type { SourceProfile } from "../../lib/source-profile";
import { useDialog } from "../../lib/use-dialog";
import { cn, formatBytes, Icon } from "../shared-ui";
import type { DataDomain, SemanticDraft } from "../types";

export function UploadModal({
  domain,
  step,
  files,
  isProfiling,
  sourceProfile,
  reviewed,
  validated,
  semanticDraft,
  setSemanticDraft,
  resetValidation,
  fileInputRef,
  close,
  handleFiles,
  profileFiles,
  setStep,
  setReviewed,
  validateSemantic,
  publishUpload,
}: {
  domain: DataDomain;
  step: number;
  files: File[];
  isProfiling: boolean;
  sourceProfile: SourceProfile | null;
  reviewed: boolean;
  validated: boolean;
  semanticDraft: SemanticDraft;
  setSemanticDraft: (
    value: SemanticDraft | ((current: SemanticDraft) => SemanticDraft),
  ) => void;
  resetValidation: () => void;
  fileInputRef: RefObject<HTMLInputElement | null>;
  close: () => void;
  handleFiles: (event: ChangeEvent<HTMLInputElement>) => void;
  profileFiles: () => Promise<void>;
  setStep: (step: number) => void;
  setReviewed: (value: boolean) => void;
  validateSemantic: () => Promise<void>;
  publishUpload: () => Promise<void>;
}) {
  const totalBytes = files.reduce((sum, file) => sum + file.size, 0);
  const dialogRef = useDialog(close);

  return (
    <div className="modal-backdrop" role="presentation" ref={dialogRef}>
      <div
        className="modal upload-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="upload-title"
      >
        <div className="modal-header">
          <div>
            <span className="panel-kicker">GOVERNED INGESTION</span>
            <h2 id="upload-title">Add a data source</h2>
            <p>
              Destination: <strong>{domain.name}</strong> · Data cannot publish
              without reviewed business meaning.
            </p>
          </div>
          <button className="modal-close" onClick={close} aria-label="Close">
            <Icon value="×" />
          </button>
        </div>

        <div className="upload-stepper">
          {[
            ["1", "Upload"],
            ["2", "Profile"],
            ["3", "Semantic contract"],
          ].map(([number, label], index) => (
            <button
              key={label}
              className={cn(
                step === index + 1 && "active",
                step > index + 1 && "complete",
              )}
              onClick={() => {
                if (index === 0 || files.length) setStep(index + 1);
              }}
            >
              <span>{step > index + 1 ? "✓" : number}</span>
              {label}
            </button>
          ))}
        </div>

        {step === 1 && (
          <div className="upload-step-content">
            <button
              className="drop-zone"
              onClick={() => fileInputRef.current?.click()}
            >
              <span className="upload-cloud">↑</span>
              <strong>Choose CSV or Parquet files</strong>
              <p>Browse files · up to 25 MB per file</p>
              <span className="browse-button">Choose files</span>
            </button>
            <input
              ref={fileInputRef}
              className="visually-hidden"
              type="file"
              multiple
              accept=".csv,.parquet"
              onChange={handleFiles}
            />
            {files.length > 0 && (
              <div className="selected-files">
                {files.map((file) => (
                  <div key={`${file.name}-${file.size}`}>
                    <span className="file-kind">
                      {file.name.split(".").pop()?.slice(0, 3).toUpperCase()}
                    </span>
                    <span>
                      <strong>{file.name}</strong>
                      <small>{formatBytes(file.size)}</small>
                    </span>
                    <span className="check-mark">✓</span>
                  </div>
                ))}
              </div>
            )}
            <div className="upload-modal-footer">
              <span>
                {files.length
                  ? `${files.length} file(s) · ${formatBytes(totalBytes)}`
                  : "No files selected"}
              </span>
              <button
                className="primary-button"
                disabled={!files.length || isProfiling}
                onClick={() => void profileFiles()}
              >
                {isProfiling ? "Profiling…" : "Profile files →"}
              </button>
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="upload-step-content profile-content">
            <div className="profile-success">
              <span>✓</span>
              <div>
                <strong>Source sample inspected</strong>
                <p>
                  CSV fields and bounded sample values are shown below. Keys and
                  business definitions require review; publication performs full
                  validation.
                </p>
              </div>
            </div>
            <div className="profile-stats-grid">
              <div>
                <span>Detected tables</span>
                <strong>{Math.max(files.length, 1)}</strong>
              </div>
              <div>
                <span>Sample rows</span>
                <strong>{sourceProfile?.sampledRows ?? 0}</strong>
              </div>
              <div>
                <span>Observed columns</span>
                <strong>{sourceProfile?.columns.length ?? 0}</strong>
              </div>
              <div>
                <span>Quality warnings</span>
                <strong className="warning-text">
                  {sourceProfile?.warnings.length ?? 0}
                </strong>
              </div>
            </div>
            <div className="profile-table-preview">
              <div>
                <span>Column</span>
                <span>Type</span>
                <span>Semantic role</span>
                <span>Quality</span>
              </div>
              {(sourceProfile?.columns ?? []).map((column, rowIndex) => (
                <div key={`${column.name}-${rowIndex}`}>
                  {[
                    column.name,
                    column.type,
                    "Unreviewed",
                    `${column.nulls} empty in sample`,
                  ].map((cell, index) => (
                    <span key={index}>{cell}</span>
                  ))}
                </div>
              ))}
            </div>
            {sourceProfile?.warnings.map((warning) => (
              <p key={warning}>{warning}</p>
            ))}
            <div className="upload-modal-footer">
              <button className="secondary-button" onClick={() => setStep(1)}>
                ← Back
              </button>
              <button className="primary-button" onClick={() => setStep(3)}>
                Review semantic draft →
              </button>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="upload-step-content semantic-review-content">
            <div className="mandatory-banner">
              <span>!</span>
              <div>
                <strong>Semantic review is mandatory</strong>
                <p>
                  Publish stays locked until entity grain, dimensions, metrics,
                  ownership, and quality rules pass validation.
                </p>
              </div>
            </div>
            <div className="semantic-draft-grid">
              <div className="semantic-draft-form">
                <label>
                  <span>Entity name</span>
                  <input
                    value={semanticDraft.entity}
                    onChange={(event) => {
                      setSemanticDraft((current) => ({
                        ...current,
                        entity: event.target.value,
                      }));
                      setReviewed(false);
                      resetValidation();
                    }}
                  />
                </label>
                <label>
                  <span>Business description</span>
                  <textarea
                    rows={3}
                    value={semanticDraft.description}
                    onChange={(event) => {
                      setSemanticDraft((current) => ({
                        ...current,
                        description: event.target.value,
                      }));
                      setReviewed(false);
                      resetValidation();
                    }}
                  />
                </label>
                <div className="form-pair">
                  <label>
                    <span>Owner</span>
                    <input
                      value={semanticDraft.owner}
                      onChange={(event) => {
                        setSemanticDraft((current) => ({
                          ...current,
                          owner: event.target.value,
                        }));
                        setReviewed(false);
                        resetValidation();
                      }}
                    />
                  </label>
                  <label>
                    <span>Grain</span>
                    <input
                      value={semanticDraft.grain}
                      onChange={(event) => {
                        setSemanticDraft((current) => ({
                          ...current,
                          grain: event.target.value,
                        }));
                        setReviewed(false);
                        resetValidation();
                      }}
                    />
                  </label>
                </div>
                <div className="form-pair">
                  <label>
                    <span>Primary key</span>
                    <input
                      value={semanticDraft.primaryKey}
                      onChange={(event) => {
                        setSemanticDraft((current) => ({
                          ...current,
                          primaryKey: event.target.value,
                        }));
                        setReviewed(false);
                        resetValidation();
                      }}
                    />
                  </label>
                  <label>
                    <span>Sensitivity</span>
                    <select
                      value={semanticDraft.sensitivity}
                      onChange={(event) => {
                        setSemanticDraft((current) => ({
                          ...current,
                          sensitivity: event.target
                            .value as SemanticDraft["sensitivity"],
                        }));
                        setReviewed(false);
                        resetValidation();
                      }}
                    >
                      <option>public</option>
                      <option>internal</option>
                      <option>restricted</option>
                    </select>
                  </label>
                </div>
              </div>
              <div className="semantic-draft-summary">
                <span className="panel-kicker">GENERATED CONTRACT</span>
                <div>
                  <span>Entity</span>
                  <strong>1</strong>
                </div>
                <div>
                  <span>Dimensions</span>
                  <strong>{semanticDraft.dimensions.length}</strong>
                </div>
                <div>
                  <span>Draft metrics</span>
                  <strong>{semanticDraft.metrics.length}</strong>
                </div>
              </div>
              <label>
                <span>Dimensions (comma separated column names)</span>
                <input
                  value={semanticDraft.dimensions.join(", ")}
                  onChange={(event) => {
                    setSemanticDraft((current) => ({
                      ...current,
                      dimensions: event.target.value
                        .split(",")
                        .map((value) => value.trim()),
                    }));
                    setReviewed(false);
                    resetValidation();
                  }}
                />
              </label>
              <p>
                Review every metric. Expressions must use qualified table.column
                references; the publication table is derived from the business
                entity name.
              </p>
              {semanticDraft.metrics.map((metric, index) => (
                <fieldset key={index} className="semantic-contract-fields">
                  <legend>Metric {index + 1}</legend>
                  {(["name", "description", "expression"] as const).map(
                    (field) => (
                      <label key={field}>
                        <span>{field}</span>
                        <input
                          aria-label={`Metric ${index + 1} ${field}`}
                          value={metric[field]}
                          onChange={(event) => {
                            setSemanticDraft((current) => ({
                              ...current,
                              metrics: current.metrics.map((item, i) =>
                                i === index
                                  ? { ...item, [field]: event.target.value }
                                  : item,
                              ),
                            }));
                            setReviewed(false);
                            resetValidation();
                          }}
                        />
                      </label>
                    ),
                  )}
                  <label>
                    <span>Aggregation</span>
                    <select
                      aria-label={`Metric ${index + 1} aggregation`}
                      value={metric.aggregation}
                      onChange={(event) => {
                        setSemanticDraft((current) => ({
                          ...current,
                          metrics: current.metrics.map((item, i) =>
                            i === index
                              ? {
                                  ...item,
                                  aggregation: event.target
                                    .value as SemanticDraft["metrics"][number]["aggregation"],
                                }
                              : item,
                          ),
                        }));
                        setReviewed(false);
                        resetValidation();
                      }}
                    >
                      <option>count</option>
                      <option>sum</option>
                      <option>ratio</option>
                    </select>
                  </label>
                  <button
                    className="secondary-button"
                    disabled={semanticDraft.metrics.length < 2}
                    onClick={() => {
                      setSemanticDraft((current) => ({
                        ...current,
                        metrics: current.metrics.filter((_, i) => i !== index),
                      }));
                      setReviewed(false);
                      resetValidation();
                    }}
                  >
                    Remove metric
                  </button>
                </fieldset>
              ))}
              <button
                className="secondary-button"
                onClick={() => {
                  setSemanticDraft((current) => ({
                    ...current,
                    metrics: [
                      ...current.metrics,
                      {
                        name: "",
                        description: "",
                        aggregation: "count",
                        expression: "",
                      },
                    ],
                  }));
                  setReviewed(false);
                  resetValidation();
                }}
              >
                Add metric
              </button>
            </div>
            <label className="review-checkbox">
              <input
                type="checkbox"
                checked={reviewed}
                onChange={(event) => {
                  setReviewed(event.target.checked);
                  if (!event.target.checked) {
                    resetValidation();
                  }
                }}
              />
              <span>
                <strong>I reviewed the business meaning and grain</strong>
                <small>
                  The owner confirms these definitions are safe for analytical
                  use.
                </small>
              </span>
            </label>
            <div className="validation-row">
              <button
                className="secondary-button"
                disabled={!reviewed}
                onClick={() => void validateSemantic()}
              >
                {validated ? "✓ Draft fields checked" : "Check draft fields"}
              </button>
              <div>
                <span
                  className={cn("validation-light", validated && "passed")}
                />
                {validated
                  ? "Draft fields checked; publication validation pending"
                  : "Validation required"}
              </div>
            </div>
            <div className="upload-modal-footer">
              <button className="secondary-button" onClick={() => setStep(2)}>
                ← Back
              </button>
              <button
                className="primary-button success-button"
                disabled={!reviewed || !validated}
                onClick={() => void publishUpload()}
              >
                Publish data + semantics
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
