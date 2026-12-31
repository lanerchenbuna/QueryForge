/** Read planner findings and resolve their citations within this response only. */
type RecordValue = Record<string, unknown>;

function record(value: unknown): RecordValue | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as RecordValue)
    : null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value) && value.every((v) => typeof v === "string" && v.trim())
    ? value
    : [];
}

export function expectsDiagnosis(payload: RecordValue) {
  return record(payload.analysis_request)?.intent === "diagnose" ||
    Boolean(record(payload.answer)?.diagnosis);
}

export function readDiagnosis(payload: RecordValue | null | undefined) {
  if (!payload || payload.status !== "success") return null;
  const answer = record(payload.answer);
  const diagnosis = record(answer?.diagnosis);
  const pair = record(diagnosis?.comparison);
  const final = record(payload.final_answer);
  if (!diagnosis || !pair || final?.status !== "success" ||
      !Array.isArray(payload.evidence) || !Array.isArray(diagnosis.findings) ||
      !diagnosis.findings.length || typeof diagnosis.metric !== "string" ||
      (Array.isArray(payload.validation_problems) && payload.validation_problems.length)) return null;

  const { current, baseline, delta, percent_change: percent } = pair;
  if (typeof current !== "number" || typeof baseline !== "number" ||
      typeof delta !== "number" || ![current, baseline, delta].every(Number.isFinite) ||
      (percent !== null && (typeof percent !== "number" || !Number.isFinite(percent)))) return null;

  const sources = new Map<string, { id: string; kind: string; payload: RecordValue }>();
  for (const raw of payload.evidence) {
    const item = record(raw);
    const body = record(item?.payload);
    if (!body || typeof item?.evidence_id !== "string" || typeof item.kind !== "string" ||
        sources.has(item.evidence_id)) return null;
    sources.set(item.evidence_id, { id: item.evidence_id, kind: item.kind, payload: body });
  }
  const ids = strings(diagnosis.evidence_ids);
  if (!ids.length || ids.some((id) => !sources.has(id))) return null;
  const findings = [];
  for (const raw of diagnosis.findings) {
    const finding = record(raw);
    const refs = strings(finding?.evidence_ids);
    if (typeof finding?.statement !== "string" || typeof finding.kind !== "string" ||
        !refs.length || refs.some((id) => !ids.includes(id))) return null;
    findings.push({ kind: finding.kind, statement: finding.statement, refs });
  }
  return {
    metric: diagnosis.metric, current, baseline, delta, percent,
    directionConflict: diagnosis.premise_confirmed === false,
    anomaly: typeof diagnosis.current_is_anomaly === "boolean" ? diagnosis.current_is_anomaly : null,
    coverage: diagnosis.period_completeness === "complete" ? "Complete" : "Unverified",
    assumptions: strings(final.assumptions), limitations: strings(answer?.limitations),
    findings, sources: ids.map((id) => sources.get(id)!),
  };
}

/** Return non-negative finite numeric columns when at least one categorical label column exists. */
export function chartableMetrics(columns: string[], rows: (string | number)[][]): string[] {
  if (!rows.length || columns.length < 2 || rows.some((row) => row.length !== columns.length)) return [];
  const numericIndices = columns.flatMap((_, index) =>
    rows.every((row) => typeof row[index] === "number" && Number.isFinite(row[index]) && Number(row[index]) >= 0)
      ? [index]
      : [],
  );
  if (!numericIndices.length || numericIndices.length === columns.length) return [];
  return numericIndices.map((index) => columns[index]);
}

/** Only chart an unambiguous, non-negative numeric series. Keep every category in its label. */
export function chartSeries(columns: string[], rows: (string | number)[][], metric?: string) {
  if (!rows.length || columns.length < 2 || rows.some((row) => row.length !== columns.length)) return null;
  const numeric = columns.flatMap((_, index) =>
    rows.every((row) => typeof row[index] === "number" && Number.isFinite(row[index])) ? [index] : []);
  const index = metric ? columns.indexOf(metric) : numeric.length === 1 ? numeric[0] : -1;
  if (!numeric.includes(index) || rows.some((row) => Number(row[index]) < 0)) return null;
  const labels = (row: (string | number)[]) =>
    row.filter((_, i) => i !== index && !numeric.includes(i)).join(" / ") ||
    row.filter((_, i) => i !== index).join(" / ");
  const groupColumns = columns.filter((_, i) => i !== index && !numeric.includes(i));
  const group = (groupColumns.length ? groupColumns : columns.filter((_, i) => i !== index)).join(" / ");
  const points = rows.map((row) => ({ label: labels(row), value: Number(row[index]) }));
  return { metric: columns[index], group, points,
    max: points.reduce((max, point) => Math.max(max, point.value), 0) || 1 };
}

/** Surface business-semantic verification separately from read-only AST SQL policy checks. */
export function verificationBadge(
  output: RecordValue | null | undefined,
  provenance: "live" | "demo",
): { label: string; tone: "success" | "neutral" | "demo"; detail: string } {
  if (provenance === "demo") {
    return {
      label: "Sample walkthrough",
      tone: "demo",
      detail: "Illustrative sample result; run against a live backend for verified evidence",
    };
  }
  if (readDiagnosis(output)) {
    return {
      label: "Reconciled diagnosis",
      tone: "success",
      detail: "Independent period totals and category contributions reconciled",
    };
  }
  const semantic = record(output?.semantic_validation);
  if (semantic?.verified === true || semantic?.status === "passed") {
    return {
      label: "Semantic verified",
      tone: "success",
      detail: "Metric formula, filters, and grain proved against the semantic contract",
    };
  }
  if (semantic?.status === "not_run") {
    return {
      label: "Policy checked · Unbound SQL",
      tone: "neutral",
      detail: "Read only AST policy enforced; question matched no governed metric contract",
    };
  }
  return {
    label: "Policy checked",
    tone: "neutral",
    detail: "Read only AST policy enforced before query execution",
  };
}
