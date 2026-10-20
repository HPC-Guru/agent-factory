import "@tanstack/react-query";

declare module "@tanstack/react-query" {
  interface Register {
    mutationMeta: {
      /** The calling screen shows its own error state; skip the global error toast. */
      silent?: boolean;
    };
  }
}
