/**
 * Typed HTTP client helpers for communicating with the MediSync FastAPI backend.
 */

const configuredBaseUrl: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiRequestError extends Error {
  public readonly status: number;

  public constructor(message: string, status: number) {
    super(message);
    this.name = "ApiRequestError";
    this.status = status;
  }
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string" && data.detail.length > 0) {
      return data.detail;
    }
    if (Array.isArray(data.detail) && data.detail.length > 0) {
      const messages = data.detail
        .map((entry: unknown) => {
          if (entry && typeof entry === "object" && "msg" in entry) {
            const errObj = entry as { loc?: unknown[]; msg?: unknown };
            const field =
              Array.isArray(errObj.loc) && errObj.loc.length > 0
                ? String(errObj.loc[errObj.loc.length - 1])
                : "";
            const msg = typeof errObj.msg === "string" ? errObj.msg : "";
            return field && msg ? `${field}: ${msg}` : msg;
          }
          return "";
        })
        .filter((m) => m.length > 0);
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
  } catch {
    // Fallback to HTTP status message when error body is not JSON.
  }
  return `Request failed with status ${String(response.status)}`;
}

let unauthorizedHandler: (() => Promise<string | null>) | null = null;

export function setUnauthorizedHandler(handler: (() => Promise<string | null>) | null): void {
  unauthorizedHandler = handler;
}

export async function requestJson<T>(
  path: string,
  options: {
    method?: "GET" | "POST";
    token?: string | null;
    body?: unknown;
    signal?: AbortSignal;
    isRetry?: boolean;
  } = {},
): Promise<T> {
  const url = `${configuredBaseUrl}${path}`;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (response.status === 401 && options.token && !options.isRetry && unauthorizedHandler) {
    const freshToken = await unauthorizedHandler();
    if (freshToken) {
      return requestJson<T>(path, { ...options, token: freshToken, isRetry: true });
    }
  }

  if (!response.ok) {
    throw new ApiRequestError(await parseErrorMessage(response), response.status);
  }

  return (await response.json()) as T;
}

export async function getJson<T>(
  path: string,
  signal?: AbortSignal,
  token?: string | null,
): Promise<T> {
  return requestJson<T>(path, { method: "GET", signal, token });
}
