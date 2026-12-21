// Bidding, as the page shows it. The server's `legal` says which bids and passes are allowed;
// nothing here decides that. The picker is parts-bin's; these helpers word bids and the log.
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

const SUIT_WORD = { C: 'clubs', D: 'diamonds', H: 'hearts', S: 'spades' } as const;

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
