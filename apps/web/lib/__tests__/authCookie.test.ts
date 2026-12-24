import { describe, expect, it } from "vitest";

import { buildAuthMarkerCookie } from "../auth";

describe("asset_auth marker cookie flags", () => {
  it("secure configuration sets Secure on both issue and clear", () => {
    const issued = buildAuthMarkerCookie(true, true);
    expect(issued).toContain("asset_auth=1");
    expect(issued).toContain("; secure");
    expect(issued).toContain("samesite=lax");
    expect(issued).toContain("path=/");

    const cleared = buildAuthMarkerCookie(false, true);
    expect(cleared).toContain("asset_auth=;");
    expect(cleared).toContain("; secure");
    expect(cleared).toContain("max-age=0");
    expect(cleared).toContain("samesite=lax");
  });

  it("non-secure configuration omits Secure on both issue and clear", () => {
    expect(buildAuthMarkerCookie(true, false)).not.toContain("; secure");
    expect(buildAuthMarkerCookie(false, false)).not.toContain("; secure");
    expect(buildAuthMarkerCookie(false, false)).toContain("max-age=0");
  });
});
