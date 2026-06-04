"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { createPaperEventsUrl, parsePaperEventMessage } from "@/lib/ws";
import { useSettings } from "@/providers/settings-provider";
import type { PaperEventMessage } from "@/types/api";
import { cn } from "@/lib/cn";

type ToastTone = "default" | "positive" | "negative" | "warning";

interface Toast {
  id: number;
  tone: ToastTone;
  text: string;
}

const MAX_BACKOFF_MS = 12_000;

function buildToast(event: PaperEventMessage): { tone: ToastTone; text: string } {
  const contractLabel = `${event.order.side.toUpperCase()} ${event.order.option_type.toUpperCase()} ${Math.round(event.order.strike * 100)}c`;
  if (event.type === "order_filled") {
    return { tone: "positive", text: `${contractLabel} filled.` };
  }
  if (event.type === "order_rejected") {
    return { tone: "negative", text: event.message ?? `${contractLabel} rejected.` };
  }
  if (event.type === "order_canceled") {
    return { tone: "warning", text: `${contractLabel} canceled.` };
  }
  if (event.type === "order_expired") {
    return { tone: "warning", text: `${contractLabel} expired.` };
  }
  if (event.type === "order_modified") {
    return { tone: "default", text: `${contractLabel} updated.` };
  }
  if (event.type === "order_working") {
    return { tone: "default", text: `${contractLabel} is now working.` };
  }
  return { tone: "default", text: `${contractLabel} accepted.` };
}

export function PaperEventsProvider({ children }: { children: React.ReactNode }) {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const attemptRef = useRef(0);
  const toastIdRef = useRef(0);

  useEffect(() => {
    if (!settings.paperAccountId || !settings.apiBaseUrl) {
      return;
    }

    let closed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;

    const pushToast = (tone: ToastTone, text: string) => {
      toastIdRef.current += 1;
      const id = toastIdRef.current;
      setToasts((current) => [...current.slice(-3), { id, tone, text }]);
      window.setTimeout(() => {
        setToasts((current) => current.filter((toast) => toast.id !== id));
      }, 5000);
    };

    const connect = () => {
      socket = new WebSocket(createPaperEventsUrl(settings.apiBaseUrl, settings.paperAccountId));

      socket.onopen = () => {
        attemptRef.current = 0;
      };

      socket.onmessage = (rawEvent) => {
        const message = parsePaperEventMessage(rawEvent.data);
        if (message.type === "connected") {
          return;
        }
        if (message.type === "error") {
          pushToast("negative", message.message);
          return;
        }
        if (message.type === "order_accepted") {
          return;
        }
        void Promise.all([
          queryClient.invalidateQueries({ queryKey: ["paper-portfolio"] }),
          queryClient.invalidateQueries({ queryKey: ["paper-orders"] }),
          queryClient.invalidateQueries({
            queryKey: ["option-chain", settings.apiBaseUrl, message.order.underlying_ticker]
          })
        ]);
        const toast = buildToast(message);
        pushToast(toast.tone, toast.text);
      };

      socket.onclose = () => {
        if (closed) {
          return;
        }
        attemptRef.current += 1;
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
  }, [queryClient, settings.apiBaseUrl, settings.paperAccountId]);

  return (
    <>
      {children}
      <div className="toast-stack" aria-live="polite" aria-atomic="true">
        {toasts.map((toast) => (
          <div key={toast.id} className={cn("toast-card", `toast-card--${toast.tone}`)}>
            {toast.text}
          </div>
        ))}
      </div>
    </>
  );
}
