import assert from "node:assert/strict";
import { access, readdir, readFile } from "node:fs/promises";
import test from "node:test";

async function collectFiles(dirUrl, extensions) {
  const entries = await readdir(dirUrl, { withFileTypes: true });
  const results = [];
  for (const entry of entries.sort((a, b) => a.name.localeCompare(b.name))) {
    const childUrl = new URL(
      entry.isDirectory() ? `${entry.name}/` : entry.name,
      dirUrl,
    );
    if (entry.isDirectory()) {
      results.push(...(await collectFiles(childUrl, extensions)));
    } else if (extensions.some((ext) => entry.name.endsWith(ext))) {
      results.push(childUrl);
    }
  }
  return results;
}

async function readCombined(urls) {
  const contents = await Promise.all(urls.map((url) => readFile(url, "utf8")));
  return contents.join("\n");
}

async function pathExists(url) {
  try {
    await access(url);
    return true;
  } catch {
    return false;
  }
}

test("builds the complete modular QueryForge Studio shell", async () => {
  const studioModuleUrls = await collectFiles(
    new URL("../app/studio/", import.meta.url),
    [".ts", ".tsx"],
  );
  const styleModuleUrls = await collectFiles(
    new URL("../app/styles/", import.meta.url),
    [".css"],
  );
  const [page, studioModules, layout, globalsCss, styleModules] =
    await Promise.all([
      readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
      readCombined(studioModuleUrls),
      readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
      readFile(new URL("../app/globals.css", import.meta.url), "utf8"),
      readCombined(styleModuleUrls),
    ]);
  const uiSource = `${page}\n${studioModules}`;
  const cssSource = `${globalsCss}\n${styleModules}`;

  assert.ok(studioModuleUrls.length >= 10, "Studio UI must be split into domain modules");
  assert.ok(styleModuleUrls.length >= 8, "Styles must be split into domain stylesheets");
  assert.ok(
    page.split("\n").length < 800,
    "app/page.tsx must remain a concise workspace coordinator",
  );
  assert.match(layout, /QueryForge Studio/);
  assert.match(layout, /openGraph/);
  assert.doesNotMatch(layout, /__CHATGPT_USER__/);
  assert.match(uiSource, /Ask & Analyze/i);
  assert.match(uiSource, /Semantic Studio/i);
  assert.match(uiSource, /Data Domains/i);
  assert.match(uiSource, /Create a data domain/i);
  assert.match(uiSource, /370,762/);
  assert.match(cssSource, /@media \(max-width:/);
  await access(new URL("../dist/server/index.js", import.meta.url));
  await access(new URL("../dist/client/og.png", import.meta.url));
});

test("keeps domains isolated and semantic review mandatory", async () => {
  const studioModuleUrls = await collectFiles(
    new URL("../app/studio/", import.meta.url),
    [".ts", ".tsx"],
  );
  const [page, studioModules, uploadRoute, domainRoute, schema] =
    await Promise.all([
      readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
      readCombined(studioModuleUrls),
      readFile(
        new URL("../app/api/studio/upload/route.ts", import.meta.url),
        "utf8",
      ),
      readFile(
        new URL("../app/api/studio/domains/route.ts", import.meta.url),
        "utf8",
      ),
      readFile(new URL("../db/schema.ts", import.meta.url), "utf8"),
    ]);
  const uiSource = `${page}\n${studioModules}`;

  assert.match(uiSource, /semanticReviewed/);
  assert.match(uiSource, /Semantic review is mandatory/i);
  assert.match(uiSource, /Trust Trace/i);
  assert.match(uiSource, /domain_id/);
  assert.match(uploadRoute, /form\.get\("reviewed"\) !== "true"/);
  assert.match(uploadRoute, /form\.get\("domain_id"\)/);
  assert.match(uploadRoute, /form\.get\("semantic_contract"\)/);
  assert.match(uploadRoute, /A complete semantic contract/);
  assert.match(uploadRoute, /domains\/\$\{domainId\}\/sources/);
  assert.match(uploadRoute, /reviewed semantic contract is required/i);
  assert.match(domainRoute, /INSERT INTO studio_domains/);
  assert.match(schema, /studio_domains/);
  assert.match(schema, /domain_id/);
  await access(new URL("../public/og.png", import.meta.url));
  await access(new URL("../public/favicon.png", import.meta.url));
});

test("hardens Studio run history, upload attribution, and vendor-neutral auth", async () => {
  const studioModuleUrls = await collectFiles(
    new URL("../app/studio/", import.meta.url),
    [".ts", ".tsx"],
  );
  const [
    page,
    studioModules,
    uploadRoute,
    runsRoute,
    schema,
    runtime,
    studioAuth,
    proxyRoute,
  ] = await Promise.all([
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
    readCombined(studioModuleUrls),
    readFile(
      new URL("../app/api/studio/upload/route.ts", import.meta.url),
      "utf8",
    ),
    readFile(
      new URL("../app/api/studio/runs/route.ts", import.meta.url),
      "utf8",
    ),
    readFile(new URL("../db/schema.ts", import.meta.url), "utf8"),
    readFile(new URL("../db/runtime.ts", import.meta.url), "utf8"),
    readFile(new URL("../app/studio-auth.ts", import.meta.url), "utf8"),
    readFile(
      new URL("../app/api/queryforge/[...path]/route.ts", import.meta.url),
      "utf8",
    ),
  ]);
  const uiSource = `${page}\n${studioModules}`;

  // Run persistence: never overwrite an existing run, mark demo runs.
  assert.match(runsRoute, /ON CONFLICT\(id\) DO NOTHING/);
  assert.match(runsRoute, /INSERT INTO studio_runs/);
  assert.match(runsRoute, /is_demo/);
  assert.match(runsRoute, /RUN_STATUSES/);
  assert.match(runsRoute, /crypto\.randomUUID\(\)/);
  assert.match(runsRoute, /include_demo/);
  assert.match(schema, /is_demo/);
  assert.match(runtime, /is_demo/);
  assert.match(runtime, /ALTER TABLE studio_runs/);
  assert.match(uiSource, /isDemo/);
  assert.match(uiSource, /reviewed_by/);

  // Upload attribution: no fabricated inference/contract verdicts.
  assert.match(uploadRoute, /reviewed_by/);
  assert.match(uploadRoute, /csv_headers_checked/);
  assert.match(uploadRoute, /not_verified_server_side/);
  assert.match(uploadRoute, /contract_status/);
  assert.doesNotMatch(uploadRoute, /human_reviewed/);

  // Auth gate is configurable via STUDIO_AUTH_MODE without proprietary ChatGPT scaffolding.
  assert.match(studioAuth, /STUDIO_AUTH_MODE/);
  assert.match(studioAuth, /Authentication required\./);
  assert.match(studioAuth, /x-authenticated-user-email/);
  assert.doesNotMatch(studioAuth, /oai-authenticated-user/);
  assert.equal(
    await pathExists(new URL("../app/chatgpt-auth.ts", import.meta.url)),
    false,
  );
  assert.equal(
    await pathExists(new URL("../.openai/hosting.json", import.meta.url)),
    false,
  );

  // Proxy forwards bearer/api-key credentials upstream.
  assert.match(proxyRoute, /authorization/);
  assert.match(proxyRoute, /x-api-key/);
});

test("keeps live results real and demo explicitly labelled", async () => {
  const studioModuleUrls = await collectFiles(
    new URL("../app/studio/", import.meta.url),
    [".ts", ".tsx"],
  );
  const [page, studioModules, queryRuntime, runStatus, trustTrace] =
    await Promise.all([
      readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
      readCombined(studioModuleUrls),
      readFile(new URL("../app/studio/query-runtime.ts", import.meta.url), "utf8"),
      readFile(new URL("../app/lib/run-status.ts", import.meta.url), "utf8"),
      readFile(new URL("../app/lib/trust-trace.ts", import.meta.url), "utf8"),
    ]);
  const uiSource = `${page}\n${studioModules}`;

  // Response protocol + provenance contract live in the lib module.
  assert.match(runStatus, /export function normalizeRunStatus/);
  assert.match(runStatus, /export function provenanceOf/);
  assert.match(runStatus, /export type RunStatus/);
  assert.match(runStatus, /export type Provenance = "live" \| "demo"/);
  assert.match(runStatus, /export interface RunView/);
  assert.match(runStatus, /"needs_clarification"/);
  assert.match(trustTrace, /export function buildTrustTrace/);
  assert.match(trustTrace, /evidence: boolean/);
  assert.match(trustTrace, /Demo evidence — not from a live run/);
  // No evidence ⇒ "Not evaluated", never a fixed score.
  assert.match(trustTrace, /NOT_EVALUATED = "Not evaluated"/);

  // Live failures never fall back to demo data, and the panel has a real
  // failure state plus a visible demo badge.
  assert.match(uiSource, /live failures must never fall back to demo/);
  assert.match(uiSource, /provenance: "live"/);
  assert.match(uiSource, /provenance === "demo"/);
  assert.match(uiSource, /data-provenance="demo"/);
  assert.match(uiSource, /answer-card-failure/);
  assert.match(uiSource, /Retry live run/);
  assert.match(uiSource, /persistableRunStatus/);
  assert.match(uiSource, /buildTrustTrace\(result\.output, result\.provenance\)/);
  assert.doesNotMatch(uiSource, /continued with demo evidence/i);

  // The live normalization module cannot reference the demo fixture at all.
  const liveNormalization = queryRuntime.slice(
    queryRuntime.indexOf("export function normalizeQueryResult"),
    queryRuntime.indexOf("export const EMPTY_LIVE_RESULT"),
  );
  assert.ok(liveNormalization.length > 0);
  assert.doesNotMatch(queryRuntime, /DEMO_RESULT/);

  // No staged fake progress on the live path.
  assert.doesNotMatch(uiSource, /await sleep\(350\)/);
  assert.doesNotMatch(uiSource, /await sleep\(420\)/);
  assert.doesNotMatch(uiSource, /await sleep\(460\)/);
});
