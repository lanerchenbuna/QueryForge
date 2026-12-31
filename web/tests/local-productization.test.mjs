import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import ts from "typescript";

const cache = new Map();
async function load(url) {
  if (cache.has(url.href)) return cache.get(url.href);
  let code = ts.transpileModule(await readFile(url, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  for (const match of [...code.matchAll(/from\s+"(\.[^"]+)"/g)]) {
    code = code.replaceAll(`"${match[1]}"`, `"${await load(new URL(`${match[1]}.ts`, url))}"`);
  }
  const result = `data:text/javascript;base64,${Buffer.from(code).toString("base64")}`;
  cache.set(url.href, result);
  return result;
}
const { profileSourceFiles, parseCsv } = await import(await load(new URL("../app/lib/source-profile.ts", import.meta.url)));
const { localRequestError, localBackendBase } = await import(await load(new URL("../app/lib/local-boundary.ts", import.meta.url)));
const { encodeSnapshot, expiredSnapshot } = await import(await load(new URL("../app/lib/run-snapshot.ts", import.meta.url)));
const { sourceStatus } = await import(await load(new URL("../app/lib/source-status.ts", import.meta.url)));
const { requireStudioUser } = await import(await load(new URL("../app/studio-auth.ts", import.meta.url)));
const { normalizeQueryResult } = await import(await load(new URL("../app/studio/query-runtime.ts", import.meta.url)));

test("failed, pending and unknown publications never display ready", () => {
  assert.equal(sourceStatus("ready"), "Ready");
  assert.equal(sourceStatus("publish_failed"), "Publish failed");
  for (const status of [undefined, "reviewed", "awaiting_validation", "uploaded", "unexpected"]) {
    assert.equal(sourceStatus(status), "Awaiting validation");
  }
});

test("CSV profile reflects actual fields and sampled missing values", async () => {
  const file = new File(['id,"label, detail",amount\n1,"a, b",10\n2,"multi\nline",\n'], "records.csv");
  const profile = await profileSourceFiles([file]);
  assert.equal(profile.sampledRows, 2);
  assert.deepEqual(profile.columns.map(column => column.name), ["id", "label, detail", "amount"]);
  assert.equal(profile.columns[2].nulls, 1);
  assert.equal(profile.columns[2].type, "NUMBER (sample)");
});
test("malformed CSV cannot become a successful physical profile", async () => {
  for (const source of ['id,id\n1,2\n', 'id,ID\n1,2\n', 'id,value\n1,2,3\n', 'id,value\n1,"open', 'id,value\n1,"closed"bad\n']) {
    await assert.rejects(profileSourceFiles([new File([source], "bad.csv")]));
  }
  assert.deepEqual(parseCsv('id,value\n1,"unfinished', true), [["id", "value"]]);
});
test("Parquet browser inspection remains explicitly unverified", async () => {
  const profile = await profileSourceFiles([new File(["not inspected"], "data.parquet")]);
  assert.equal(profile.columns.length, 0);
  assert.match(profile.warnings[0], /not inspected/);
});
test("local request and upstream boundaries reject foreign origins and hosts", () => {
  assert.equal(localRequestError(new Request("http://localhost:3000/api/studio/runs")), null);
  for (const request of [new Request("http://example.com/api"),
    new Request("http://localhost:3000/api", { headers: { origin: "https://evil.example" } }),
    new Request("http://localhost:3000/api", { headers: { "sec-fetch-site": "cross-site" } })]) {
    assert.match(localRequestError(request), /denied|loopback/);
  }
  for (const value of ["https://example.com", "http://user:pass@localhost", "file:///tmp", "http://localhost/?key=x"]) assert.throws(() => localBackendBase(value));
  assert.equal(localBackendBase("http://127.0.0.1:8000/"), "http://127.0.0.1:8000");
});
test("snapshots cannot change run identity or terminal status", () => {
  const view = { runId: "qf_test", status: "success", provenance: "live", columns: ["n"], rows: [[3]] };
  assert.deepEqual(JSON.parse(encodeSnapshot(view, "qf_test", "success")), view);
  assert.throws(() => encodeSnapshot(view, "another", "success"));
  assert.throws(() => encodeSnapshot(view, "qf_test", "blocked"));
  assert.throws(() => encodeSnapshot({ ...view, status: "unknown" }, "qf_test", "unknown"));
  assert.throws(() => encodeSnapshot({ ...view, rows: [["x".repeat(2 * 1024 * 1024)]] }, "qf_test", "success"));
});
test("expired, absent or corrupt snapshot expiry is unavailable", () => {
  for (const value of [null, "invalid", "2024-01-01T00:00:00Z"]) assert.equal(expiredSnapshot(value, Date.parse("2025-01-01")), true);
  assert.equal(expiredSnapshot("2026-01-01T00:00:00Z", Date.parse("2025-01-01")), false);
});
test("studio header auth mode enforces reverse-proxy user headers cleanly", async () => {
  const prev = process.env.STUDIO_AUTH_MODE;
  try {
    process.env.STUDIO_AUTH_MODE = "header";
    const denied = requireStudioUser(new Request("http://localhost:3000/api/studio/domains"));
    assert.equal(denied.user, null);
    assert.equal(denied.response.status, 401);
    const allowed = requireStudioUser(new Request("http://localhost:3000/api/studio/domains", {
      headers: { "x-authenticated-user-email": "analyst@example.com", "x-authenticated-user-name": "Analyst" },
    }));
    assert.equal(allowed.response, null);
    assert.deepEqual(allowed.user, { displayName: "Analyst", email: "analyst@example.com", fullName: "Analyst" });
  } finally {
    if (prev === undefined) delete process.env.STUDIO_AUTH_MODE;
    else process.env.STUDIO_AUTH_MODE = prev;
  }
});
test("normalizeQueryResult preserves live provenance and rejects rowless payloads", () => {
  const failed = normalizeQueryResult({ status: "success", run_id: "qf_rowless" });
  assert.equal(failed.provenance, "live");
  assert.equal(failed.status, "failed");
  assert.deepEqual(failed.rows, []);
});

const {
  readDiagnosis,
  chartSeries,
  chartableMetrics,
  verificationBadge,
} = await import(await load(new URL("../app/lib/change-diagnosis.ts", import.meta.url)));
const { buildTrustTrace } = await import(await load(new URL("../app/lib/trust-trace.ts", import.meta.url)));
const { initialStreamState } = await import(await load(new URL("../app/lib/run-stream.ts", import.meta.url)));
const { streamQueryResult } = await import(await load(new URL("../app/studio/query-runtime.ts", import.meta.url)));

function monthlyResult() {
  return {
    status: "success", run_id: "retail-change",
    analysis_request: { intent: "diagnose" },
    columns: ["month", "channel", "net_revenue"], rows: [["2024-03", "Web", 3315.24]],
    evidence: [
      { evidence_id: "e1", kind: "period_comparison", payload: { delta: -1280.05 } },
      { evidence_id: "e2", kind: "metric_totals", payload: { sql: "SELECT 1" } },
    ],
    answer: { diagnosis: {
      metric: "net_revenue", premise_confirmed: false, current_is_anomaly: null,
      period_completeness: "unverified", evidence_ids: ["e1", "e2"],
      comparison: { baseline: 12071.96, current: 10791.91, delta: -1280.05, percent_change: -10.60 },
      findings: [{ kind: "comparison", statement: "Revenue fell.", evidence_ids: ["e1", "e2"] }],
    } },
    final_answer: { status: "success", assumptions: ["Compare with February."] },
  };
}

test("monthly change uses the same citations for live requests, streams and trust trace", () => {
  const payload = monthlyResult();
  const normal = normalizeQueryResult(payload);
  const streamed = streamQueryResult({
    ...initialStreamState(),
    terminal: { result: payload, outcome: "success", runId: payload.run_id },
    framesReceived: 1, status: "finished", outcome: "success",
  });
  assert.equal(normal.status, "success");
  assert.equal(streamed.status, "success");
  const diagnosis = readDiagnosis(normal.output);
  assert.deepEqual(readDiagnosis(streamed.output), diagnosis);
  assert.equal(diagnosis.directionConflict, true);
  assert.equal(diagnosis.anomaly, null);
  assert.equal(diagnosis.coverage, "Unverified");
  assert.equal(diagnosis.delta, -1280.05);
  assert.deepEqual(diagnosis.findings[0].refs, ["e1", "e2"]);
  assert.equal(diagnosis.sources[1].payload.sql, "SELECT 1");
  assert.ok(buildTrustTrace(normal.output).rows.some(row => row.evidence && row.value === "e1"));
});

test("missing, duplicate and dangling evidence cannot render a successful diagnosis", () => {
  for (const corrupt of [
    p => p.evidence.pop(),
    p => p.evidence.push(p.evidence[0]),
    p => p.answer.diagnosis.findings[0].evidence_ids.push("unknown"),
    p => { p.final_answer.status = "partial"; },
    p => { p.answer = null; },
  ]) {
    const payload = monthlyResult();
    corrupt(payload);
    const result = normalizeQueryResult(payload);
    assert.equal(result.status, "blocked");
    assert.deepEqual(result.rows, []);
    assert.equal(readDiagnosis(result.output), null);
  }
});

test("multi-dimensional chart uses the numeric metric and falls back to the table on ambiguity", () => {
  const series = chartSeries(["region", "channel", "revenue"], [["Central", "App", 15507.87]]);
  assert.deepEqual(series.points, [{ label: "Central / App", value: 15507.87 }]);
  assert.equal(series.metric, "revenue");
  assert.equal(chartSeries(["region", "channel"], [["Central", "App"]]), null);
  assert.equal(chartSeries(["orders", "sales"], [[2, 30]]), null);
  assert.equal(chartSeries(["month", "amount"], [["March", -2]]), null);

  // Explicit metric selection excludes sibling numeric measures from category labels.
  assert.deepEqual(
    chartableMetrics(["genre", "watch_hours", "completion_rate"], [["Fantasy", 2148.6, 71.8]]),
    ["watch_hours", "completion_rate"],
  );
  assert.deepEqual(chartableMetrics(["orders", "sales"], [[2, 30]]), []);
  const selected = chartSeries(
    ["genre", "watch_hours", "completion_rate"],
    [["Fantasy", 2148.6, 71.8]],
    "watch_hours",
  );
  assert.equal(selected.metric, "watch_hours");
  assert.equal(selected.group, "genre");
  assert.deepEqual(selected.points, [{ label: "Fantasy", value: 2148.6 }]);
});

test("verificationBadge separates semantic contract verification from unbound SQL policy checks", () => {
  assert.equal(verificationBadge(null, "demo").label, "Sample walkthrough");
  assert.equal(verificationBadge(monthlyResult(), "live").label, "Reconciled diagnosis");
  assert.equal(
    verificationBadge({ semantic_validation: { status: "passed", verified: true } }, "live").label,
    "Semantic verified",
  );
  assert.equal(
    verificationBadge({ semantic_validation: { status: "not_run", verified: false } }, "live").label,
    "Policy checked · Unbound SQL",
  );
});
