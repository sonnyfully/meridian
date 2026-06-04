"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { getPaperBook } from "@/lib/api";
import { createPaperBookUrl, parsePaperBookMessage } from "@/lib/ws";
import { useSettings } from "@/providers/settings-provider";
import type { LiveStatus, PaperBookSnapshot } from "@/types/api";

const MAX_BACKOFF_MS = 12_000;

export function usePaperBook(
  ticker: string,
  selection: { expiry: string; strike: number; optionType: "call" | "put" } | null
) {
  const { settings } = useSettings();
  const selectionExpiry = selection?.expiry ?? null;
  const selectionStrike = selection?.strike ?? null;
  const selectionOptionType = selection?.optionType ?? null;
  const [snapshot, setSnapshot] = useState<PaperBookSnapshot | null>(null);
  const [status, setStatus] = useState<LiveStatus>("offline");
  const [error, setError] = useState<string | null>(null);
  const attemptRef = useRef(0);

  const query = useQuery({
    queryKey: ["paper-book", settings.apiBaseUrl, ticker, selectionExpiry, selectionStrike, selectionOptionType],
    queryFn: () =>
      getPaperBook(
        settings.apiBaseUrl,
        ticker,
        selectionExpiry ?? "",
        selectionStrike ?? 0,
        selectionOptionType ?? "call"
      ),
    enabled: Boolean(ticker && selection),
    staleTime: 30_000
  });

  useEffect(() => {
    setSnapshot(query.data ?? null);
  }, [query.data]);

  useEffect(() => {
    if (!ticker || !selection) {
      setStatus("offline");
      setSnapshot(null);
      return;
    }

    let closed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;

    const connect = () => {
      setStatus(attemptRef.current === 0 ? "reconnecting" : "stale");
      socket = new WebSocket(
        createPaperBookUrl(
          settings.apiBaseUrl,
          ticker,
          selectionExpiry!,
          selectionStrike!,
          selectionOptionType!
        )
      );

      socket.onopen = () => {
        attemptRef.current = 0;
        setStatus("live");
        setError(null);
      };

      socket.onmessage = (event) => {
        const message = parsePaperBookMessage(event.data);
        if (message.type === "snapshot") {
          setSnapshot(message.book);
          setStatus("live");
          return;
        }
        setError(message.message);
        setStatus("stale");
      };

      socket.onerror = () => {
        setStatus("stale");
      };

      socket.onclose = () => {
        if (closed) {
          return;
        }
        attemptRef.current += 1;
        setStatus("reconnecting");
        reconnectTimer = window.setTimeout(connect, Math.min(1000 * 2 ** attemptRef.current, MAX_BACKOFF_MS));
      };
    };

    connect();

    return () => {
      closed = true;
      if (reconnectTimer) {
        window.clearTimeout(reconnectTimer);
      }
      socket?.close();
    };
  }, [selectionExpiry, selectionOptionType, selectionStrike, settings.apiBaseUrl, ticker]);

  return {
    book: snapshot ?? query.data ?? null,
    status,
    error: error ?? (query.error instanceof Error ? query.error.message : null)
  };
}
