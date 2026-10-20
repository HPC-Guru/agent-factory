import type { Metadata } from "next";
import { Suspense } from "react";

import { CreateAgentScreen } from "./create-agent-screen";

export const metadata: Metadata = { title: "New agent" };

export default function NewAgentPage() {
  return (
    <Suspense>
      <CreateAgentScreen />
    </Suspense>
  );
}
