import { describe, expect, it, vi } from "vitest";

import { ApiError, getContracts } from "@/lib/api";

describe("api client", () => {
  it("wraps fetch network failures in an ApiError with a helpful message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }) as typeof fetch
    );

    await expect(getContracts("http://127.0.0.1:8000")).rejects.toMatchObject<ApiError>({
      message:
        "Unable to reach the Meridian API at http://127.0.0.1:8000. Check that the API is running and that CORS allows this frontend origin.",
      status: 0,
    });
  });
});
