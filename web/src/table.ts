// Draws one view. A screen is built once per phase and updated in place after that, so a button
// keeps keyboard focus while views arrive. The page draws what it is sent and sends intents.
import type { BidPickerBid } from '@djwirzz/components/bid-picker';
import '@djwirzz/components/bid-picker';
import '@djwirzz/components/button';
import '@djwirzz/components/confirm-button';
import '@djwirzz/components/hand';
import '@djwirzz/components/invite-link';
import '@djwirzz/components/score-board';
import '@djwirzz/components/seat-ring';
import '@djwirzz/components/trick';
import {
  bidLog,
  bidOptions,
  bidWords,
  seatName,
} from './bidding.ts';
import type { TableClient } from './client.ts';
import { TrickPacer } from './pacer.ts';
import { handSummary, leadSeat, namesBySeat, playStatus, scoreRows } from './play.ts';
import type { Card, SeatInfo, View } from './protocol.ts';
import { aloneLine, choiceLabel, received, receivedLine, swapChoice, swapStatus, youSitOut } from './swap.ts';

interface Screen {
  key: string;
  root: HTMLElement;
  update(view: View): void;
}

const el = <K extends keyof HTMLElementTagNameMap>(tag: K, text?: string): HTMLElementTagNameMap[K] => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
};

/** A card count means nothing before the deal, or for a seat that is sitting out, so it is left
 * out then. A partner still choosing what to pass is not shown as sitting out yet. The shorter
 * label also leaves the side seats room for their names. */
export function ringPlayers(view: Pick<View, 'phase' | 'players'>): (SeatInfo | (Omit<SeatInfo, 'cards'> & { cards: null }))[] {
  return view.players.map((p) => {
    if (view.phase === 'waiting') return { ...p, cards: null };
    if (view.phase === 'give') return { ...p, sitting_out: false };
    return p.sitting_out ? { ...p, cards: null } : p;
  });
}

function ring(): { node: HTMLElementTagNameMap['pb-seat-ring']; update(view: View): void } {
  const node = el('pb-seat-ring');
  return {
    node,
    update(view) {
      node.seats = view.players.length;
      node.you = view.you;
      node.players = ringPlayers(view);
      node.acting = view.acting;
      node.dealer = view.dealer;
    },
  };
}

export function mountTable(body: HTMLElement, client: TableClient, inviteUrl: (table: string) => string) {
  let screen: Screen | null = null;
  let latest: View | null = null;
  let fed: View | null = null;
  // The hand you held while cards were being passed, so the discard can say what arrived.
  let before: { hand_number: number; hand: Card[] } | null = null;
  const arrived = (view: View): Card[] =>
    before && before.hand_number === view.hand_number && swapChoice(view.legal)?.kind === 'discard'
      ? received(before.hand, view.hand)
      : [];
  const render = (view: View): void => {
    const key =
      view.phase === 'waiting'
        ? 'waiting'
        : view.phase === 'give' || view.phase === 'discard'
          ? 'swap'
          : view.phase;
    if (!screen || screen.key !== key) {
      screen =
        key === 'waiting'
          ? waiting(inviteUrl)
          : key === 'bid'
            ? bidding(client)
            : key === 'play' || key === 'over'
              ? playing(client, pacer, key === 'over')
              : swapping(client, arrived);
      body.replaceChildren(screen.root);
    }
    screen.update(view);
  };
  // When a held trick is let go the table is drawn again from the latest view.
  const pacer = new TrickPacer({ holdMs: 1500, onChange: () => latest && render(latest) });
  return (view: View): void => {
    if (view !== fed) {
      pacer.feed(view);
      fed = view;
      if (view.phase === 'give') before = { hand_number: view.hand_number, hand: view.hand };
    }
    latest = view;
    render(view);
  };
}

function frame(): { root: HTMLElement; ring: ReturnType<typeof ring> } {
  const root = el('div');
  root.style.display = 'grid';
  root.style.gap = '1rem';
  const r = ring();
  root.append(r.node);
  return { root, ring: r };
}

function board(): { node: HTMLElementTagNameMap['pb-score-board']; update(view: View): void } {
  const node = el('pb-score-board');
  return {
    node,
    update(view) {
      const { rows, winner } = scoreRows(view);
      node.rows = rows;
      node.you = 0;
      node.winner = winner;
      node.target = view.target > 0 ? view.target : null;
      node.lastHand = handSummary(view);
    },
  };
}

function waiting(inviteUrl: (table: string) => string): Screen {
  const { root, ring: r } = frame();
  const wait = el('p');
  const invite = el('pb-invite-link');
  invite.title = 'Chicago euchre';
  invite.label = 'Invite';
  root.append(wait, invite);
  return {
    key: 'waiting',
    root,
    update(view) {
      r.update(view);
      wait.textContent = `Waiting for ${view.players.filter((p) => p.name === null).length} more.`;
      invite.url = inviteUrl(view.table);
    },
  };
}

function bidding(client: TableClient): Screen {
  const { root, ring: r } = frame();
  const b = board();
  root.prepend(b.node);
  const status = el('p');
  const log = el('p');
  log.className = 'muted';
  const hand = el('pb-hand');
  hand.mode = 'play';
  hand.legal = [];

  // The picker is parts-bin's: it shows what the server's `legal` allows and fires an event for
  // the bid or pass pressed. The page sends it; nothing here builds or checks a bid.
  const picker = el('pb-bid-picker');
  picker.addEventListener('pb-bid', (event) => {
    client.send({ type: 'bid', bid: (event as CustomEvent<BidPickerBid>).detail.bid });
  });
  picker.addEventListener('pb-pass', () => {
    client.send({ type: 'pass' });
  });

  let hand_number = -1;
  function update(view: View): void {
    if (view.hand_number !== hand_number) {
      hand_number = view.hand_number;
      picker.reset();
    }
    r.update(view);
    b.update(view);
    const options = bidOptions(view.legal);
    const mine = view.acting.includes(view.you) && (options.canPass || options.bids.length > 0);

    status.textContent = view.high_bid
      ? `High bid: ${bidWords(view.high_bid.bid)} by ${seatName(view, view.high_bid.seat)}.`
      : 'No bids yet.';
    log.textContent = bidLog(view)
      .map((e) => `${e.name}: ${e.text}`)
      .join(' · ');
    log.hidden = view.bidding.length === 0;

    hand.cards = view.hand;
    const acting = view.acting[0];
    hand.turn = mine ? 'Your turn to bid.' : acting === undefined ? '' : `${seatName(view, acting)} to bid.`;

    picker.hidden = !mine;
    picker.legal = view.legal;
    picker.busy = client.busy;
    picker.reason = client.rejected?.reason ?? '';
  }

  root.append(status, log, hand, picker);
  return { key: 'bid', root, update };
}

function playing(client: TableClient, pacer: TrickPacer, over: boolean): Screen {
  const { root, ring: r } = frame();
  // Height is short on a phone: while a hand is played the score is one line, not the full board.
  const b = board();
  if (over) root.prepend(b.node);
  const status = el('p');
  status.className = 'muted';
  if (!over) root.prepend(status);
  const line = el('p');
  const trick = el('pb-trick');
  trick.setAttribute('hide-names', '');
  trick.hideNames = true;
  r.node.append(trick);
  const hand = el('pb-hand');
  hand.mode = 'play';
  hand.addEventListener('pb-play', (event) => {
    const { card } = (event as CustomEvent<{ card: { rank: number; suit: 'C' | 'D' | 'H' | 'S' } }>).detail;
    client.send({ type: 'play', card });
  });
  const leave = el('pb-confirm-button', 'Leave table');
  leave.setAttribute('confirm-label', 'Tap again to leave');
  leave.variant = 'secondary';
  leave.addEventListener('pb-confirm', () => client.send({ type: 'leave' }));
  const out = el('p', 'You are sitting out this hand.');
  out.className = 'muted';
  root.append(line, out, hand);
  if (over) root.append(leave);

  return {
    key: over ? 'over' : 'play',
    root,
    update(view) {
      r.update(view);
      b.update(view);
      status.textContent = playStatus(view);
      const center = pacer.center(view);
      trick.seats = view.players.length;
      trick.you = view.you;
      trick.plays = center.plays;
      trick.names = namesBySeat(view);
      trick.lead = leadSeat(center.plays, view);
      trick.winner = center.winner;
      line.textContent = over
        ? view.winner === null
          ? 'Game over.'
          : `Game over: ${view.winner === view.you % 2 ? 'your team' : 'the other team'} won.`
        : '';
      line.hidden = !over;
      hand.cards = view.hand;
      hand.legal = view.legal;
      hand.disabled = client.busy || over;
      const next = view.acting[0];
      hand.turn = over
        ? ''
        : view.acting.includes(view.you)
          ? 'Your turn to play.'
          : next === undefined
            ? ''
            : `${seatName(view, next)} to play.`;
      hand.reason = client.rejected?.reason ?? '';
      const sitting = !over && youSitOut(view);
      out.hidden = !sitting;
      hand.hidden = sitting || (over && view.hand.length === 0);
    },
  };
}

/** Going alone: partners pass cards to the bidder, who then discards back down. */
function swapping(client: TableClient, arrived: (view: View) => Card[]): Screen {
  const { root, ring: r } = frame();
  const b = board();
  root.prepend(b.node);
  const contract = el('p');
  const status = el('p');
  const news = el('p');
  const hand = el('pb-hand');
  const press = el('pb-button');
  press.variant = 'primary';

  let chosen: Card[] = [];
  let held = '';
  let latest: View | null = null;
  // The button works only with exactly as many cards as `legal` asks for.
  const arm = (): void => {
    const choice = latest && swapChoice(latest.legal);
    press.hidden = !choice;
    press.disabled = !choice || client.busy || chosen.length !== choice.count;
    press.textContent = choice ? choiceLabel(choice) : '';
  };
  hand.addEventListener('pb-select', (event) => {
    chosen = (event as CustomEvent<{ cards: Card[] }>).detail.cards;
    arm();
  });
  press.addEventListener('click', () => {
    const choice = latest && swapChoice(latest.legal);
    if (!choice || chosen.length !== choice.count) return;
    client.send({ type: choice.kind, cards: chosen });
    arm();
  });
  root.append(contract, status, news, hand, press);

  return {
    key: 'swap',
    root,
    update(view) {
      latest = view;
      r.update(view);
      b.update(view);
      const choice = swapChoice(view.legal);
      // The hand drops its selection when its cards change, so the page does too.
      const now = JSON.stringify([view.hand_number, view.phase, view.hand]);
      if (now !== held) {
        held = now;
        chosen = [];
      }
      contract.textContent = aloneLine(view);
      status.textContent = swapStatus(view);
      news.textContent = receivedLine(arrived(view));
      news.hidden = news.textContent === '';
      hand.mode = choice ? 'choose' : 'play';
      hand.legal = view.legal;
      hand.cards = view.hand;
      hand.disabled = client.busy;
      hand.reason = client.rejected?.reason ?? '';
      hand.hidden = view.hand.length === 0;
      arm();
    },
  };
}
