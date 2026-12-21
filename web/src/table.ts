// Draws one view. A screen is built once per phase and updated in place after that, so a button
// keeps keyboard focus while views arrive. The page draws what it is sent and sends intents.
import '@djwirzz/components/button';
import '@djwirzz/components/hand';
import '@djwirzz/components/invite-link';
import '@djwirzz/components/seat-ring';
import {
  SUIT_GLYPH,
  bidLog,
  bidOptions,
  bidWords,
  pickBid,
  seatName,
  trickChoices,
  trumpChoices,
  trumpWord,
  type Trump,
} from './bidding.ts';
import type { TableClient } from './client.ts';
import type { SeatInfo, View } from './protocol.ts';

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

/** A card count means nothing before the deal, so it is left out then. */
export function ringPlayers(view: Pick<View, 'phase' | 'players'>): (SeatInfo | (Omit<SeatInfo, 'cards'> & { cards: null }))[] {
  return view.phase === 'waiting' ? view.players.map((p) => ({ ...p, cards: null })) : view.players;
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
  return (view: View): void => {
    const key = view.phase === 'waiting' ? 'waiting' : view.phase === 'bid' ? 'bid' : 'after';
    if (!screen || screen.key !== key) {
      screen =
        key === 'waiting' ? waiting(inviteUrl) : key === 'bid' ? bidding(client) : afterBidding();
      body.replaceChildren(screen.root);
    }
    screen.update(view);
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
  const status = el('p');
  const log = el('p');
  log.className = 'muted';
  const hand = el('pb-hand');
  hand.mode = 'play';
  hand.legal = [];

  // The picker: a number, a trump, and for 10 an alone switch. Buttons are made once.
  const picker = el('section');
  picker.setAttribute('aria-label', 'Your bid');
  picker.style.display = 'grid';
  picker.style.gap = '0.5rem';
  const choice = { tricks: null as number | null, trump: undefined as Trump | undefined, alone: false };

  const button = (label: string, name: string, press: () => void) => {
    const b = el('pb-button', label);
    b.variant = 'secondary';
    b.setAttribute('aria-label', name);
    b.addEventListener('click', press);
    return b;
  };
  const row = (columns: number) => {
    const g = el('div');
    g.style.display = 'grid';
    g.style.gridTemplateColumns = `repeat(${columns}, minmax(0, 1fr))`;
    g.style.gap = '0.5rem';
    return g;
  };

  let latest: View | null = null;
  const redraw = () => latest && update(latest);

  const trickButtons = Array.from({ length: 10 }, (_, i) => {
    const n = i + 1;
    return {
      n,
      node: button(String(n), `${n} tricks`, () => {
        choice.tricks = n;
        redraw();
      }),
    };
  });
  const trumps: Trump[] = ['C', 'D', 'H', 'S', null];
  const trumpButtons = trumps.map((t) => ({
    t,
    node: button(t === null ? 'NT' : SUIT_GLYPH[t], trumpWord(t), () => {
      choice.trump = t;
      redraw();
    }),
  }));
  const alone = button('Alone', 'Alone', () => {
    choice.alone = !choice.alone;
    redraw();
  });
  const send = el('pb-button', 'Bid');
  send.variant = 'primary';
  const pass = el('pb-button', 'Pass');
  pass.variant = 'secondary';
  const summary = el('p');
  summary.className = 'muted';
  const refused = el('p');
  refused.setAttribute('role', 'alert');
  const rowOne = row(5);
  const rowTwo = row(5);
  trickButtons.forEach((b, i) => (i < 5 ? rowOne : rowTwo).append(b.node));
  const trumpRow = row(5);
  trumpButtons.forEach((b) => trumpRow.append(b.node));
  const actions = row(2);
  actions.append(send, pass);
  picker.append(rowOne, rowTwo, trumpRow, alone, summary, actions, refused);

  send.addEventListener('click', () => {
    if (!latest) return;
    const bid = pickBid(bidOptions(latest.legal), choice.tricks, choice.trump, choice.alone);
    if (bid && client.send({ type: 'bid', bid })) redraw();
  });
  pass.addEventListener('click', () => {
    if (latest && bidOptions(latest.legal).canPass && client.send({ type: 'pass' })) redraw();
  });

  let hand_number = -1;
  function update(view: View): void {
    latest = view;
    if (view.hand_number !== hand_number) {
      hand_number = view.hand_number;
      Object.assign(choice, { tricks: null, trump: undefined, alone: false });
    }
    r.update(view);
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
    if (!mine) return;
    const choices = trickChoices(options);
    if (choice.tricks !== null && !choices.includes(choice.tricks)) choice.tricks = null;
    const here = choice.tricks === null ? { trumps: [], alone: false } : trumpChoices(options, choice.tricks);
    if (choice.trump !== undefined && !here.trumps.includes(choice.trump)) choice.trump = undefined;
    if (!here.alone) choice.alone = false;
    const wait = client.busy;

    for (const b of trickButtons) mark(b.node, choices.includes(b.n) && !wait, choice.tricks === b.n);
    for (const b of trumpButtons) mark(b.node, here.trumps.includes(b.t) && !wait, choice.trump === b.t);
    mark(alone, here.alone && !wait, choice.alone);
    alone.hidden = !here.alone;
    const picked = pickBid(options, choice.tricks, choice.trump, choice.alone);
    send.textContent = picked ? `Bid ${bidWords(picked)}` : 'Bid';
    summary.textContent = picked ? '' : 'Choose a number and a trump.';
    setDisabled(send, !picked || wait);
    setDisabled(pass, !options.canPass || wait);
    send.loading = wait;
    refused.textContent = client.rejected?.reason ?? '';
  }

  root.append(status, log, hand, picker);
  return { key: 'bid', root, update };
}

/**
 * pb-button 0.7.0 stays disabled after `disabled` goes back to false: its form-disabled flag is
 * cleared after it has rendered, and nothing asks it to render again. Ask once it has settled.
 * Remove when parts-bin fixes it (see the PR).
 */
export function setDisabled(node: HTMLElementTagNameMap['pb-button'], disabled: boolean): void {
  if (node.disabled === disabled) return;
  node.disabled = disabled;
  if (!disabled) void node.updateComplete.then(() => node.requestUpdate());
}

function mark(node: HTMLElementTagNameMap['pb-button'], enabled: boolean, selected: boolean): void {
  setDisabled(node, !enabled);
  node.variant = selected ? 'primary' : 'secondary';
  node.setAttribute('aria-pressed', String(selected));
}

function afterBidding(): Screen {
  const { root, ring: r } = frame();
  const line = el('p');
  const next = el('p', 'Playing the hand is not built yet.');
  next.className = 'muted';
  const hand = el('pb-hand');
  hand.mode = 'play';
  hand.legal = [];
  root.append(line, next, hand);
  return {
    key: 'after',
    root,
    update(view) {
      r.update(view);
      line.textContent = view.contract
        ? `${seatName(view, view.contract.seat)} won the bid: ${bidWords(view.contract.bid)}.`
        : '';
      hand.cards = view.hand;
    },
  };
}
