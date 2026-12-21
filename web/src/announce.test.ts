import { describe, expect, it } from 'vitest';
import { announcements } from './announce.ts';
import type { SeatInfo, View } from './protocol.ts';

const seat = (n: number, name: string | null): SeatInfo =>
  ({ seat: n, team: n % 2, name, away: false, cards: 0, sitting_out: false, dealer: false }) as SeatInfo;
const view = (move: number, names: (string | null)[], over: Partial<View> = {}): View =>
  ({ phase: 'waiting', you: 0, move, notice: null, players: names.map((n, i) => seat(i, n)), ...over }) as View;

describe('announcements', () => {
  it('says nothing for the first view or a repeat', () => {
    expect(announcements(null, view(1, ['A', null, null, null]))).toEqual([]);
    const v = view(1, ['A', 'B', null, null]);
    expect(announcements(v, v)).toEqual([]);
  });

  it('names who sat down and how many are missing', () => {
    expect(announcements(view(1, ['A', null, null, null]), view(2, ['A', 'B', null, null]))).toEqual([
      'B sat down.',
      'Waiting for 2 more.',
    ]);
  });

  it('says when the hand starts', () => {
    const full = view(3, ['A', 'B', 'C', 'D'], { phase: 'bid' });
    expect(announcements(view(2, ['A', 'B', 'C', null]), full)).toEqual([
      'All seats are taken. The hand is dealt.',
    ]);
  });

  it('speaks a notice even on the same move', () => {
    const v = view(1, ['A', null, null, null], { notice: 'That seat was not found, so you have a new one.' });
    expect(announcements(v, v)).toEqual([v.notice]);
  });
});
