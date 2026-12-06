import { useState, type FormEvent } from "react";
import { useDialog } from "../../lib/use-dialog";
import { Icon } from "../shared-ui";

export function CreateDomainModal({
  close,
  createDomain,
}: {
  close: () => void;
  createDomain: (input: {
    name: string;
    description: string;
    owner: string;
  }) => Promise<void>;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [owner, setOwner] = useState("Workspace admin");
  const [isCreating, setIsCreating] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (name.trim().length < 2 || isCreating) return;
    setIsCreating(true);
    try {
      await createDomain({
        name: name.trim(),
        description:
          description.trim() ||
          "A governed business context for data, semantics, policy, and trusted analysis.",
        owner: owner.trim() || "Workspace admin",
      });
    } finally {
      setIsCreating(false);
    }
  }

  const dialogRef = useDialog(close);

  return (
    <div className="modal-backdrop" role="presentation" ref={dialogRef}>
      <form
        className="modal create-domain-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-domain-title"
        onSubmit={(event) => void submit(event)}
      >
        <div className="modal-header">
          <div>
            <span className="panel-kicker">NEW GOVERNANCE BOUNDARY</span>
            <h2 id="create-domain-title">Create a data domain</h2>
            <p>
              Sources, semantics, policies, and run history stay isolated inside
              this context.
            </p>
          </div>
          <button
            className="modal-close"
            onClick={close}
            type="button"
            aria-label="Close"
          >
            <Icon value="×" />
          </button>
        </div>
        <div className="create-domain-body">
          <div className="domain-name-preview">
            <span>
              {name
                .split(/\s+/)
                .filter(Boolean)
                .slice(0, 2)
                .map((word) => word[0])
                .join("")
                .toUpperCase() || "DD"}
            </span>
            <div>
              <strong>{name || "Untitled data domain"}</strong>
              <code>
                {name
                  .toLowerCase()
                  .replace(/[^a-z0-9]+/g, "-")
                  .replace(/^-+|-+$/g, "") || "domain-slug"}
              </code>
            </div>
          </div>
          <label>
            <span>Domain name</span>
            <input
              data-autofocus
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="e.g. Retail Commerce"
              maxLength={80}
              required
            />
            <small>Use a stable business context, not a database name.</small>
          </label>
          <label>
            <span>Purpose</span>
            <textarea
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What decisions and analytical questions belong here?"
            />
          </label>
          <label>
            <span>Domain owner</span>
            <input
              value={owner}
              onChange={(event) => setOwner(event.target.value)}
              placeholder="Team or accountable owner"
            />
          </label>
          <div className="domain-boundary-note">
            <span>
              <Icon value="◆" />
            </span>
            <p>
              Creating the domain does not copy sample semantics. The next step
              is to upload this domain’s own data and review its semantic
              contract.
            </p>
          </div>
        </div>
        <div className="modal-actions">
          <button className="secondary-button" type="button" onClick={close}>
            Cancel
          </button>
          <button
            className="primary-button"
            type="submit"
            disabled={name.trim().length < 2 || isCreating}
          >
            {isCreating ? "Creating…" : "Create & add data →"}
          </button>
        </div>
      </form>
    </div>
  );
}
