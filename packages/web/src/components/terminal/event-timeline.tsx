import { formatDateShort, formatDateTime } from "@/lib/format";
import type { CatalystEvent } from "@/types/api";
import { Badge, Panel } from "@/components/ui/primitives";

export function EventTimeline({
  events,
  expiries
}: {
  events: CatalystEvent[];
  expiries: string[];
}) {
  return (
    <Panel title="Catalyst Timeline" eyebrow="Calendar-Driven Volatility">
      <div className="timeline">
        {events.length === 0 ? <div className="empty-state">No scheduled catalysts in this window.</div> : null}
        {events.map((event) => {
          const postEventExpiries = expiries.filter((expiry) => new Date(expiry) > new Date(event.event_time)).length;
          const isFired = event.status === "fired";
          return (
            <div key={`${event.name}-${event.event_time}`} className="timeline__item">
              <div className="timeline__date">{formatDateShort(event.event_time)}</div>
              <div className="timeline__body">
                <div className="timeline__title">{event.name}</div>
                <div className="timeline__meta">
                  <Badge tone={isFired ? "positive" : "warning"}>{isFired ? "Fired" : "Upcoming"}</Badge>
                  <Badge tone="default">{event.category}</Badge>
                  <span>{postEventExpiries} expiries after catalyst</span>
                </div>
                {isFired && event.fired_at ? (
                  <div className="timeline__triggered">Triggered {formatDateTime(event.fired_at)}</div>
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}
