import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mountTable, ringPlayers } from './table.ts';
import type { TableClient, Intent } from './client.ts';
import type { LegalMove, SeatInfo, View } from './protocol.ts';

const seat = (n: number): SeatInfo =>
  ({ seat: n, team: n % 2, name: `P${n}`, away: false, cards: 10, sitting_out: false, dealer: false }) as SeatInfo;
const bid = (tricks: number, trump: 'C' | 'D' | 'H' | 'S' | null, alone = false): LegalMove =>
  ({ kind: 'bid', bid: { tricks, trump, alone }, card: null, count: null }) as LegalMove;
const pass = { kind: 'pass', bid: null, card: null, count: null } as LegalMove;

const view = (over: Partial<View> = {}): View =>
  ({
    phase: 'bid',
    you: 0,
    move: 1,
    hand_number: 1,
    acting: [0],
    dealer: 3,
    hand: [],
    legal: [pass, bid(4, 'C'), bid(4, null), bid(5, 'H')],
    high_bid: null,
    bidding: [],
    contract: null,
    scores: [0, 0],
    target: 40,
    winner: null,
    last_hand: null,
    trick: [],
    last_trick: [],
    last_trick_winner: null,
    table: 'ABC',
    players: [0, 1, 2, 3].map(seat),
    ...over,
  }) as View;

describe('ringPlayers', () => {
  it('leaves the card count out before the deal, and only then', () => {
    expect(ringPlayers(view({ phase: 'waiting' })).every((p) => p.cards === null)).toBe(true);
    expect(ringPlayers(view()).map((p) => p.cards)).toEqual([10, 10, 10, 10]);
  });

  it('reads a partner as sitting out only once the passing is over, without a card count', () => {
    const players = [0, 1, 2, 3].map((n) => ({ ...seat(n), sitting_out: n === 2 }));
    expect(ringPlayers(view({ phase: 'give', players }))[2]).toMatchObject({ sitting_out: false, cards: 10 });
    expect(ringPlayers(view({ phase: 'play', players }))[2]).toMatchObject({ sitting_out: true, cards: null });
  });
});

describe('the bid picker', () => {
  let body: HTMLElement;
  let sent: Intent[];
  let client: { send: TableClient['send']; busy: boolean; rejected: TableClient['rejected'] };
  beforeEach(() => {
    document.body.replaceChildren((body = document.createElement('div')));
    sent = [];
    client = { send: vi.fn((i: Intent) => (sent.push(i), true)), busy: false, rejected: null };
  });
  const mount = (v: View) => {
    const draw = mountTable(body, client as TableClient, (t) => `#t=${t}`);
    draw(v);
    return draw;
  };
  const picker = () => body.querySelector('pb-bid-picker')!;
  const fire = (name: string, detail?: unknown) => picker().dispatchEvent(new CustomEvent(name, { detail, bubbles: true }));

  it('gives the picker the legal list exactly as the server sent it', () => {
    const v = view();
    mount(v);
    expect(picker().legal).toBe(v.legal);
  });

  it('gives the picker only alone bids after a plain 10, and sends the one it names', () => {
    const trumps = ['C', 'D', 'H', 'S', null] as const;
    const legal = [pass, ...trumps.map((t) => bid(10, t, true))];
    mount(view({ legal }));
    expect(picker().legal).toEqual(legal);
    fire('pb-bid', { bid: { tricks: 10, trump: 'H', alone: true } });
    expect(sent).toEqual([{ type: 'bid', bid: { tricks: 10, trump: 'H', alone: true } }]);
  });

  it('sends the bid the picker fired, and pass', () => {
    mount(view());
    fire('pb-bid', { bid: { tricks: 4, trump: null, alone: false } });
    fire('pb-pass');
    expect(sent).toEqual([{ type: 'bid', bid: { tricks: 4, trump: null, alone: false } }, { type: 'pass' }]);
  });

  it('follows the client: busy and the server\'s reason', () => {
    const draw = mount(view());
    expect(picker().busy).toBe(false);
    client.busy = true;
    client.rejected = { type: 'rejected', reason: 'That bid is too low.' } as TableClient['rejected'];
    draw({ ...view() });
    expect(picker().busy).toBe(true);
    expect(picker().reason).toBe('That bid is too low.');
  });

  it('hides the picker when it is not your turn', () => {
    const draw = mount(view());
    expect(picker().hidden).toBe(false);
    draw(view({ acting: [1], legal: [] }));
    expect(picker().hidden).toBe(true);
  });
});

describe('the play screen', () => {
  const heart = (rank: number): LegalMove => ({ kind: 'play', bid: null, card: { rank, suit: 'H' }, count: null }) as LegalMove;
  const playing = (over: Partial<View> = {}) =>
    view({
      phase: 'play',
      hand: [{ rank: 11, suit: 'H' }, { rank: 12, suit: 'H' }, { rank: 9, suit: 'S' }] as View['hand'],
      legal: [heart(11), heart(12)],
      contract: { seat: 0, bid: { tricks: 4, trump: 'H', alone: false } } as View['contract'],
      ...over,
    });
  let body: HTMLElement;
  let sent: Intent[];
  const client = { send: vi.fn(), busy: false, rejected: null } as unknown as Pick<TableClient, 'send' | 'busy' | 'rejected'>;
  beforeEach(() => {
    document.body.replaceChildren((body = document.createElement('div')));
    sent = [];
    (client.send as ReturnType<typeof vi.fn>).mockImplementation((i: Intent) => (sent.push(i), true));
    (client as { busy: boolean }).busy = false;
  });

  it('hands the hand what the server sent and sends exactly the card pressed', () => {
    mountTable(body, client as TableClient, (t) => t)(playing());
    const hand = body.querySelector('pb-hand')!;
    expect(hand.legal).toHaveLength(2);
    hand.dispatchEvent(new CustomEvent('pb-play', { detail: { card: { rank: 12, suit: 'H' } } }));
    expect(sent).toEqual([{ type: 'play', card: { rank: 12, suit: 'H' } }]);
  });

  it('shows the trick under way and the contract', () => {
    mountTable(body, client as TableClient, (t) => t)(
      playing({ trick: [{ seat: 1, card: { rank: 10, suit: 'H' } }] as View['trick'], acting: [2] }),
    );
    expect(body.querySelector('pb-trick')!.plays).toHaveLength(1);
    expect(body.textContent).toContain('4 hearts, You');
  });

  it('shows the finished game and offers to leave', () => {
    mountTable(body, client as TableClient, (t) => t)(playing({ phase: 'over', winner: 0, legal: [], acting: [] }));
    expect(body.textContent).toContain('Game over: your team won.');
    body.querySelector('pb-confirm-button')!.dispatchEvent(new CustomEvent('pb-confirm'));
    expect(sent).toEqual([{ type: 'leave' }]);
  });
});

describe('going alone', () => {
  const card = (rank: number): View['hand'][number] => ({ rank, suit: 'H' });
  const choose = (kind: 'give' | 'discard'): LegalMove => ({ kind, bid: null, card: null, count: 3 });
  const contract = { seat: 0, bid: { tricks: 10, trump: 'H', alone: true } } as View['contract'];
  const players = [0, 1, 2, 3].map((n) => ({ ...seat(n), sitting_out: n === 2 }));
  const hand10 = [9, 10, 11, 12, 13, 14, 9, 10, 11, 12].map(card);
  const swap = (over: Partial<View> = {}) =>
    view({ phase: 'give', contract, players, hand: hand10, legal: [], acting: [2], ...over });

  let body: HTMLElement;
  let sent: Intent[];
  let client: { send: TableClient['send']; busy: boolean; rejected: TableClient['rejected'] };
  beforeEach(() => {
    document.body.replaceChildren((body = document.createElement('div')));
    sent = [];
    client = { send: vi.fn((i: Intent) => (sent.push(i), true)), busy: false, rejected: null };
  });
  const mount = () => mountTable(body, client as TableClient, (t) => t);
  const hand = () => body.querySelector('pb-hand')!;
  const button = () => body.querySelector('pb-button')!;
  const select = (cards: View['hand']) => hand().dispatchEvent(new CustomEvent('pb-select', { detail: { cards } }));

  it('has the partner choose exactly the count, then sends the cards chosen', () => {
    mount()(swap({ you: 2, legal: [choose('give')] }));
    expect(hand().mode).toBe('choose');
    expect(button().textContent).toBe('Pass 3 cards');
    expect(button().disabled).toBe(true);
    select(hand10.slice(0, 2));
    expect(button().disabled).toBe(true);
    button().click();
    expect(sent).toEqual([]);
    select(hand10.slice(0, 3));
    expect(button().disabled).toBe(false);
    button().click();
    expect(sent).toEqual([{ type: 'give', cards: hand10.slice(0, 3) }]);
  });

  it('keeps the choice when another view arrives, and drops it when the cards change', () => {
    const draw = mount();
    const v = swap({ you: 2, legal: [choose('give')] });
    draw(v);
    select(hand10.slice(0, 3));
    draw({ ...v });
    expect(button().disabled).toBe(false);
    draw({ ...v, hand: hand10.slice(1) });
    expect(button().disabled).toBe(true);
  });

  it('gives everyone else a waiting state and nothing to press', () => {
    mount()(swap({ you: 1 }));
    expect(hand().mode).toBe('play');
    expect(hand().legal).toEqual([]);
    expect(button().hidden).toBe(true);
    expect(body.textContent).toContain('Waiting for P2 to pass cards.');
  });

  it('shows the bidder everything received and sends the discard', () => {
    const draw = mount();
    draw(swap());
    const passed = [card(14), card(13), card(11)];
    draw(swap({ phase: 'discard', move: 2, acting: [0], legal: [choose('discard')], hand: [...hand10, ...passed] }));
    expect(hand().cards).toHaveLength(13);
    expect(body.textContent).toContain('Passed to you: ace of hearts, king of hearts, jack of hearts.');
    select(passed);
    button().click();
    expect(sent).toEqual([{ type: 'discard', cards: passed }]);
  });

  it('leaves the new-cards line out when the page did not see the pass', () => {
    mount()(swap({ phase: 'discard', acting: [0], legal: [choose('discard')] }));
    expect(body.textContent).not.toContain('Passed to you');
  });

  it('holds the button while a request is out, and shows the refusal', () => {
    const draw = mount();
    const v = swap({ you: 2, legal: [choose('give')] });
    draw(v);
    select(hand10.slice(0, 3));
    client.busy = true;
    draw({ ...v });
    expect(button().disabled).toBe(true);
    expect(hand().disabled).toBe(true);
    client.busy = false;
    client.rejected = { type: 'rejected', reason: 'Not your turn.' } as TableClient['rejected'];
    draw({ ...v });
    expect(hand().reason).toBe('Not your turn.');
  });

  it('reads as sitting out during play', () => {
    mount()(swap({ you: 2, phase: 'play', hand: [], acting: [3] }));
    expect(body.textContent).toContain('You are sitting out this hand.');
    expect(hand().hidden).toBe(true);
  });
});
