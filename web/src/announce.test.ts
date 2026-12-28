import { describe, expect, it } from 'vitest';
import { announcements } from './announce.ts';
import type { SeatInfo, View } from './protocol.ts';

const seat = (n: number, name: string | null): SeatInfo =>
  ({ seat: n, team: n % 2, name, away: false, cards: 0, sitting_out: false, dealer: false }) as SeatInfo;
const view = (move: number, names: (string | null)[], over: Partial<View> = {}): View =>
  ({
    phase: 'waiting',
    you: 0,
    move,
    notice: null,
    hand_number: 0,
    bidding: [],
    acting: [],
    contract: null,
    last_hand: null,
    players: names.map((n, i) => seat(i, n)),
    ...over,
  }) as View;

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

  describe('bidding', () => {
    const four = ['Me', 'Sam', 'Lee', 'Pat'];
    const bid = (seat: number, tricks: number | null) => ({
      seat,
      bid: tricks === null ? null : { tricks, trump: 'H' as const, alone: false },
    });
    const at = (move: number, bidding: ReturnType<typeof bid>[], acting: number[], over: Partial<View> = {}) =>
      view(move, four, { phase: 'bid', hand_number: 1, bidding, acting, ...over });

    it('says whose turn it is once', () => {
      const first = at(5, [], [1]);
      const mine = at(6, [bid(1, 4)], [0]);
      expect(announcements(first, mine)).toEqual(['Sam bid 4 hearts.', 'Your turn to bid.']);
      expect(announcements(mine, at(6, [bid(1, 4)], [0]))).toEqual([]);
    });

    it('does not repeat your own bid back to you', () => {
      const before = at(6, [bid(1, 4)], [0]);
      const after = at(7, [bid(1, 4), bid(0, 5)], [2]);
      expect(announcements(before, after)).toEqual([]);
    });

    it('says passes and who won the bid', () => {
      const before = at(8, [bid(1, 4), bid(2, null)], [3]);
      const after = view(9, four, {
        phase: 'play',
        hand_number: 1,
        bidding: [...before.bidding, bid(3, null)],
        contract: { seat: 1, bid: { tricks: 4, trump: 'H', alone: false } },
        acting: [1],
      });
      expect(announcements(before, after)).toEqual(['Pat passed.', 'Sam won the bid: 4 hearts.']);
    });

    it('says everyone passed when the cards are thrown in', () => {
      const before = at(8, [bid(1, null), bid(2, null), bid(3, null)], [0]);
      const after = at(9, [], [1], {
        hand_number: 2,
        last_hand: { thrown_in: true, contract: null, tricks: [], made: null, deltas: [] },
      });
      expect(announcements(before, after)).toEqual([
        'Everyone passed. The cards were thrown in.',
        'A new hand is dealt.',
      ]);
    });
  });

  describe('play', () => {
    const four = ['Me', 'Sam', 'Lee', 'Pat'];
    const card = (seat: number, rank: number) => ({ seat, card: { rank, suit: 'H' as const } });
    const at = (move: number, over: Partial<View>) =>
      view(move, four, { phase: 'play', hand_number: 1, trick: [], last_trick: [], acting: [1], winner: null, ...over });

    it('says other seats\' cards and your turn, once', () => {
      const before = at(10, { trick: [card(1, 11)], acting: [2] });
      const after = at(11, { trick: [card(1, 11), card(2, 14)], acting: [0] });
      expect(announcements(before, after)).toEqual(['Lee played the ace of hearts.', 'Your turn to play.']);
      expect(announcements(after, at(11, { trick: after.trick, acting: [0] }))).toEqual([]);
    });

    it('says the card that finished a trick, and not your own', () => {
      const before = at(12, { trick: [card(1, 11), card(2, 12), card(0, 9)], acting: [3] });
      const done = at(13, { trick: [], last_trick: [card(1, 11), card(2, 12), card(0, 9), card(3, 13)], last_trick_winner: 3, acting: [3] });
      expect(announcements(before, done)).toEqual(['Pat played the king of hearts.']);
    });

    it('says how the game ended', () => {
      const before = at(20, { trick: [card(1, 11), card(2, 12), card(3, 9)], acting: [0] });
      const over = at(21, { phase: 'over', trick: [], last_trick: [...before.trick, card(0, 14)], winner: 0, acting: [] });
      expect(announcements(before, over)).toEqual(['Game over. Your team won.']); // no last_hand in this fixture
    });
  });

  it('says when it is your turn to pass or discard', () => {
    const names = ['A', 'B', 'C', 'D'];
    const at = (move: number, phase: View['phase'], acting: number[]) => view(move, names, { phase, acting, hand_number: 1 });
    expect(announcements(at(1, 'bid', [1]), at(2, 'give', [0]))).toContain('Your turn to pass cards.');
    expect(announcements(at(2, 'give', [2]), at(3, 'discard', [0]))).toContain('Choose your discards.');
    expect(announcements(at(3, 'discard', [0]), at(4, 'discard', [0]))).toEqual([]);
  });
});
