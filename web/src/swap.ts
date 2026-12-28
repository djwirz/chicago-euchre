// Going alone, as the page words it. The server's `legal` says who passes or discards and how
// many; nothing here decides that.
import { bidWords, seatName } from './bidding.ts';
import { cardWords } from './play.ts';
import type { Card, LegalMove, View } from './protocol.ts';

export interface Choice {
  kind: 'give' | 'discard';
  count: number;
}

/** What `legal` asks you to choose now, if anything. */
export function swapChoice(legal: LegalMove[]): Choice | null {
  for (const m of legal) {
    if ((m.kind === 'give' || m.kind === 'discard') && m.count !== null) return { kind: m.kind, count: m.count };
  }
  return null;
}

export function choiceLabel({ kind, count }: Choice): string {
  return `${kind === 'give' ? 'Pass' : 'Discard'} ${count} ${count === 1 ? 'card' : 'cards'}`;
}

export const youSitOut = (view: Pick<View, 'you' | 'players'>): boolean =>
  view.players.some((p) => p.seat === view.you && p.sitting_out);

export function aloneLine(view: View): string {
  if (!view.contract) return '';
  const { seat, bid } = view.contract;
  const who = seat === view.you ? 'You are' : `${seatName(view, seat)} is`;
  return `${who} going alone: ${bidWords({ ...bid, alone: false })}.`;
}

/** What you are asked to do, or who everyone is waiting for. */
export function swapStatus(view: View): string {
  const choice = swapChoice(view.legal);
  if (choice) {
    const n = `${choice.count} ${choice.count === 1 ? 'card' : 'cards'}`;
    if (choice.kind === 'discard') return `Choose ${n} to discard.`;
    const to = view.contract ? seatName(view, view.contract.seat) : 'the bidder';
    return `Choose ${n} to pass to ${to}. Then you sit out this hand.`;
  }
  const names = view.acting.map((s) => seatName(view, s)).join(' and ');
  if (!names) return '';
  const waiting = `Waiting for ${names} to ${view.phase === 'give' ? 'pass cards' : 'discard'}.`;
  return youSitOut(view) ? `You are sitting out this hand. ${waiting}` : waiting;
}

/** The cards in `now` that were not in `before`, counting each copy (the deck has two). */
export function received(before: Card[], now: Card[]): Card[] {
  const left = [...before];
  return now.filter((card) => {
    const at = left.findIndex((c) => c.rank === card.rank && c.suit === card.suit);
    if (at < 0) return true;
    left.splice(at, 1);
    return false;
  });
}

export const receivedLine = (cards: Card[]): string =>
  cards.length ? `Passed to you: ${cards.map(cardWords).join(', ')}.` : '';
