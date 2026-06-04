"use client";

import { useEffect, useRef, useState } from "react";

import { createPriceStreamUrl, parsePriceStreamMessage } from "@/lib/ws";
import { useSettings } from "@/providers/settings-provider";
import type { LiveStatus, OptionChain, ProfileMode } from "@/types/api";

const MAX_BACKOFF_MS = 12_000;

export function usePriceStream(ticker: string, profile: ProfileMode, enabled = true) {
  const { settings } = useSettings();
  const [chain, setChain] = useState<OptionChain | null>(null);
  const [status, setStatus] = useState<LiveStatus>("offline");
  const [error, setError] = useState<string | null>(null);
  const attemptRef = useRef(0);
  const fatalRef = useRef(false);

  useEffect(() => {
    if (!enabled || !ticker) {
      setStatus("offline");
      setChain(null);
      setError(null);
      attemptRef.current = 0;
      fatalRef.current = false;
      return;
    }

    attemptRef.current = 0;
    fatalRef.current = false;
    let closed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;

    const connect = () => {
      setStatus(attemptRef.current === 0 ? "reconnecting" : "stale");
      socket = new WebSocket(createPriceStreamUrl(settings.apiBaseUrl, ticker, profile));

      socket.onopen = () => {
        attemptRef.current = 0;
        setStatus("live");
        setError(null);
      };

      socket.onmessage = (event) => {
        const message = parsePriceStreamMessage(event.data);
        if (message.type === "snapshot") {
          setChain(message.chain);
          setStatus("live");
          return;
        }
        fatalRef.current = true;
        setError(message.message);
        setStatus("stale");
        socket?.close();
      };

      socket.onerror = () => {
        setStatus("stale");
      };

      socket.onclose = () => {
        if (closed || fatalRef.current) {
          return;
        }
        attemptRef.current += 1;
        setStatus("reconnecting");
        const timeout = Math.min(1000 * 2 ** attemptRef.current, MAX_BACKOFF_MS);
        reconnectTimer = window.setTimeout(connect, timeout);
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
  }, [enabled, profile, settings.apiBaseUrl, ticker]);

  return { chain, status, error };
}
