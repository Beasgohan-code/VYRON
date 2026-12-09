import { describe, expect, it } from "vitest";
import { applyMove, moveRequest, rowAt } from "./reorder";

/** Five 40 px rows starting at y = 100. */
const rows = Array.from({ length: 5 }, (_, index) => ({
  top: 100 + index * 40,
  bottom: 140 + index * 40,
}));

describe("rowAt", () => {
  it("picks the row whose centre the finger has passed", () => {
    expect(rowAt(rows, 105)).toBe(0);
    expect(rowAt(rows, 119)).toBe(0); // still in the top half of row 0
    expect(rowAt(rows, 121)).toBe(1); // past its midpoint (120)
    expect(rowAt(rows, 230)).toBe(3);
  });

  it("clamps instead of returning nothing at the ends", () => {
    expect(rowAt(rows, 0)).toBe(0);
    expect(rowAt(rows, -60)).toBe(0);
    expect(rowAt(rows, 10_000)).toBe(4);
  });

  it("has no answer for an empty queue", () => {
    expect(rowAt([], 120)).toBe(-1);
  });
});

describe("moveRequest", () => {
  it("speaks the server's language: 1-based", () => {
    expect(moveRequest(3, 0, 5)).toEqual({ from: 4, to: 1 });
    expect(moveRequest(0, 2, 5)).toEqual({ from: 1, to: 3 });
  });

  it("says nothing when nothing would move", () => {
    expect(moveRequest(2, 2, 5)).toBeNull();
    expect(moveRequest(0, 1, 1)).toBeNull();
    expect(moveRequest(-1, 2, 5)).toBeNull();
    expect(moveRequest(0, 5, 5)).toBeNull();
    expect(moveRequest(1.5, 2, 5)).toBeNull();
  });
});

describe("applyMove", () => {
  it("matches QueueManager.move: remove, then insert", () => {
    expect(applyMove(["a", "b", "c", "d", "e"], 1, 3)).toEqual(["a", "c", "d", "b", "e"]);
    expect(applyMove(["a", "b", "c", "d", "e"], 3, 0)).toEqual(["d", "a", "b", "c", "e"]);
    expect(applyMove(["a", "b"], 0, 1)).toEqual(["b", "a"]);
  });

  it("returns the same array when the move is a no-op", () => {
    const items = ["a", "b", "c"];
    expect(applyMove(items, 1, 1)).toBe(items);
    expect(applyMove(items, 0, 9)).toBe(items);
  });

  it("does not mutate the list it was given", () => {
    const items = ["a", "b", "c"];
    applyMove(items, 0, 2);
    expect(items).toEqual(["a", "b", "c"]);
  });

  it("agrees with the request it would send", () => {
    // The preview a listener sees while dragging must be the order the server
    // lands on — otherwise the row snaps back once the answer arrives.
    const items = ["a", "b", "c", "d"];
    const request = moveRequest(2, 0, items.length);
    expect(request).not.toBeNull();
    const preview = applyMove(items, request!.from - 1, request!.to - 1);
    expect(preview).toEqual(["c", "a", "b", "d"]);
  });
});
