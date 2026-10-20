"use client";

import { useEffect, useRef, useState } from "react";

import { EVENT_TYPES, type StreamEvent } from "@/lib/events";

export type StreamState = "connecting" | "open" | "reconnecting";

/**
 * Subscribe to a Server-Sent Events endpoint of the API.
 *
 * The browser's EventSource reconnects on its own and resends Last-Event-ID, so the backend
 * replays anything missed. When the hook itself re-subscribes (new URL, route shown again), it
 * resumes from the last id it saw via `after`.
 */
export function useEventStream(
  path: string | null,
  onEvent: (event: StreamEvent) => void,
  options: { after?: number } = {},
): StreamState {
  const [state, setState] = useState<StreamState>("connecting");
  const handler = useRef(onEvent);
  const lastId = useRef<number>(options.after ?? 0);

  useEffect(() => {
    handler.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (options.after !== undefined && options.after > lastId.current) lastId.current = options.after;
  }, [options.after]);

  useEffect(() => {
    if (!path) return undefined;
    const url = new URL(path, window.location.origin);
    if (lastId.current > 0) url.searchParams.set("after", String(lastId.current));
    const source = new EventSource(url.toString(), { withCredentials: true });

    const listener = (message: MessageEvent<string>) => {
      try {
        const event = JSON.parse(message.data) as StreamEvent;
        if (event.id <= lastId.current) return;
        lastId.current = event.id;
        handler.current(event);
      } catch {
        // A malformed frame is skipped; the stream itself stays open.
      }
    };

    source.onopen = () => setState("open");
    source.onerror = () => setState(source.readyState === EventSource.CLOSED ? "connecting" : "reconnecting");
    for (const type of EVENT_TYPES) source.addEventListener(type, listener);

    return () => {
      for (const type of EVENT_TYPES) source.removeEventListener(type, listener);
      source.close();
    };
  }, [path]);

  return state;
}
