import { localRequestError } from "./lib/local-boundary";

export type StudioUser = {
  displayName: string;
  email: string;
  fullName: string | null;
};

const USER_EMAIL_HEADER = "x-authenticated-user-email";
const USER_NAME_HEADER = "x-authenticated-user-name";

export type StudioAuthMode = "off" | "header";

/**
 * Effective Studio auth mode, driven by the STUDIO_AUTH_MODE env var.
 * `off` (default) permits local single-user requests behind the loopback/origin
 * boundary; `header` requires an `x-authenticated-user-email` header supplied by
 * a trusted reverse proxy on every Studio/proxy request.
 */
export function studioAuthMode(): StudioAuthMode {
  return process.env.STUDIO_AUTH_MODE === "header" ? "header" : "off";
}

/**
 * Reads the authenticated user from incoming reverse-proxy headers.
 * Returns null when no user header is present (regardless of auth mode).
 */
export function getStudioUser(request: Request): StudioUser | null {
  const email = request.headers.get(USER_EMAIL_HEADER)?.trim();
  if (!email) return null;

  const fullName = request.headers.get(USER_NAME_HEADER)?.trim() || null;

  return {
    displayName: fullName ?? email,
    email,
    fullName,
  };
}

export type StudioAuthResult = {
  user: StudioUser | null;
  response: Response | null;
};

/**
 * Guards a Studio route handler. When STUDIO_AUTH_MODE is "header" and the
 * request carries no authenticated user, returns a 401 JSON response that the
 * handler must return immediately. When mode is "off" this enforces the local
 * loopback/same-origin boundary.
 */
export function requireStudioUser(request: Request): StudioAuthResult {
  if (studioAuthMode() !== "header") {
    const error = localRequestError(request);
    return {
      user: null,
      response: error ? Response.json({ detail: error }, { status: 403 }) : null,
    };
  }
  const user = getStudioUser(request);
  if (!user) {
    return {
      user: null,
      response: Response.json(
        { detail: "Authentication required." },
        { status: 401 },
      ),
    };
  }
  return { user, response: null };
}
