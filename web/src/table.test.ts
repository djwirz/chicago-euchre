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
