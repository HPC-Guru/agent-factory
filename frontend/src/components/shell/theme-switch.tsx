"use client";

import { Monitor, Moon, Sun } from "lucide-react";

import { Segmented } from "@/components/ui/segmented";
import { setThemePreference, type ThemePreference, useThemePreference } from "@/lib/theme";

export function ThemeSwitch({ className }: { className?: string }) {
  const preference = useThemePreference();
  return (
    <Segmented<ThemePreference>
      label="Theme"
      value={preference}
      onChange={setThemePreference}
      className={className}
      itemClassName="w-8 px-0"
      options={[
        { value: "light", label: <Sun className="size-3.5" />, ariaLabel: "Light theme" },
        { value: "system", label: <Monitor className="size-3.5" />, ariaLabel: "Match system theme" },
        { value: "dark", label: <Moon className="size-3.5" />, ariaLabel: "Dark theme" },
      ]}
    />
  );
}
