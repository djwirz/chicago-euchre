// Bidding, as the page shows it. The server's `legal` says which bids and passes are allowed;
// nothing here decides that. These helpers only group those entries for a picker and word them.
import type { Bid, LegalMove, SeatInfo, View } from './protocol.ts';

export type Trump = Bid['trump'];

export interface BidOptions {
  canPass: boolean;
  /** Every legal bid, as the server listed it. */
  bids: Bid[];
}

export function bidOptions(legal: LegalMove[]): BidOptions {
  return {
    canPass: legal.some((m) => m.kind === 'pass'),
    bids: legal.flatMap((m) => (m.kind === 'bid' && m.bid ? [m.bid] : [])),
  };
}

/** The trick counts that have at least one legal bid, in the server's order. */
export function trickChoices(options: BidOptions): number[] {
  return [...new Set(options.bids.map((b) => b.tricks))];
}

/** The trumps legal at this number, and whether an alone bid is legal there. */
export function trumpChoices(
  options: BidOptions,
  tricks: number,
): { trumps: Trump[]; alone: boolean } {
  const at = options.bids.filter((b) => b.tricks === tricks);
  const trumps: Trump[] = [];
  for (const b of at) if (!b.alone && !trumps.includes(b.trump)) trumps.push(b.trump);
  return { trumps, alone: at.some((b) => b.alone) };
}

/** The legal bid the choices name, or null if they name none (so nothing can be sent). */
export function pickBid(
  options: BidOptions,
  tricks: number | null,
  trump: Trump | undefined,
  alone: boolean,
): Bid | null {
  if (tricks === null || trump === undefined) return null;
  return (
    options.bids.find((b) => b.tricks === tricks && b.trump === trump && b.alone === alone) ?? null
  );
}

const SUIT_WORD = { C: 'clubs', D: 'diamonds', H: 'hearts', S: 'spades' } as const;
export const SUIT_GLYPH = { C: '♣', D: '♦', H: '♥', S: '♠' } as const;

export const trumpWord = (trump: Trump): string => (trump === null ? 'no-trump' : SUIT_WORD[trump]);

export function bidWords(bid: Bid): string {
  return `${bid.tricks} ${trumpWord(bid.trump)}${bid.alone ? ' alone' : ''}`;
}

export function seatName(view: Pick<View, 'you' | 'players'>, seat: number): string {
  if (seat === view.you) return 'You';
  return view.players.find((p: SeatInfo) => p.seat === seat)?.name ?? `Seat ${seat + 1}`;
}

/** One line per seat that has bid or passed this hand. */
export function bidLog(view: View): { seat: number; name: string; text: string }[] {
  return view.bidding.map((entry) => ({
    seat: entry.seat,
    name: seatName(view, entry.seat),
    text: entry.bid ? bidWords(entry.bid) : 'pass',
  }));
}
