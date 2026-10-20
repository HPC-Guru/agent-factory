"use client";

import { usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { useAuthState } from "@/lib/api/queries";

/** Console routes need a signed-in owner; first run goes to setup. */
export function AuthGate({ children }: { children: ReactNode }) {
  const auth = useAuthState();
  const router = useRouter();
  const pathname = usePathname();
  const signedIn = Boolean(auth.data?.user);

  useEffect(() => {
    if (!auth.data) return;
    if (auth.data.needs_setup) router.replace("/login?mode=setup");
    else if (!auth.data.user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [auth.data, pathname, router]);

  if (auth.isError) {
    return (
      <div className="grid min-h-dvh place-items-center p-6">
        <div className="surface max-w-md p-6">
          <p className="eyebrow">Connection</p>
          <h1 className="display mt-2 text-2xl">Can’t reach the Agent Factory API</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            {auth.error instanceof Error ? auth.error.message : "The API did not respond."} Check that the{" "}
            <code className="font-mono">api</code> service is running, then reload.
          </p>
        </div>
      </div>
    );
  }

  if (!signedIn) {
    return (
      <div className="grid min-h-dvh place-items-center" aria-busy="true" aria-live="polite">
        <span className="eyebrow animate-pulse">Checking credentials…</span>
      </div>
    );
  }

  return children;
}
