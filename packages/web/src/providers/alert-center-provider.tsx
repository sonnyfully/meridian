"use client";

import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { ensureAlertWorker, notifyAlertWorker } from "@/lib/alert-worker";
import { cn } from "@/lib/cn";
import { getPaperAlertEvents } from "@/lib/api";
import { createAlertsUrl, parseAlertEventMessage } from "@/lib/ws";
import { useSettings } from "@/providers/settings-provider";
import type { PaperAlertEvent } from "@/types/api";

type ToastTone = "default" | "warning" | "negative";

interface Toast {
  id: number;
  tone: ToastTone;
  text: string;
}

interface AlertCenterContextValue {
  events: PaperAlertEvent[];
  unreadCount: number;
  open: boolean;
  setOpen: (next: boolean) => void;
}

const AlertCenterContext = createContext<AlertCenterContextValue | null>(null);
const MAX_BACKOFF_MS = 12_000;

function mergeEvents(current: PaperAlertEvent[], incoming: PaperAlertEvent): PaperAlertEvent[] {
  const deduped = [incoming, ...current.filter((event) => event.event_id !== incoming.event_id)];
  return deduped.sort((left, right) => right.triggered_at.localeCompare(left.triggered_at)).slice(0, 25);
}

function toastToneForEvent(event: PaperAlertEvent): ToastTone {
  if (event.severity === "critical") {
    return "negative";
  }
  if (event.severity === "warning") {
    return "warning";
  }
  return "default";
}

function maybeShowBrowserNotification(event: PaperAlertEvent, enabled: boolean) {
  if (!enabled || typeof window === "undefined" || !("Notification" in window)) {
    return;
  }
  if (Notification.permission !== "granted") {
    return;
  }
  new Notification(event.title, {
    body: event.message,
  });
}

export function AlertCenterProvider({ children }: { children: React.ReactNode }) {
  const { settings } = useSettings();
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<PaperAlertEvent[]>([]);
  const [open, setOpen] = useState(false);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const attemptRef = useRef(0);
  const toastIdRef = useRef(0);

  useEffect(() => {
    void ensureAlertWorker();
  }, []);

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
      setToasts((current) => [...current.slice(-2), { id, tone, text }]);
      window.setTimeout(() => {
        setToasts((current) => current.filter((toast) => toast.id !== id));
      }, 5000);
    };

    void getPaperAlertEvents(settings.apiBaseUrl, settings.paperAccountId)
      .then((response) => {
        if (!closed) {
          setEvents(response.events);
        }
      })
      .catch(() => {
        if (!closed) {
          pushToast("warning", "Alert history is temporarily unavailable.");
        }
      });

    const connect = () => {
      socket = new WebSocket(createAlertsUrl(settings.apiBaseUrl, settings.paperAccountId));

      socket.onopen = () => {
        attemptRef.current = 0;
      };

      socket.onmessage = (rawEvent) => {
        const message = parseAlertEventMessage(rawEvent.data);
        if (message.type === "connected") {
          return;
        }
        if (message.type === "error") {
          pushToast("negative", message.message);
          return;
        }
        setEvents((current) => {
          const next = mergeEvents(current, message.event);
          queryClient.setQueryData(["paper-alert-events", settings.apiBaseUrl, settings.paperAccountId], { events: next });
          return next;
        });
        pushToast(toastToneForEvent(message.event), message.event.title);
        maybeShowBrowserNotification(message.event, settings.browserNotificationsEnabled);
        if (settings.backgroundPushEnabled) {
          void notifyAlertWorker(message.event);
        }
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
  }, [queryClient, settings.apiBaseUrl, settings.backgroundPushEnabled, settings.browserNotificationsEnabled, settings.paperAccountId]);

  const value = useMemo<AlertCenterContextValue>(
    () => ({
      events,
      unreadCount: events.filter((event) => !event.read).length,
      open,
      setOpen,
    }),
    [events, open]
  );

  return (
    <AlertCenterContext.Provider value={value}>
      {children}
      <div className="toast-stack toast-stack--alerts" aria-live="polite" aria-atomic="true">
        {toasts.map((toast) => (
          <div key={toast.id} className={cn("toast-card", `toast-card--${toast.tone}`)}>
            {toast.text}
          </div>
        ))}
      </div>
    </AlertCenterContext.Provider>
  );
}

export function useAlertCenter(): AlertCenterContextValue {
  const context = useContext(AlertCenterContext);
  if (!context) {
    throw new Error("useAlertCenter must be used within AlertCenterProvider");
  }
  return context;
}
