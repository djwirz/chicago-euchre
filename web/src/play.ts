// Playing a hand, as the page words and arranges it. Nothing here decides a rule: legality,
// tricks, winners and scores all come from the server's view.
import { bidWords, seatName } from './bidding.ts';
import type { Card, TrickPlay, View } from './protocol.ts';

const RANK_WORD: Record<number, string> = { 11: 'jack', 12: 'queen', 13: 'king', 14: 'ace' };
const SUIT_WORD = { C: 'clubs', D: 'diamonds', H: 'hearts', S: 'spades' } as const;

export const cardWords = (card: Card): string =>
  `${RANK_WORD[card.rank] ?? String(card.rank)} of ${SUIT_WORD[card.suit]}`;

/** Your team is the one your seat is on: team 0 is seats 0 and 2 (docs/protocol.md). */
export const myTeam = (view: Pick<View, 'you'>): number => view.you % 2;

export const teamLabel = (view: Pick<View, 'you'>, team: number): string =>
  team === myTeam(view) ? 'Us' : 'Them';

export function namesBySeat(view: Pick<View, 'players'>): Record<number, string> {
  const names: Record<number, string> = {};
  for (const p of view.players) if (p.name !== null) names[p.seat] = p.name;
  return names;
}

export interface Row {
  label: string;
  value: number;
  change?: number;
}

/** Us first, then Them. `you` is always row 0 and `winner` is a row index, not a team. */
export function scoreRows(view: View): { rows: Row[]; winner: number | null } {
  const mine = myTeam(view);
  const theirs = 1 - mine;
  const deltas = view.last_hand && !view.last_hand.thrown_in ? view.last_hand.deltas : null;
  const row = (team: number): Row => ({
    label: teamLabel(view, team),
    value: view.scores[team] ?? 0,
    ...(deltas && deltas[team] !== undefined ? { change: deltas[team] } : {}),
  });
  const winner = view.winner === null ? null : view.winner === mine ? 0 : 1;
  return { rows: [row(mine), row(theirs)], winner };
}

const signed = (n: number): string => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : '0');

/** One line about the hand that just ended, for the score board. Empty before the first. */
export function handSummary(view: View): string {
  const last = view.last_hand;
  if (!last) return '';
  if (last.thrown_in || !last.contract) return 'Everyone passed. The cards were thrown in.';
  const bidder = seatName(view, last.contract.seat);
  const team = view.players.find((p) => p.seat === last.contract!.seat)?.team ?? 0;
  const took = last.tricks[team] ?? 0;
  const result = last.made ? 'made it' : 'missed';
  const deltas = last.deltas.length
    ? ` Us ${signed(last.deltas[myTeam(view)] ?? 0)}, Them ${signed(last.deltas[1 - myTeam(view)] ?? 0)}.`
    : '';
  return `${bidder} bid ${bidWords(last.contract.bid)} and took ${took}: ${result}.${deltas}`;
}

/** The seat that leads the trick being shown: its first card, or whoever acts on an empty one. */
export function leadSeat(plays: TrickPlay[], view: Pick<View, 'acting' | 'phase'>): number | null {
  const first = plays[0];
  if (first) return first.seat;
  return view.phase === 'play' ? (view.acting[0] ?? null) : null;
}

export function contractLine(view: View): string {
  if (!view.contract) return '';
  const who = seatName(view, view.contract.seat);
  return `Contract: ${bidWords(view.contract.bid)}, ${who}.`;
}

/** The one line shown while a hand is played: the score, the target and the contract. */
export function playStatus(view: View): string {
  const mine = myTeam(view);
  const score = `Us ${view.scores[mine] ?? 0} · Them ${view.scores[1 - mine] ?? 0} · to ${view.target}`;
  return view.contract ? `${score} · ${contractLine(view).replace(/^Contract: /, '').replace(/\.$/, '')}` : score;
}
