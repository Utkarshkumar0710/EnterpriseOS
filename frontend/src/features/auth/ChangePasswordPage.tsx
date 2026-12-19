import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/lib/apiClient";
import type { ThemeMode } from "@/types/operations";

interface ChangePasswordPageProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
}

const MIN_PASSWORD_LENGTH = 12;

export function ChangePasswordPage({
  theme,
  onToggleTheme,
}: ChangePasswordPageProps) {
  const { user, status, changePassword, logout } = useAuth();
  const navigate = useNavigate();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPasswords, setShowPasswords] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const isForced = status === "must_change_password";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) {
      return;
    }

    if (!currentPassword || !newPassword || !confirmPassword) {
      setErrorMessage("Please complete all password fields.");
      return;
    }
    if (newPassword.length < MIN_PASSWORD_LENGTH) {
      setErrorMessage(
        `New password must be at least ${MIN_PASSWORD_LENGTH} characters long.`,
      );
      return;
    }
    if (newPassword !== confirmPassword) {
      setErrorMessage("New password and confirmation do not match.");
      return;
    }
    if (newPassword === currentPassword) {
      setErrorMessage("New password must differ from your current password.");
      return;
    }

    setErrorMessage(null);
    setSuccessMessage(null);
    setSubmitting(true);
    try {
      await changePassword(currentPassword, newPassword);
      setSuccessMessage("Password updated. Redirecting to your workspace...");
      navigate("/", { replace: true });
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 401) {
          setErrorMessage("Current password is incorrect.");
        } else if (error.status === 422) {
          setErrorMessage(error.message);
        } else {
          setErrorMessage("Unable to update password right now. Please try again.");
        }
      } else {
        setErrorMessage("Unable to reach the server. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSignOut() {
    if (loggingOut) {
      return;
    }
    setLoggingOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink">
      <div className="flex items-center justify-between px-6 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary/15 font-mono text-xs font-bold text-primary">
            EO
          </div>
          <span className="text-sm font-semibold tracking-tight text-ink">
            EnterpriseOS
          </span>
        </div>
        <div className="flex items-center gap-2">
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
          <button
            type="button"
            onClick={handleSignOut}
            disabled={loggingOut}
            className="h-9 rounded-md border border-borderSubtle bg-elevated px-3 text-xs font-medium text-inkMuted transition-colors hover:border-borderStrong hover:text-ink disabled:opacity-60"
          >
            {loggingOut ? "Signing out..." : "Sign out"}
          </button>
        </div>
      </div>

      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <div className="w-full max-w-md rounded-xl border border-borderSubtle bg-surface p-6 shadow-card sm:p-8">
          <div className="mb-5">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              {isForced ? "Password Update Required" : "Change Password"}
            </h1>
            <p className="mt-1.5 text-xs leading-relaxed text-inkMuted">
              {isForced
                ? `Signed in as ${user?.email ?? "your account"}. You must set a new password before accessing EnterpriseOS.`
                : "Update your password. Other active sessions will be revoked automatically."}
            </p>
          </div>

          {errorMessage ? (
            <div
              role="alert"
              className="mb-4 rounded-lg border border-danger/30 bg-danger/10 px-3.5 py-2.5 text-xs text-danger"
            >
              {errorMessage}
            </div>
          ) : null}

          {successMessage ? (
            <div
              role="status"
              className="mb-4 rounded-lg border border-success/30 bg-success/10 px-3.5 py-2.5 text-xs text-success"
            >
              {successMessage}
            </div>
          ) : null}

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label
                htmlFor="current-password"
                className="block text-xs font-medium text-inkMuted"
              >
                Current Password
              </label>
              <input
                id="current-password"
                type={showPasswords ? "text" : "password"}
                autoComplete="current-password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                disabled={submitting}
                className="mt-1.5 h-10 w-full rounded-md border border-borderSubtle bg-elevated px-3 text-sm text-ink focus:border-primary focus:outline-none disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="new-password"
                className="block text-xs font-medium text-inkMuted"
              >
                New Password (min {MIN_PASSWORD_LENGTH} characters)
              </label>
              <input
                id="new-password"
                type={showPasswords ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={MIN_PASSWORD_LENGTH}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                disabled={submitting}
                className="mt-1.5 h-10 w-full rounded-md border border-borderSubtle bg-elevated px-3 text-sm text-ink focus:border-primary focus:outline-none disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="confirm-password"
                className="block text-xs font-medium text-inkMuted"
              >
                Confirm New Password
              </label>
              <input
                id="confirm-password"
                type={showPasswords ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={MIN_PASSWORD_LENGTH}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                disabled={submitting}
                className="mt-1.5 h-10 w-full rounded-md border border-borderSubtle bg-elevated px-3 text-sm text-ink focus:border-primary focus:outline-none disabled:opacity-60"
              />
            </div>

            <div className="flex items-center justify-between">
              <button
                type="button"
                onClick={() => setShowPasswords((prev) => !prev)}
                className="text-xs font-medium text-inkMuted hover:text-ink"
              >
                {showPasswords ? "Hide passwords" : "Show passwords"}
              </button>
              {!isForced ? (
                <button
                  type="button"
                  onClick={() => navigate("/")}
                  className="text-xs font-medium text-primary hover:underline"
                >
                  Back to dashboard
                </button>
              ) : null}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="flex h-10 w-full items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-white transition-opacity hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-primary/40 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Updating password..." : "Update password"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
