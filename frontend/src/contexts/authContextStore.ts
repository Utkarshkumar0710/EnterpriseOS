import { createContext } from "react";
import type { AuthStatus, AuthenticatedUser } from "@/types/auth";

export interface AuthContextValue {
  user: AuthenticatedUser | null;
  status: AuthStatus;
  login: (email: string, password: string) => Promise<AuthenticatedUser>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<number>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
  refreshCurrentUser: () => Promise<AuthenticatedUser>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
