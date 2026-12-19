import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  AuthContext,
  type AuthContextValue,
} from "@/contexts/authContextStore";
import {
  changePassword as apiChangePassword,
  getCurrentUser as apiGetCurrentUser,
  login as apiLogin,
  logout as apiLogout,
  logoutAll as apiLogoutAll,
} from "@/lib/authApi";
import { clearTokens, subscribeSessionCleared } from "@/lib/tokenManager";
import type { AuthStatus, AuthenticatedUser } from "@/types/auth";

function deriveAuthStatus(user: AuthenticatedUser | null): AuthStatus {
  if (user === null) {
    return "unauthenticated";
  }
  return user.must_change_password ? "must_change_password" : "authenticated";
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);

  useEffect(() => {
    return subscribeSessionCleared(() => {
      setUser(null);
    });
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await apiLogin(email, password);
    setUser(result.user);
    return result.user;
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiLogout();
    } finally {
      clearTokens({ notify: false });
      setUser(null);
    }
  }, []);

  const logoutAll = useCallback(async () => {
    try {
      const result = await apiLogoutAll();
      return result.revoked_sessions;
    } finally {
      clearTokens({ notify: false });
      setUser(null);
    }
  }, []);

  const refreshCurrentUser = useCallback(async () => {
    const profile = await apiGetCurrentUser();
    setUser(profile);
    return profile;
  }, []);

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      await apiChangePassword(currentPassword, newPassword);
      const updated = await apiGetCurrentUser();
      setUser(updated);
    },
    [],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status: deriveAuthStatus(user),
      login,
      logout,
      logoutAll,
      changePassword,
      refreshCurrentUser,
    }),
    [user, login, logout, logoutAll, changePassword, refreshCurrentUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
