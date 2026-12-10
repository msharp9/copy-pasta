import { describe, expect, it } from "vitest";

import { cn } from "@/lib/utils";

describe("cn", () => {
  it("joins class names and drops falsy ones", () => {
    expect(cn("flex", false, undefined, "gap-2")).toBe("flex gap-2");
  });

  it("lets a later Tailwind class override a conflicting one", () => {
    expect(cn("px-2", "px-4")).toBe("px-4");
  });
});
