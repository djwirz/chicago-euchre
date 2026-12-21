// What the page says aloud, once each. A pure function of the last view and this one, so a
// re-sent view (same move) says nothing and a reconnect does not repeat the table's history.
import { bidWords, seatName } from './bidding.ts';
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
    if (now.last_hand?.thrown_in) out.push('Everyone passed. The cards are thrown in.');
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

  const mine = (v: View) => v.acting.includes(v.you);
  if (now.phase === 'bid' && mine(now) && !(mine(before) && !newHand && before.phase === 'bid')) {
    out.push('Your turn to bid.');
  }
  return out;
}
