/**
 * Reordering a queue by hand.
 *
 * The room's queue lives on the server and arrives as a numbered list. Dragging
 * a row is therefore not a local shuffle: it has to become one `move` request
 * with *1-based* positions, the same numbering `/queue` prints and the same one
 * `QueueManager.move` takes.
 *
 * The arithmetic is here, away from the DOM, because getting it wrong is subtle
 * in a way a screenshot never shows: dragging row 4 above row 1 must land at 1,
 * not 0, and dropping a row back where it started must not send anything at all.
 */

/** A row as the pointer sees it: its box in viewport coordinates. */
export interface RowBox {
  top: number;
  bottom: number;
}

/**
 * Which *0-based* row the pointer is over.
 *
 * Uses each row's midpoint rather than its top edge: while dragging, the row
 * under the finger is the one whose centre the finger has passed, which is what
 * the eye expects. Above the first row → first; below the last → last.
 */
export function rowAt(rows: RowBox[], y: number): number {
  if (rows.length === 0) return -1;
  if (y <= rows[0].top) return 0;
  for (let index = 0; index < rows.length; index += 1) {
    const middle = (rows[index].top + rows[index].bottom) / 2;
    if (y < middle) return index;
  }
  return rows.length - 1;
}

/**
 * The `move` request for a drag, in 1-based positions, or null when the drag
 * would not change anything.
 *
 * `QueueManager.move` removes the source and re-inserts it at the target, so a
 * downward drag needs no correction: moving 2 → 4 in `[a,b,c,d,e]` gives
 * `[a,c,d,b,e]`, which is exactly "b now sits after d". Dragging *up* is the
 * same operation (1-based as well), which is why both directions use the raw
 * index rather than an index adjusted for the removal.
 */
export function moveRequest(from: number, to: number, length: number): { from: number; to: number } | null {
  if (length < 2) return null;
  if (!Number.isInteger(from) || !Number.isInteger(to)) return null;
  if (from < 0 || to < 0 || from >= length || to >= length) return null;
  if (from === to) return null;
  return { from: from + 1, to: to + 1 };
}

/**
 * Where a row ends up after a move — the same rule the server applies.
 * Used to *preview* the new order while the finger is still down, so the list
 * never shows the old order for the length of a round trip.
 */
export function applyMove<T>(items: T[], from: number, to: number): T[] {
  if (from === to || from < 0 || to < 0 || from >= items.length || to >= items.length) return items;
  const next = items.slice();
  const [moved] = next.splice(from, 1);
  next.splice(to, 0, moved);
  return next;
}
