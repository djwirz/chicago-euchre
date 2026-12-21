import { describe, expect, it } from 'vitest';
import { bidLog, bidOptions, bidWords, pickBid, trickChoices, trumpChoices } from './bidding.ts';
import type { Bid, LegalMove, View } from './protocol.ts';

const bid = (tricks: number, trump: Bid['trump'], alone = false): LegalMove =>
  ({ kind: 'bid', bid: { tricks, trump, alone }, card: null, count: null }) as LegalMove;
const pass = { kind: 'pass', bid: null, card: null, count: null } as LegalMove;

const legal = [pass, bid(4, 'C'), bid(4, null), bid(5, 'H'), bid(10, 'H'), bid(10, 'H', true)];

describe('bid options', () => {
  const options = bidOptions(legal);
  it('reads pass and bids from legal, and only those', () => {
    expect(options.canPass).toBe(true);
    expect(options.bids).toHaveLength(5);
    expect(bidOptions([]).canPass).toBe(false);
    expect(bidOptions([{ kind: 'play', bid: null, card: { rank: 11, suit: 'H' }, count: null }]).bids).toEqual([]);
  });

  it('lists the numbers and trumps the server allowed', () => {
    expect(trickChoices(options)).toEqual([4, 5, 10]);
    expect(trumpChoices(options, 4)).toEqual({ trumps: ['C', null], alone: false });
    expect(trumpChoices(options, 10)).toEqual({ trumps: ['H'], alone: true });
    expect(trumpChoices(options, 6)).toEqual({ trumps: [], alone: false });
  });

  it('names only a legal bid, never builds one', () => {
    expect(pickBid(options, 4, null, false)).toEqual({ tricks: 4, trump: null, alone: false });
    expect(pickBid(options, 10, 'H', true)).toEqual({ tricks: 10, trump: 'H', alone: true });
    expect(pickBid(options, 5, 'S', false)).toBeNull();
    expect(pickBid(options, 5, undefined, false)).toBeNull();
    expect(pickBid(options, null, 'H', false)).toBeNull();
  });
});

describe('words', () => {
  it('words a bid', () => {
    expect(bidWords({ tricks: 6, trump: 'H', alone: false })).toBe('6 hearts');
    expect(bidWords({ tricks: 4, trump: null, alone: false })).toBe('4 no-trump');
    expect(bidWords({ tricks: 10, trump: 'S', alone: true })).toBe('10 spades alone');
  });

  it('logs who bid what, with you as You', () => {
    const view = {
      you: 0,
      players: [{ seat: 0, name: 'Me' }, { seat: 1, name: 'Sam' }],
      bidding: [
        { seat: 1, bid: { tricks: 5, trump: 'D', alone: false } },
        { seat: 0, bid: null },
      ],
    } as unknown as View;
    expect(bidLog(view)).toEqual([
      { seat: 1, name: 'Sam', text: '5 diamonds' },
      { seat: 0, name: 'You', text: 'pass' },
    ]);
  });
});
