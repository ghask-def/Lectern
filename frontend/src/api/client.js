const API_URL = import.meta.env.VITE_API_URL ?? "/api";

export class ApiError extends Error {
  constructor(message, { code = null, status = 0 } = {}) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function post(path, options) {
  return request("POST", path, options);
}

export function get(path, options) {
  return request("GET", path, options);
}

async function request(method, path, { body, token } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Can't reach the server.", { code: "network_error" });
  }

  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);

  if (!response.ok) {
    const detail = data?.detail;
    // App errors carry { code, message }; FastAPI validation errors are a list.
    if (detail && typeof detail === "object" && !Array.isArray(detail)) {
      throw new ApiError(detail.message, { code: detail.code, status: response.status });
    }
    throw new ApiError(typeof detail === "string" ? detail : "", { status: response.status });
  }
  return data;
}
