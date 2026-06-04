import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EventTimeline } from "@/components/terminal/event-timeline";
import type { CatalystEvent } from "@/types/api";

const events: CatalystEvent[] = [
  {
    name: "March CPI Release",
    event_time: "2026-04-10T12:30:00Z",
    category: "economics",
    expected_vol_impact: 0.3,
    kernel_bandwidth: 1,
    status: "upcoming",
    fired_at: null
  },
  {
    name: "FOMC March Meeting",
    event_time: "2026-03-19T18:00:00Z",
    category: "economics",
    expected_vol_impact: 0.4,
    kernel_bandwidth: 1.5,
    status: "fired",
    fired_at: "2026-03-19T18:00:00Z"
  }
];

describe("EventTimeline", () => {
  it("shows upcoming and fired catalysts with status details", () => {
    render(
      <EventTimeline
        events={events}
        expiries={["2026-04-11T16:00:00Z", "2026-05-01T16:00:00Z"]}
      />
    );

    expect(screen.getByText("Upcoming")).toBeInTheDocument();
    expect(screen.getByText("Fired")).toBeInTheDocument();
    expect(screen.getByText(/Triggered Mar/)).toBeInTheDocument();
    expect(screen.getAllByText("2 expiries after catalyst")).toHaveLength(2);
  });
});
