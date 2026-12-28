import { describe, expect, it } from 'vitest';
import type { Card, LegalMove, SeatInfo, View } from './protocol.ts';
import { aloneLine, choiceLabel, received, receivedLine, swapChoice, swapStatus } from './swap.ts';

const card = (rank: number, suit: Card['suit']): Card => ({ rank, suit });
const choose = (kind: 'give' | 'discard', count: number): LegalMove => ({ kind, bid: null, card: null, count });
const view = (over: Partial<View> = {}): View =>
  ({
    phase: 'give',
    you: 0,
    legal: [],
    acting: [2],
    contract: { seat: 0, bid: { tricks: 10, trump: 'H', alone: true } },
    players: ['Al', 'Bo', 'Cy', 'Di'].map(
      (name, seat) => ({ seat, name, sitting_out: seat === 2 }) as SeatInfo,
    ),
    ...over,
  }) as View;

describe('swapChoice', () => {
  it('takes the kind and the count from legal', () => {
    expect(swapChoice([choose('give', 3)])).toEqual({ kind: 'give', count: 3 });
    expect(swapChoice([choose('discard', 4)])).toEqual({ kind: 'discard', count: 4 });
    expect(swapChoice([])).toBeNull();
    expect(choiceLabel({ kind: 'give', count: 1 })).toBe('Pass 1 card');
    expect(choiceLabel({ kind: 'discard', count: 3 })).toBe('Discard 3 cards');
  });
});

describe('the swap wording', () => {
  it('says who is going alone', () => {
    expect(aloneLine(view())).toBe('You are going alone: 10 hearts.');
    expect(aloneLine(view({ you: 1 }))).toBe('Al is going alone: 10 hearts.');
  });

  it('asks the chooser, and names who the others wait for', () => {
    expect(swapStatus(view({ you: 2, legal: [choose('give', 3)] }))).toBe(
      'Choose 3 cards to pass to Al. Then you sit out this hand.',
    );
    expect(swapStatus(view({ legal: [choose('discard', 3)], phase: 'discard' }))).toBe(
      'Choose 3 cards to discard.',
    );
    expect(swapStatus(view({ you: 1 }))).toBe('Waiting for Cy to pass cards.');
    expect(swapStatus(view({ you: 2, phase: 'discard', acting: [0] }))).toBe(
      'You are sitting out this hand. Waiting for Al to discard.',
    );
  });
});

describe('received', () => {
  it('finds what arrived, counting each copy in a double deck', () => {
    const before = [card(11, 'H'), card(10, 'S')];
    const now = [card(11, 'H'), card(11, 'H'), card(14, 'C'), card(10, 'S')];
    expect(received(before, now)).toEqual([card(11, 'H'), card(14, 'C')]);
    expect(receivedLine(received(before, now))).toBe('Passed to you: jack of hearts, ace of clubs.');
    expect(receivedLine([])).toBe('');
  });
});
