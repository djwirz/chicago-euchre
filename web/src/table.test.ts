import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mountTable, ringPlayers } from './table.ts';
import type { TableClient, Intent } from './client.ts';
import type { LegalMove, SeatInfo, View } from './protocol.ts';

const seat = (n: number): SeatInfo =>
  ({ seat: n, team: n % 2, name: `P${n}`, away: false, cards: 10, sitting_out: false, dealer: false }) as SeatInfo;
const bid = (tricks: number, trump: 'C' | 'H' | null, alone = false): LegalMove =>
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
});

describe('the bid picker', () => {
  let body: HTMLElement;
  let sent: Intent[];
  let client: Pick<TableClient, 'send' | 'busy' | 'rejected'>;
  beforeEach(() => {
    document.body.replaceChildren((body = document.createElement('div')));
    sent = [];
    client = { send: vi.fn((i: Intent) => (sent.push(i), true)), busy: false, rejected: null };
  });
  const press = (label: string) => {
    const node = [...body.querySelectorAll('pb-button')].find((b) => b.getAttribute('aria-label') === label || b.textContent === label)!;
    (node as HTMLElement).click();
  };
  const mount = (v: View) => {
    const draw = mountTable(body, client as TableClient, (t) => `#t=${t}`);
    draw(v);
    return draw;
  };

  it('sends only a bid the server listed', () => {
    mount(view());
    press('4 tricks');
    press('no-trump');
    press('Bid 4 no-trump');
    expect(sent).toEqual([{ type: 'bid', bid: { tricks: 4, trump: null, alone: false } }]);
  });

  it('will not send a number with a trump the server did not list', () => {
    mount(view());
    press('5 tricks');
    press('clubs');
    press('Bid');
    expect(sent).toEqual([]);
  });

  it('sends pass, and hides the picker when it is not your turn', () => {
    const draw = mount(view());
    press('Pass');
    expect(sent).toEqual([{ type: 'pass' }]);
    draw(view({ acting: [1], legal: [] }));
    expect(body.querySelector('section')!.hidden).toBe(true);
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
