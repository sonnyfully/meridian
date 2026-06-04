"use client";

import type { CreatePaperPushSubscriptionRequest, PaperAlertEvent } from "@/types/api";

function randomToken(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
}

export async function ensureAlertWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return null;
  }
  return navigator.serviceWorker.register("/alert-worker.js", { scope: "/" });
}

export function buildLocalPushSubscription(): CreatePaperPushSubscriptionRequest {
  return {
    endpoint: `local://meridian-alert-worker/${randomToken()}`,
    key_p256dh: randomToken(),
    key_auth: randomToken(),
    enabled: true,
  };
}

export async function notifyAlertWorker(event: PaperAlertEvent): Promise<void> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return;
  }
  const registration = await navigator.serviceWorker.ready;
  registration.active?.postMessage({
    type: "meridian-alert-event",
    event,
  });
}
