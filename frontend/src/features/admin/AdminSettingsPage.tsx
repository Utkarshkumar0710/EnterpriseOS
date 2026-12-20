import { useCallback, useEffect, useState } from "react";
import { ApiError } from "@/lib/apiClient";
import {
  getAdminSystemSettings,
  updateAdminSystemSetting,
} from "@/lib/adminApi";
import type { AdminSystemSettingsResponse } from "@/types/admin";

function HealthPill({ label, status }: { label: string; status: string }) {
  const ok = status === "ok";
  return (
    <div className="flex items-center justify-between rounded-lg border border-border bg-surface px-3 py-2 text-xs">
      <span className="font-medium text-ink">{label}</span>
      <span
        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
          ok
            ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
            : "bg-amber-500/15 text-amber-600 dark:text-amber-400"
        }`}
      >
        {status}
      </span>
    </div>
  );
}

export function AdminSettingsPage() {
  const [data, setData] = useState<AdminSystemSettingsResponse | null>(null);
  const [orgDisplayName, setOrgDisplayName] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);

  const reload = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  useEffect(() => {
    let active = true;
    async function fetchSettings() {
      try {
        const res = await getAdminSystemSettings();
        if (!active) return;
        setData(res);
        const existingOrg = res.persisted_settings.find(
          (s) => s.key === "organization.display_name",
        );
        setOrgDisplayName(
          typeof existingOrg?.value?.label === "string"
            ? existingOrg.value.label
            : res.app_name,
        );
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Failed to load system settings.",
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void fetchSettings();
    return () => {
      active = false;
    };
  }, [refreshTick]);

  async function handleSaveDisplaySetting(e: React.FormEvent) {
    e.preventDefault();
    setIsSaving(true);
    setError(null);
    setFeedback(null);
    try {
      await updateAdminSystemSetting("organization.display_name", {
        label: orgDisplayName.trim(),
      });
      setFeedback("Saved non-secret organization display setting.");
      reload();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Failed to save setting.",
      );
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            System Settings
          </h1>
          <p className="mt-1 text-sm text-inkMuted">
            Sanitized platform configuration, security boundaries, and live dependency readiness. Secrets are never exposed.
          </p>
        </div>
        <button
          type="button"
          onClick={reload}
          className="rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-ink hover:bg-surfaceAlt"
        >
          Refresh Health
        </button>
      </div>

      {feedback && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          {feedback}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {isLoading ? (
        <div className="rounded-xl border border-border bg-panel p-8 text-center text-sm text-inkMuted">
          Loading system configuration...
        </div>
      ) : data ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-border bg-panel p-5 space-y-4">
            <h2 className="text-sm font-semibold text-ink">
              Service Dependency Health
            </h2>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <HealthPill label="PostgreSQL" status={data.health.database} />
              <HealthPill label="Redis" status={data.health.redis} />
              <HealthPill label="Open Policy Agent" status={data.health.opa} />
              <HealthPill label="Ollama (Optional)" status={data.health.ollama} />
            </div>

            <h3 className="pt-2 text-xs font-semibold uppercase tracking-wider text-inkMuted">
              AI & Policy Configuration (Read-Only)
            </h3>
            <dl className="grid grid-cols-2 gap-2 text-xs">
              <dt className="text-inkMuted">LLM Provider</dt>
              <dd className="font-mono text-ink">
                {data.llm_provider} ({data.llm_default_is_mock ? "Offline Default" : "Active"})
              </dd>
              <dt className="text-inkMuted">LLM Model</dt>
              <dd className="font-mono text-ink">{data.llm_model}</dd>
              <dt className="text-inkMuted">OPA Endpoint</dt>
              <dd className="font-mono text-ink">{data.opa_url}</dd>
              <dt className="text-inkMuted">OPA Timeout</dt>
              <dd className="font-mono text-ink">
                {data.opa_timeout_ms} ms ({data.opa_fail_closed ? "Fail-Closed" : "Open"})
              </dd>
              <dt className="text-inkMuted">Provisioning Worker</dt>
              <dd className="font-mono text-ink">
                {data.provisioning_worker_enabled ? "Enabled" : "Disabled (Safe Default)"}
              </dd>
              <dt className="text-inkMuted">Approval TTL</dt>
              <dd className="font-mono text-ink">{data.access_request_ttl_hours} hours</dd>
            </dl>
          </div>

          <div className="space-y-6">
            <div className="rounded-xl border border-border bg-panel p-5 space-y-3">
              <h2 className="text-sm font-semibold text-ink">
                Rate Limits & Security Posture
              </h2>
              <dl className="grid grid-cols-2 gap-2 text-xs">
                <dt className="text-inkMuted">Environment</dt>
                <dd className="font-mono text-ink">{data.app_env}</dd>
                <dt className="text-inkMuted">Rate Window</dt>
                <dd className="font-mono text-ink">{data.rate_limit_window_seconds} s</dd>
                <dt className="text-inkMuted">Login IP Limit</dt>
                <dd className="font-mono text-ink">{data.rate_limit_login_ip_limit} / window</dd>
                <dt className="text-inkMuted">Login Email Limit</dt>
                <dd className="font-mono text-ink">{data.rate_limit_login_email_limit} / window</dd>
                <dt className="text-inkMuted">KB Query Limit</dt>
                <dd className="font-mono text-ink">{data.rate_limit_kb_query_limit} / window</dd>
                <dt className="text-inkMuted">Assistant Message Limit</dt>
                <dd className="font-mono text-ink">{data.rate_limit_assistant_message_limit} / window</dd>
              </dl>
            </div>

            <form
              onSubmit={handleSaveDisplaySetting}
              className="rounded-xl border border-border bg-panel p-5 space-y-3"
            >
              <h2 className="text-sm font-semibold text-ink">
                Safe Operational Display Settings
              </h2>
              <p className="text-xs text-inkMuted">
                Only allowlisted non-secret metadata may be updated here. Security, worker, and IAM flags remain locked.
              </p>
              <label className="block text-xs">
                <span className="text-inkMuted">Organization Display Label</span>
                <input
                  type="text"
                  required
                  value={orgDisplayName}
                  onChange={(e) => setOrgDisplayName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-border bg-surface px-3 py-2 text-ink"
                />
              </label>
              <button
                type="submit"
                disabled={isSaving}
                className="rounded-lg bg-accent px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
              >
                {isSaving ? "Saving..." : "Save Display Label"}
              </button>
            </form>
          </div>
        </div>
      ) : null}
    </div>
  );
}
