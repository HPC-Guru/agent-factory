"use client";

import { motion } from "motion/react";
import type { ReactNode } from "react";

import { ease } from "@/lib/motion";
import { cn } from "@/lib/utils";

/** Page frame: consistent gutters plus the entrance every screen shares. */
export function Page({
  children,
  className,
  wide = false,
}: {
  children: ReactNode;
  className?: string;
  wide?: boolean;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: ease.outExpo }}
      className={cn(
        "mx-auto w-full px-4 py-6 sm:px-6 lg:px-10 lg:py-9",
        wide ? "max-w-[1440px]" : "max-w-6xl",
        className,
      )}
    >
      {children}
    </motion.div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  className,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between", className)}>
      <div className="min-w-0">
        {eyebrow && <p className="eyebrow mb-2">{eyebrow}</p>}
        <h1 className="display text-3xl font-medium sm:text-4xl">{title}</h1>
        {description && <p className="mt-2 max-w-2xl text-[15px] text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/** Empty / error state with a single next step. */
export function Notice({
  icon,
  title,
  children,
  action,
  className,
}: {
  icon?: ReactNode;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn("flex flex-col items-center rounded-2xl border border-dashed px-6 py-12 text-center", className)}
    >
      {icon && (
        <div className="mb-4 grid size-11 place-items-center rounded-xl bg-muted text-muted-foreground">{icon}</div>
      )}
      <h2 className="display text-xl">{title}</h2>
      {children && <div className="mt-1.5 max-w-md text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
