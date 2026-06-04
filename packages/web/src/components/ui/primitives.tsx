"use client";

import { useMemo } from "react";

import { cn } from "@/lib/cn";
import type { LiveStatus } from "@/types/api";

export function Button({
  className,
  variant = "primary",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
}) {
  return <button className={cn("ui-button", `ui-button--${variant}`, className)} {...props} />;
}

export function Input(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn("ui-input", props.className)} {...props} />;
}

export function Select(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={cn("ui-select", props.className)} {...props} />;
}

export function Badge({
  children,
  tone = "default",
  className
}: {
  children: React.ReactNode;
  tone?: "default" | "accent" | "theta" | "positive" | "negative" | "warning" | "live";
  className?: string;
}) {
  return <span className={cn("ui-badge", `ui-badge--${tone}`, className)}>{children}</span>;
}

export function LivePill({
  status,
  label
}: {
  status: LiveStatus;
  label?: string;
}) {
  const text = useMemo(() => {
    if (label) {
      return label;
    }
    if (status === "live") {
      return "Live";
    }
    if (status === "reconnecting") {
      return "Reconnecting";
    }
    if (status === "stale") {
      return "Stale";
    }
    return "Offline";
  }, [label, status]);

  return (
    <span className={cn("live-pill", `live-pill--${status}`)}>
      <span className="live-pill__dot" />
      {text}
    </span>
  );
}

export function Panel({
  children,
  title,
  eyebrow,
  aside,
  className,
  titleClassName,
  titleProps
}: {
  children: React.ReactNode;
  title?: string;
  eyebrow?: string;
  aside?: React.ReactNode;
  className?: string;
  titleClassName?: string;
  titleProps?: React.HTMLAttributes<HTMLHeadingElement>;
}) {
  return (
    <section className={cn("panel", className)}>
      {(title || eyebrow || aside) && (
        <header className="panel__header">
          <div>
            {eyebrow ? <div className="panel__eyebrow">{eyebrow}</div> : null}
            {title ? (
              <h2 className={cn("panel__title", titleClassName)} {...titleProps}>
                {title}
              </h2>
            ) : null}
          </div>
          {aside ? <div className="panel__aside">{aside}</div> : null}
        </header>
      )}
      {children}
    </section>
  );
}

export function Metric({
  label,
  value,
  change,
  tone = "default"
}: {
  label: string;
  value: string;
  change?: string;
  tone?: "default" | "positive" | "negative" | "accent";
}) {
  return (
    <div className={cn("metric", `metric--${tone}`)}>
      <div className="metric__label">{label}</div>
      <div className="metric__value">{value}</div>
      {change ? <div className="metric__change">{change}</div> : null}
    </div>
  );
}

export function Tabs<T extends string>({
  value,
  onChange,
  items
}: {
  value: T;
  onChange: (value: T) => void;
  items: Array<{ label: string; value: T }>;
}) {
  return (
    <div className="ui-tabs" role="tablist">
      {items.map((item) => (
        <button
          key={item.value}
          type="button"
          role="tab"
          aria-selected={item.value === value}
          className={cn("ui-tabs__tab", item.value === value && "ui-tabs__tab--active")}
          onClick={() => onChange(item.value)}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export function Tooltip({
  label,
  children
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <span className="ui-tooltip" title={label}>
      {children}
    </span>
  );
}

export function Table({
  children,
  className
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return <div className={cn("ui-table", className)}>{children}</div>;
}

export function Drawer({
  open,
  title,
  children
}: {
  open: boolean;
  title: string;
  children: React.ReactNode;
}) {
  if (!open) {
    return null;
  }
  return (
    <div className="ui-drawer" role="dialog" aria-label={title}>
      <div className="ui-drawer__backdrop" />
      <div className="ui-drawer__panel">
        <div className="ui-drawer__title">{title}</div>
        {children}
      </div>
    </div>
  );
}

export function Dialog({
  open,
  title,
  children
}: {
  open: boolean;
  title: string;
  children: React.ReactNode;
}) {
  if (!open) {
    return null;
  }
  return (
    <div className="ui-dialog" role="dialog" aria-label={title}>
      <div className="ui-dialog__backdrop" />
      <div className="ui-dialog__panel">
        <div className="ui-dialog__title">{title}</div>
        {children}
      </div>
    </div>
  );
}
