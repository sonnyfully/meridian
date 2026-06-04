"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/cn";
import { formatDateTime } from "@/lib/format";
import { useAlertCenter } from "@/providers/alert-center-provider";
import { useSettings } from "@/providers/settings-provider";
import { Badge } from "@/components/ui/primitives";

export function TopNav() {
  const pathname = usePathname() ?? "";
  const { settings } = useSettings();
  const { events, open, setOpen, unreadCount } = useAlertCenter();

  return (
    <header className="topbar">
      <div className="topbar__brand">
        <div className="topbar__brand-copy">
          <div className="topbar__title">Meridian</div>
          <div className="topbar__kicker">Paper options terminal</div>
        </div>
      </div>
      <nav className="topbar__nav">
        {[
          { href: "/markets", label: "Markets" },
          { href: "/portfolio", label: "Portfolio" },
          { href: "/risk", label: "Risk" },
          { href: "/settings", label: "Settings" }
        ].map((item) => (
          <Link
            key={item.href}
            href={item.href}
            className={cn("topbar__link", pathname.startsWith(item.href) && "topbar__link--active")}
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="topbar__meta">
        <div className="topbar__alerts">
          <button type="button" className="topbar__alert-button" onClick={() => setOpen(!open)}>
            Alerts
            <Badge tone={unreadCount ? "warning" : "default"}>{unreadCount}</Badge>
          </button>
          {open ? (
            <div className="topbar__alert-panel">
              <div className="topbar__alert-panel-header">Recent alerts</div>
              {events.length ? null : <div className="topbar__alert-empty">No alert events yet.</div>}
              {events.map((event) => (
                <div key={event.event_id} className="topbar__alert-item">
                  <strong>{event.title}</strong>
                  <span>{event.message}</span>
                  <span>{formatDateTime(event.triggered_at)}</span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
        <div className="topbar__account">
          <span className="topbar__account-label">Paper account</span>
          <Badge tone="accent">{settings.paperAccountId}</Badge>
        </div>
      </div>
    </header>
  );
}
