import { Link } from "react-router-dom";

interface AccessDeniedPageProps {
  requiredRoleLabel?: string;
}

export function AccessDeniedPage({ requiredRoleLabel }: AccessDeniedPageProps) {
  return (
    <div className="mx-auto my-12 max-w-lg rounded-xl border border-borderSubtle bg-surface p-6 text-center shadow-card sm:p-8">
      <p className="font-mono text-xs font-semibold uppercase tracking-wider text-danger">
        HTTP 403 · Access Denied
      </p>
      <h1 className="mt-2 text-lg font-semibold text-ink">
        Insufficient Permissions
      </h1>
      <p className="mt-2 text-xs leading-relaxed text-inkMuted">
        {requiredRoleLabel
          ? `This workspace section is restricted to ${requiredRoleLabel} accounts.`
          : "Your current role does not have access to this workspace section."}
      </p>
      <div className="mt-6">
        <Link
          to="/"
          className="inline-flex h-9 items-center justify-center rounded-md bg-primary px-4 text-xs font-medium text-white transition-opacity hover:opacity-95"
        >
          Return to My Dashboard
        </Link>
      </div>
    </div>
  );
}
