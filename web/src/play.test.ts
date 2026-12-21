import { describe, expect, it, vi } from 'vitest';
import { TrickPacer } from './pacer.ts';
import { cardWords, handSummary, leadSeat, playStatus, scoreRows } from './play.ts';
import type { View } from './protocol.ts';

const names = ['Me', 'Sam', 'Lee', 'Pat'];
const players = names.map((name, seat) => ({ seat, team: seat % 2, name, away: false, cards: 10, sitting_out: false, dealer: false }));
const view = (over: Partial<View> = {}): View =>
  ({
    you: 0,
    phase: 'play',
    players,
    scores: [10, 4],
    winner: null,
    last_hand: null,
    trick: [],
    last_trick: [],
    last_trick_winner: null,
    acting: [0],
    contract: null,
    ...over,
  }) as View;
const play = (seat: number, rank = 10, suit: 'H' = 'H') => ({ seat, card: { rank, suit } });

describe('words', () => {
  it('names cards', () => {
    expect(cardWords({ rank: 11, suit: 'H' })).toBe('jack of hearts');
    expect(cardWords({ rank: 14, suit: 'S' })).toBe('ace of spades');
    expect(cardWords({ rank: 10, suit: 'C' })).toBe('10 of clubs');
  });
});

describe('the score board', () => {
  it('puts your team first, wherever you sit', () => {
    expect(scoreRows(view()).rows).toEqual([
      { label: 'Us', value: 10 },
      { label: 'Them', value: 4 },
    ]);
    const odd = scoreRows(view({ you: 1 }));
    expect(odd.rows.map((r) => [r.label, r.value])).toEqual([['Us', 4], ['Them', 10]]);
  });

  it('marks the winner as a row and shows the last hand change, signs included', () => {
    const v = view({ winner: 1, last_hand: { thrown_in: false, contract: null, tricks: [], made: true, deltas: [-6, 3] } });
    const { rows, winner } = scoreRows(v);
    expect(winner).toBe(1);
    expect(rows.map((r) => r.change)).toEqual([-6, 3]);
    expect(scoreRows(view({ winner: 0 })).winner).toBe(0);
  });

  it('words the hand that just ended', () => {
    const made = view({
      last_hand: { thrown_in: false, contract: { seat: 1, bid: { tricks: 6, trump: 'H', alone: false } }, tricks: [3, 7], made: true, deltas: [3, 6] },
    });
    expect(handSummary(made)).toBe('Sam bid 6 hearts and took 7: made it. Us +3, Them +6.');
    const missed = view({
      last_hand: { thrown_in: false, contract: { seat: 0, bid: { tricks: 5, trump: null, alone: false } }, tricks: [2, 8], made: false, deltas: [-5, 8] },
    });
    expect(handSummary(missed)).toBe('You bid 5 no-trump and took 2: missed. Us −5, Them +8.');
    expect(handSummary(view({ last_hand: { thrown_in: true, contract: null, tricks: [], made: null, deltas: [] } }))).toBe(
      'Everyone passed. The cards were thrown in.',
    );
    expect(handSummary(view())).toBe('');
  });
});

describe('the lead', () => {
  it('is the first card, or whoever acts on an empty trick', () => {
    expect(leadSeat([play(2), play(3)], view())).toBe(2);
    expect(leadSeat([], view({ acting: [1] }))).toBe(1);
    expect(leadSeat([], view({ phase: 'bid' }))).toBeNull();
  });
});

describe('the trick pacer', () => {
  const setup = () => {
    const timers: { fn: () => void; ms: number }[] = [];
    const onChange = vi.fn();
    const pacer = new TrickPacer({ holdMs: 1500, onChange, setTimer: (fn, ms) => timers.push({ fn, ms }), clearTimer: () => {} });
    return { pacer, timers, onChange };
  };
  const three = view({ trick: [play(1), play(2), play(3)], acting: [0] });
  const won = view({ trick: [], last_trick: [play(1), play(2), play(3), play(0)], last_trick_winner: 2, acting: [2] });

  it('holds a finished trick, then shows the table as it is', () => {
    const { pacer, timers, onChange } = setup();
    pacer.feed(three);
    pacer.feed(won);
    expect(pacer.center(won)).toMatchObject({ held: true, winner: 2 });
    expect(pacer.center(won).plays).toHaveLength(4);
    expect(timers[0]!.ms).toBe(1500);
    const next = view({ trick: [play(2, 12)], last_trick: won.last_trick, last_trick_winner: 2, acting: [3] });
    pacer.feed(next);
    expect(pacer.center(next).held).toBe(true); // the new lead waits behind the held trick
    timers[0]!.fn();
    expect(onChange).toHaveBeenCalled();
    expect(pacer.center(next)).toEqual({ plays: next.trick, winner: null, held: false });
  });

  it('never holds on a first view, including a reconnect with a trick under way', () => {
    const { pacer, timers } = setup();
    pacer.feed(won);
    expect(timers).toHaveLength(0);
    expect(pacer.center(won).held).toBe(false);
  });

  it('keeps the last trick on the table when the game is over', () => {
    const { pacer, timers } = setup();
    const over = view({ phase: 'over', trick: [], last_trick: won.last_trick, last_trick_winner: 2, winner: 0 });
    pacer.feed(three);
    pacer.feed(over);
    timers[0]!.fn();
    expect(pacer.center(over)).toMatchObject({ held: false, winner: 2 });
  });
});

describe('the play status line', () => {
  it('gives the score, the target and the contract in one line', () => {
    expect(playStatus(view({ target: 40 }))).toBe('Us 10 · Them 4 · to 40');
    expect(playStatus(view({ target: 40, contract: { seat: 1, bid: { tricks: 6, trump: 'H', alone: false } } }))).toBe(
      'Us 10 · Them 4 · to 40 · 6 hearts, Sam',
    );
  });
});
