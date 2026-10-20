import type { Transition, Variants } from "motion/react";

/** Motion language: things "assemble" — short rise, settle on a firm spring, small stagger. */
export const ease = {
  outExpo: [0.16, 1, 0.3, 1] as const,
  inOutQuint: [0.83, 0, 0.17, 1] as const,
};

export const springs = {
  snappy: { type: "spring", stiffness: 520, damping: 38 } satisfies Transition,
  settle: { type: "spring", stiffness: 300, damping: 30 } satisfies Transition,
  stamp: { type: "spring", stiffness: 640, damping: 22, mass: 0.9 } satisfies Transition,
};

export const rise: Variants = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: 0.42, ease: ease.outExpo } },
};

export const stagger = (step = 0.045, delay = 0): Variants => ({
  hidden: {},
  show: { transition: { staggerChildren: step, delayChildren: delay } },
});

export const slideIn: Variants = {
  hidden: { opacity: 0, x: -14 },
  show: { opacity: 1, x: 0, transition: { duration: 0.36, ease: ease.outExpo } },
};
