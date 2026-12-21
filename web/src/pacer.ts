// The server sends a finished trick the moment it is won: the next view has an empty `trick`
// and the cards in `last_trick`. The table would flash past it, so the page holds the finished
// trick on screen for a moment. Plays that arrive meanwhile are not lost: they are in the latest
// view and show when the hold ends. A first view (joining, or a reconnect) never holds.
import type { TrickPlay, View } from './protocol.ts';

export interface Center {
  plays: TrickPlay[];
  winner: number | null;
  /** True while a finished trick is being held. */
  held: boolean;
}

export interface PacerOptions {
  holdMs: number;
  onChange: () => void;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

/** A trick has just been completed: the table had cards in it and now has none. */
export function trickCompleted(before: View | null, now: View): boolean {
  return before !== null && before.trick.length > 0 && now.trick.length === 0 && now.last_trick.length > 0;
}

export class TrickPacer {
  private previous: View | null = null;
  private holding: { plays: TrickPlay[]; winner: number | null } | null = null;
  private timer: unknown = null;
  private opts: Required<PacerOptions>;

  constructor(options: PacerOptions) {
    this.opts = {
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
      ...options,
    };
  }

  /** Call once for each new view, in order. */
  feed(view: View): void {
    if (trickCompleted(this.previous, view)) {
      this.holding = { plays: view.last_trick, winner: view.last_trick_winner };
      if (this.timer !== null) this.opts.clearTimer(this.timer);
      this.timer = this.opts.setTimer(() => {
        this.timer = null;
        this.holding = null;
        this.opts.onChange();
      }, this.opts.holdMs);
    }
    this.previous = view;
  }

  /** What the middle of the table shows for the latest view. */
  center(view: View): Center {
    if (this.holding) return { ...this.holding, held: true };
    // When the game is over nothing follows, so the last trick stays on the table.
    if (view.phase === 'over' && view.trick.length === 0) {
      return { plays: view.last_trick, winner: view.last_trick_winner, held: false };
    }
    return { plays: view.trick, winner: null, held: false };
  }

  stop(): void {
    if (this.timer !== null) this.opts.clearTimer(this.timer);
    this.timer = null;
    this.holding = null;
  }
}
