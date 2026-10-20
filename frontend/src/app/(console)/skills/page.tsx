import type { Metadata } from "next";
import { Suspense } from "react";

import { SkillsLibraryScreen } from "./skills-library-screen";

export const metadata: Metadata = { title: "Skills library" };

export default function SkillsLibraryPage() {
  return (
    <Suspense>
      <SkillsLibraryScreen />
    </Suspense>
  );
}
