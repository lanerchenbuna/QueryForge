import type { RunRecordStatus, RunView } from "../lib/run-status";

export type View =
  | "domains"
  | "overview"
  | "sources"
  | "semantic"
  | "ask"
  | "runs";

export type ConnectionState = "checking" | "live" | "demo";
export type SemanticTab = "graph" | "metrics" | "paths";

export type Entity = {
  name: string;
  table: string;
  label: string;
  kind: "dimension" | "fact" | "bridge";
  owner: string;
  grain: string;
  dimensions: number;
  metrics: number;
  x: number;
  y: number;
};

export type Metric = {
  name: string;
  label: string;
  entity: string;
  aggregation: string;
  expression: string;
  description: string;
};

export type QueryResult = RunView;

export type RunRecord = {
  id: string;
  domainId: string;
  question: string;
  status: RunRecordStatus;
  /** Demo history is labelled so sample records are never read as live runs. */
  isDemo?: boolean;
  model: string;
  rows: number;
  duration: string;
  time: string;
};

export type UploadedSource = {
  id: string;
  domainId: string;
  name: string;
  type: string;
  size: string;
  tables: number;
  rows: string;
  status: "Ready" | "Publish failed" | "Awaiting validation";
};

export type DataDomain = {
  id: string;
  name: string;
  slug: string;
  description: string;
  owner: string;
  status: "ready" | "draft";
  isSample: boolean;
  sourceCount: number;
  runCount: number;
};

export type SemanticDraft = {
  entity: string;
  description: string;
  owner: string;
  grain: string;
  primaryKey: string;
  sensitivity: "public" | "internal" | "restricted";
  dimensions: string[];
  metrics: Array<{
    name: string;
    description: string;
    aggregation: "count" | "sum" | "ratio";
    expression: string;
  }>;
};
