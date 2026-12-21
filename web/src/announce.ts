// What the page says aloud, once each. A pure function of the last view and this one, so a
// re-sent view (same move) says nothing and a reconnect does not repeat the table's history.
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
  } else if (before.phase === 'waiting') {
    out.push('All seats are taken. The hand is dealt.');
  }
  return out;
}
