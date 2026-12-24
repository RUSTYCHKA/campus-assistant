export type Role = "student" | "curator" | "admin";
export type User = {
  id: string;
  email: string;
  username: string;
  full_name: string;
  role: Role;
  group?: string | null;
  program?: string | null;
  course?: number | null;
};
export type TokenPair = { access_token: string; refresh_token: string; token_type: string };

const accessTokenKey = "campus_access_token";
const refreshTokenKey = "campus_refresh_token";
export const UNAUTHORIZED_EVENT = "campus:unauthorized";

let refreshPromise: Promise<string | null> | null = null;

function readToken(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function getAccessToken(): string | null {
  return readToken(accessTokenKey);
}

export function getRefreshToken(): string | null {
  return readToken(refreshTokenKey);
}

export function hasSession(): boolean {
  return Boolean(getAccessToken());
}

function saveTokens(tokens: TokenPair) {
  try {
    localStorage.setItem(accessTokenKey, tokens.access_token);
    localStorage.setItem(refreshTokenKey, tokens.refresh_token);
    localStorage.removeItem("campus_demo_user");
  } catch {
    // Хранилище может быть недоступно в приватном режиме — сессия проживёт до перезагрузки.
  }
}

function clearSession() {
  try {
    localStorage.removeItem(accessTokenKey);
    localStorage.removeItem(refreshTokenKey);
    localStorage.removeItem("campus_demo_user");
  } catch {
    // Игнорируем недоступность localStorage.
  }
}

async function parseError(response: Response): Promise<Error> {
  const body = await response.json().catch(() => null) as
    | { error?: { message?: string }; detail?: string }
    | null;
  return new Error(body?.error?.message ?? body?.detail ?? `Ошибка запроса (${response.status})`);
}

function sendWithAuth(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return fetch(path, { ...init, headers });
}

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      const refresh = getRefreshToken();
      if (!refresh) return null;
      try {
        const response = await fetch("/api/v1/auth/refresh", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refresh }),
        });
        if (!response.ok) return null;
        const tokens = await response.json() as TokenPair;
        saveTokens(tokens);
        return tokens.access_token;
      } catch {
        return null;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

async function authorizedFetch(path: string, init: RequestInit = {}): Promise<Response> {
  let response = await sendWithAuth(path, init, getAccessToken());
  if (response.status !== 401) return response;
  if (getRefreshToken()) {
    const token = await refreshAccessToken();
    if (token) {
      response = await sendWithAuth(path, init, token);
      if (response.status !== 401) return response;
    }
  }
  clearSession();
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  return response;
}

export async function login(loginName: string, password: string): Promise<TokenPair> {
  const response = await fetch("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ login: loginName, password }),
  });
  if (!response.ok) throw await parseError(response);
  const tokens = await response.json() as TokenPair;
  saveTokens(tokens);
  return tokens;
}

export async function logout(): Promise<void> {
  const access = getAccessToken();
  const refresh = getRefreshToken();
  clearSession();
  try {
    const headers = new Headers({ "Content-Type": "application/json" });
    if (access) headers.set("Authorization", `Bearer ${access}`);
    await fetch("/api/v1/auth/logout", {
      method: "POST",
      headers,
      body: JSON.stringify({ refresh_token: refresh }),
    });
  } catch {
    // Выход должен работать и при недоступном сервере: локальная сессия уже очищена.
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authorizedFetch(path, init);
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

/** Открывает исходный документ (для PDF — сразу на нужной странице) в новой вкладке. */
export async function openDocumentFile(documentId: string, page?: number | null): Promise<void> {
  const popup = window.open("about:blank", "_blank");
  if (popup) popup.opener = null;
  try {
    const response = await authorizedFetch(`/api/v1/documents/${documentId}/file`);
    if (!response.ok) throw await parseError(response);
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const target = page ? `${objectUrl}#page=${page}` : objectUrl;
    if (popup) popup.location.href = target;
    else window.open(target, "_blank", "noopener,noreferrer");
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  } catch (error) {
    popup?.close();
    throw error;
  }
}
