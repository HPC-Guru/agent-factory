import type { Metadata, Viewport } from "next";
import { Martian_Mono, Montserrat, Plus_Jakarta_Sans } from "next/font/google";

import { Providers } from "@/components/providers/providers";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";

import "./globals.css";

// Precision Matrix type: geometric caps for display and the wordmark (Montserrat, the open
// counterpart of the kit's Proxima Nova), a humanist geometric for UI, and an extended-capable mono.
const display = Montserrat({
  subsets: ["latin"],
  variable: "--font-brand",
  display: "swap",
});

const ui = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-ui",
  display: "swap",
});

const mono = Martian_Mono({
  subsets: ["latin"],
  variable: "--font-martian",
  axes: ["wdth"],
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "Agent Factory", template: "%s · Agent Factory" },
  description:
    "Describe a job. Agent Factory researches it, builds a cited persona, and deploys an agent that checks its work.",
  applicationName: "Agent Factory",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f1f5f9" },
    { media: "(prefers-color-scheme: dark)", color: "#1e293b" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${display.variable} ${ui.variable} ${mono.variable} h-full`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="min-h-full">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
