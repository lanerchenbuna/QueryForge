import { useDialog } from "../../lib/use-dialog";
import { cn, Icon } from "../shared-ui";
import type { ConnectionState } from "../types";

export function SettingsModal({
  connection,
  close,
}: {
  connection: ConnectionState;
  close: () => void;
}) {
  const dialogRef = useDialog(close);

  return (
    <div className="modal-backdrop" role="presentation" ref={dialogRef}>
      <div
        className="modal settings-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-title"
      >
        <div className="modal-header">
          <div>
            <span className="panel-kicker">WORKSPACE</span>
            <h2 id="settings-title">Runtime settings</h2>
            <p>Inspect the connection and the runtime defaults.</p>
          </div>
          <button className="modal-close" onClick={close} aria-label="Close">
            <Icon value="×" />
          </button>
        </div>
        <div className="settings-status-card">
          <span
            className={cn(
              "settings-status-icon",
              connection === "live" && "live",
            )}
          >
            {connection === "live" ? "✓" : "◇"}
          </span>
          <div>
            <strong>
              {connection === "live"
                ? "QueryForge backend connected"
                : "Interactive demo mode"}
            </strong>
            <p>
              {connection === "live"
                ? "Queries use the configured Python service."
                : "Start `queryforge --serve-api` and set QUERYFORGE_API_URL to enable live analysis."}
            </p>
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
        <div className="settings-form">
          <label>
            <span>Model profile</span>
            <select defaultValue="auto" disabled>
              <option value="auto">Auto route</option>
              <option value="qwen">Qwen Plus</option>
              <option value="openai">GPT-4.1 mini</option>
              <option value="claude">Claude Sonnet</option>
            </select>
          </label>
          <label>
            <span>Complexity</span>
            <select defaultValue="auto" disabled>
              <option value="auto">Auto</option>
              <option value="minimal">Minimal</option>
              <option value="complex">Complex</option>
            </select>
          </label>
          <label className="setting-toggle">
            <span>
              <strong>Require semantic model</strong>
              <small>Block schema-only analytics</small>
            </span>
            <input type="checkbox" defaultChecked disabled />
          </label>
          <label className="setting-toggle">
            <span>
              <strong>Create report artifacts</strong>
              <small>Generate shareable HTML evidence</small>
            </span>
            <input type="checkbox" defaultChecked disabled />
          </label>
        </div>
        <div className="modal-actions">
          <button className="primary-button" onClick={close}>
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
