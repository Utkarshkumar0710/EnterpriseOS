import { useState } from "react";
import { AuthProvider } from "@/contexts/AuthContext";
import { useBackendHealth } from "@/hooks/useBackendHealth";
import { useTheme } from "@/hooks/useTheme";
import { AppRoutes } from "@/routes/AppRoutes";

export default function App() {
  const { theme, toggleTheme } = useTheme();
  const [searchQuery, setSearchQuery] = useState("");
  const { status, lastCheckedAt, refresh } = useBackendHealth();

  return (
    <AuthProvider>
      <AppRoutes
        theme={theme}
        onToggleTheme={toggleTheme}
        healthStatus={status}
        lastCheckedAt={lastCheckedAt}
        onRefreshHealth={refresh}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
      />
    </AuthProvider>
  );
}
