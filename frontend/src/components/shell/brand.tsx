import Image from "next/image";
import Link from "next/link";

import { cn } from "@/lib/utils";

/**
 * Horizontal brand lockup for headers (32–48px tall per the Precision Matrix kit): the squircle
 * brandmark from the kit beside the wordmark set live, so it stays crisp and follows the theme.
 */
export function Brand({ className, href = "/" }: { className?: string; href?: string }) {
  return (
    <Link href={href} className={cn("group inline-flex items-center gap-2.5 rounded-lg outline-offset-4", className)}>
      <BrandIcon size={36} className="transition-transform duration-300 group-hover:scale-[1.04]" />
      <span className="flex flex-col leading-none">
        <span className="wordmark text-[13px] text-foreground">Agent Factory</span>
        <span className="tagline mt-1 text-[8px] text-signal-ink">AI Assembly Line</span>
      </span>
    </Link>
  );
}

/** The 3D kit's bevelled squircle brandmark (favicon / launcher / avatar variant). */
export function BrandIcon({ size = 36, className }: { size?: number; className?: string }) {
  return (
    <Image
      src="/brand/icon-3d.png"
      alt=""
      width={size}
      height={size}
      unoptimized
      priority
      className={cn("shrink-0 rounded-[17%] shadow-[0_4px_14px_-4px_var(--glow)]", className)}
    />
  );
}

/**
 * Main 3D logo: the AF fibre-optic monogram flowing into the cognitive profile, above the extruded
 * AGENT FACTORY wordmark and AI ASSEMBLY LINE tagline. Artwork for dark surfaces.
 */
export function BrandLogo({ width = 420, className }: { width?: number; className?: string }) {
  return (
    <Image
      src="/brand/logo-3d.png"
      alt="Agent Factory — AI Assembly Line"
      width={width}
      height={Math.round((width * 644) / 840)}
      unoptimized
      priority
      className={cn("select-none", className)}
    />
  );
}

/** Neural-core micro badge, for stamps and watermarks. */
export function BrandBadge({ size = 48, className }: { size?: number; className?: string }) {
  return (
    <Image
      src="/brand/badge-micro.png"
      alt=""
      width={size}
      height={size}
      unoptimized
      className={cn("shrink-0 rounded-full", className)}
    />
  );
}
