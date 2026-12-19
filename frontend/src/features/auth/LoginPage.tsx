import { useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuth } from "@/hooks/useAuth";
import { ApiError } from "@/lib/apiClient";
import { sanitizeRedirectPath } from "@/lib/authRole";
import type { ThemeMode } from "@/types/operations";

interface LoginPageProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
}

function mapLoginError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "Invalid email or password, or your account is temporarily locked.";
    }
    if (error.status === 429) {
      const wait = error.retryAfterSeconds ?? 60;
      return `Too many sign-in attempts. Please wait ${wait} seconds and try again.`;
    }
    if (error.status === 503) {
      return "Authentication service is temporarily unavailable. Please try again shortly.";
    }
    return "Sign-in could not be completed. Please verify your details and try again.";
  }
  return "Unable to reach the server. Check your connection and try again.";
}

export function LoginPage({ theme, onToggleTheme }: LoginPageProps) {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const rawFrom = (location.state as { from?: string } | null)?.from;
  const redirectTo = sanitizeRedirectPath(rawFrom, "/");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) {
      return;
    }

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !password) {
      setErrorMessage("Please enter both your corporate email and password.");
      return;
    }

    setErrorMessage(null);
    setSubmitting(true);
    try {
      const authenticatedUser = await login(trimmedEmail, password);
      if (authenticatedUser.must_change_password) {
        navigate("/change-password", { replace: true });
      } else {
        navigate(redirectTo, { replace: true });
      }
    } catch (error) {
      setErrorMessage(mapLoginError(error));
    } finally {
      setSubmitting(false);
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
        <ThemeToggle theme={theme} onToggle={onToggleTheme} />
      </div>

      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <div className="w-full max-w-md rounded-xl border border-borderSubtle bg-surface p-6 shadow-card sm:p-8">
          <div className="mb-6">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              Sign in to EnterpriseOS
            </h1>
            <p className="mt-1.5 text-xs leading-relaxed text-inkMuted">
              Access is restricted to administrator-provisioned accounts. Sessions
              are held in memory and cleared on page reload.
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

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            <div>
              <label
                htmlFor="login-email"
                className="block text-xs font-medium text-inkMuted"
              >
                Corporate Email
              </label>
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                disabled={submitting}
                placeholder="name@enterpriseos.local"
                className="mt-1.5 h-10 w-full rounded-md border border-borderSubtle bg-elevated px-3 text-sm text-ink placeholder:text-inkSubtle transition-colors focus:border-primary focus:outline-none disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-xs font-medium text-inkMuted"
              >
                Password
              </label>
              <div className="relative mt-1.5">
                <input
                  id="login-password"
                  name="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  disabled={submitting}
                  className="h-10 w-full rounded-md border border-borderSubtle bg-elevated pl-3 pr-16 text-sm text-ink placeholder:text-inkSubtle transition-colors focus:border-primary focus:outline-none disabled:opacity-60"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-[11px] font-medium text-inkMuted transition-colors hover:text-ink"
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-2 flex h-10 w-full items-center justify-center rounded-md bg-primary px-4 text-sm font-medium text-white transition-opacity hover:opacity-95 focus:outline-none focus:ring-2 focus:ring-primary/40 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="mt-6 border-t border-borderSubtle pt-4 text-center text-[11px] text-inkSubtle">
            Need an account or password reset? Contact your EnterpriseOS
            Administrator.
          </p>
        </div>
      </main>
    </div>
  );
}
