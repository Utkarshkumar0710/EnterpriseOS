/**
 * Strictly in-memory token manager.
 * Never persists tokens to localStorage, sessionStorage, cookies, or URLs.
 */

type SessionClearedListener = () => void;

let accessTokenMemory: string | null = null;
let refreshTokenMemory: string | null = null;
const clearedListeners = new Set<SessionClearedListener>();

export function getAccessToken(): string | null {
  return accessTokenMemory;
}

export function getRefreshToken(): string | null {
  return refreshTokenMemory;
}

export function setTokens(accessToken: string, refreshToken: string): void {
  accessTokenMemory = accessToken;
  refreshTokenMemory = refreshToken;
}

export function clearTokens(options?: { notify?: boolean }): void {
  const hadTokens = accessTokenMemory !== null || refreshTokenMemory !== null;
  accessTokenMemory = null;
  refreshTokenMemory = null;
  if (options?.notify !== false && hadTokens) {
    for (const listener of clearedListeners) {
      listener();
    }
  }
}

export function subscribeSessionCleared(
  listener: SessionClearedListener,
): () => void {
  clearedListeners.add(listener);
  return () => {
    clearedListeners.delete(listener);
  };
}
