import { Suspense } from "react";

import { AppShell } from "@/components/shell/app-shell";
import { AuthGate } from "@/components/shell/auth-gate";

/*
 * The console is authenticated and every screen loads its data in the browser, so navigations
 * into it are allowed to block on the session check. The static shell is the loading frame below.
 */
export const instant = false;

function ConsoleLoading() {
  return (
    <div className="grid min-h-dvh place-items-center" aria-busy="true">
      <span className="eyebrow animate-pulse">Opening the console…</span>
    </div>
  );
}

export default function ConsoleLayout({ children }: LayoutProps<"/">) {
  return (
    <Suspense fallback={<ConsoleLoading />}>
      <AuthGate>
        <AppShell>{children}</AppShell>
      </AuthGate>
    </Suspense>
  );
}
