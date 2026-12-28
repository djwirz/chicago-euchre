// What the page says aloud, once each. A pure function of the last view and this one, so a
// re-sent view (same move) says nothing and a reconnect does not repeat the table's history.
import { bidWords, seatName } from './bidding.ts';
import { cardWords, handSummary } from './play.ts';
import { trickCompleted } from './pacer.ts';
import type { View } from './protocol.ts';

export function announcements(before: View | null, now: View): string[] {
  const out: string[] = [];
  if (now.notice) out.push(now.notice);
  if (!before || before.move === now.move) return out;

  const seated = (v: View) => v.players.filter((p) => p.name !== null);
  if (now.phase === 'waiting') {
    const was = new Map(seated(before).map((p) => [p.seat, p.name]));
    for (const p of seated(now)) {
      if (p.seat !== now.you && was.get(p.seat) !== p.name) out.push(`${p.name} sat down.`);
    }
    const left = now.players.length - seated(now).length;
    if (left > 0) out.push(`Waiting for ${left} more.`);
    return out;
  }

  const newHand = now.hand_number !== before.hand_number;
  if (before.phase === 'waiting') out.push('All seats are taken. The hand is dealt.');
  else if (newHand) {
    if (now.last_hand) out.push(handSummary(now));
    out.push('A new hand is dealt.');
  }

  if (!newHand && before.phase === 'bid') {
    for (const entry of now.bidding.slice(before.bidding.length)) {
      if (entry.seat === now.you) continue;
      const who = seatName(now, entry.seat);
      out.push(entry.bid ? `${who} bid ${bidWords(entry.bid)}.` : `${who} passed.`);
    }
    if (now.phase !== 'bid' && now.contract) {
      const who = seatName(now, now.contract.seat);
      out.push(`${who} won the bid: ${bidWords(now.contract.bid)}.`);
    }
  }

  // The trick and score components say who won and how the hand ended, so the page does not.
  if (!newHand && before.phase === 'play' && (now.phase === 'play' || now.phase === 'over')) {
    const seen = before.trick.length;
    const fresh = trickCompleted(before, now) ? now.last_trick.slice(seen) : now.trick.slice(seen);
    for (const p of fresh) {
      if (p.seat !== now.you) out.push(`${seatName(now, p.seat)} played the ${cardWords(p.card)}.`);
    }
  }
  if (now.phase === 'over' && before.phase !== 'over') {
    if (now.last_hand) out.push(handSummary(now));
    out.push(`Game over. ${now.winner === now.you % 2 ? 'Your team won.' : 'The other team won.'}`);
  }

  const mine = (v: View) => v.acting.includes(v.you);
  const same = !newHand && before.phase === now.phase;
  if (now.phase === 'bid' && mine(now) && !(mine(before) && same)) out.push('Your turn to bid.');
  if (now.phase === 'play' && mine(now) && !(mine(before) && same)) out.push('Your turn to play.');
  if (now.phase === 'give' && mine(now) && !(mine(before) && same)) out.push('Your turn to pass cards.');
  if (now.phase === 'discard' && mine(now) && !(mine(before) && same)) out.push('Choose your discards.');
  return out;
}
