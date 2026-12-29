/**
 * Typed fetch wrapper for the Scout backend.
 *
 * The frontend's step flow only ever calls one endpoint
 * (POST /api/recommendation) -- the other four MCP tools are exposed over
 * HTTP for completeness (see server/api.py) but nothing in the
 * location, brief, shortlist and plan views needs them directly.
 */
export class ApiRequestError extends Error {
    constructor(message, status, code = "network_error", retryable = true, recoveryHint = null) {
        super(message);
        this.name = "ApiRequestError";
        this.status = status;
        this.code = code;
        this.retryable = retryable;
        this.recoveryHint = recoveryHint;
    }
}
function isApiErrorResponse(value) {
    return (typeof value === "object" &&
        value !== null &&
        "error" in value &&
        typeof value.error === "string");
}
async function extractErrorResponse(response) {
    try {
        const body = await response.json();
        if (isApiErrorResponse(body)) {
            return body;
        }
    }
    catch {
        // Response body wasn't valid JSON; fall through to the generic message.
    }
    return { error: "Something went wrong reaching Scout. Please try again." };
}
/** Longer than a slow search that still succeeds, short enough not to seem frozen. */
const REQUEST_TIMEOUT_MS = 45000;
export async function fetchRecommendation(request) {
    const deadline = new AbortController();
    const timer = setTimeout(() => deadline.abort(), REQUEST_TIMEOUT_MS);
    try {
        return await requestRecommendation(request, deadline.signal);
    }
    catch (error) {
        if (!deadline.signal.aborted)
            throw error;
        throw new ApiRequestError("Scout is busy and did not answer in time.", 0, "busy", true, "Wait a minute, then retry, or open the Muscat example.");
    }
    finally {
        clearTimeout(timer);
    }
}
async function requestRecommendation(request, signal) {
    let response;
    try {
        response = await fetch("/api/recommendation", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(request),
            signal,
        });
    }
    catch {
        throw new ApiRequestError("Could not reach Scout. Check your connection and try again.", 0, "network_error", true, "Retry once. If you are demoing, open the bundled Muscat scout from the recovery action.");
    }
    if (!response.ok) {
        const error = await extractErrorResponse(response);
        throw new ApiRequestError(error.error, response.status, error.code ?? "api_error", error.retryable ?? true, error.recovery_hint ?? null);
    }
    // Trust boundary: server/api.py's response_model guarantees this shape;
    // we don't re-validate every field client-side (no schema-validation
    // library is in scope for this project).
    const data = await response.json();
    return data;
}
