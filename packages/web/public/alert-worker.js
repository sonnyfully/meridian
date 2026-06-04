self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener("message", (event) => {
  const data = event.data;
  if (!data || data.type !== "meridian-alert-event" || !data.event) {
    return;
  }
  const alertEvent = data.event;
  event.waitUntil(
    self.registration.showNotification(alertEvent.title, {
      body: alertEvent.message,
      tag: alertEvent.event_id,
      data: alertEvent,
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clients) => {
    if (clients.length > 0) {
      return clients[0].focus();
    }
    return self.clients.openWindow("/");
  }));
});
