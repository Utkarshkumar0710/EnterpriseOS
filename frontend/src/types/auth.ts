export type SystemRoleName = "employee" | "manager" | "admin";

export interface RoleSummary {
  id: string;
  name: SystemRoleName | string;
  description: string | null;
  is_primary: boolean;
}

export interface DepartmentMembershipSummary {
  department_id: string;
  department_name: string;
  department_code: string;
  team_id: string | null;
  team_name: string | null;
  is_primary: boolean;
}

export interface AuthenticatedUser {
  id: string;
  employee_code: string;
  email: string;
  full_name: string;
  job_title: string | null;
  manager_id: string | null;
  is_active: boolean;
  must_change_password: boolean;
  deactivated_at: string | null;
  deactivated_by: string | null;
  created_at: string;
  updated_at: string;
  roles: RoleSummary[];
  departments: DepartmentMembershipSummary[];
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RefreshRequest {
  refresh_token: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: AuthenticatedUser;
}

export interface MessageResponse {
  message: string;
}

export interface LogoutAllResponse {
  message: string;
  revoked_sessions: number;
}

export type AuthStatus =
  | "unauthenticated"
  | "authenticated"
  | "must_change_password";
