import { describe, expect, it, vi } from "vitest";

import { shuffleWith } from "../gameRandom";

describe("shuffleWith", () => {
  it("shuffles deterministically without mutating the source", () => {
    const source = ["a", "b", "c"];
    const random = vi.fn().mockReturnValueOnce(0.5).mockReturnValueOnce(0);
    expect(shuffleWith(source, random)).toEqual(["c", "a", "b"]);
    expect(source).toEqual(["a", "b", "c"]);
    expect(random).toHaveBeenCalledTimes(2);
  });

  it("shuffles left and right lists independently", () => {
    const left = shuffleWith(["l1", "l2"], () => 0);
    const right = shuffleWith(["r1", "r2"], () => 0.99);
    expect(left).toEqual(["l2", "l1"]);
    expect(right).toEqual(["r1", "r2"]);
  });
});
