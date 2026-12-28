import { describe, expect, it } from 'vitest';
import { backoff, TableClient, tokenKey, type SocketLike } from './client.ts';
import type { View } from './protocol.ts';

class FakeSocket implements SocketLike {
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  sent: Record<string, unknown>[] = [];
  closed = false;
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {
    this.closed = true;
  }
  open() {
    this.onopen?.();
  }
  say(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  drop(code: number) {
    this.onclose?.({ code });
  }
}

const view = (over: Partial<View> = {}): View =>
  ({ type: 'view', v: 1, token: 'tok', table: 'ABC', move: 3, ack: null, ...over }) as View;

function setup(table: string | null = 'ABC', stored?: string) {
  const sockets: FakeSocket[] = [];
  const timers: { fn: () => void; ms: number }[] = [];
  const data = new Map<string, string>();
  if (stored) data.set(tokenKey('ABC'), stored);
  let n = 0;
  const client = new TableClient({
    url: 'wss://x/ws',
    table,
    name: 'Sam',
    storage: {
      getItem: (k) => data.get(k) ?? null,
      setItem: (k, v) => void data.set(k, v),
      removeItem: (k) => void data.delete(k),
    },
    open: () => {
      const s = new FakeSocket();
      sockets.push(s);
      return s;
    },
    random: () => 1,
    setTimer: (fn, ms) => timers.push({ fn, ms }),
    clearTimer: () => {},
    newId: () => `id${++n}`,
  });
  client.start();
  return { client, sockets, timers, data };
}

describe('hello', () => {
  it('sends the kept token for the table', () => {
    const { sockets } = setup('ABC', 'old');
    sockets[0]!.open();
    expect(sockets[0]!.sent[0]).toEqual({ type: 'hello', v: 1, name: 'Sam', table: 'ABC', token: 'old' });
  });

  it('opens a new table with no token', () => {
    const { sockets } = setup(null);
    sockets[0]!.open();
    expect(sockets[0]!.sent[0]).toMatchObject({ table: null, token: null });
  });

  it('keeps the token the server gives, under the table code', () => {
    const { sockets, data, client } = setup(null);
    sockets[0]!.open();
    sockets[0]!.say(view());
    expect(data.get(tokenKey('ABC'))).toBe('tok');
    expect(client.status).toBe('live');
  });
});

describe('requests', () => {
  it('sends one at a time with the latest move, and frees on its ack', () => {
    const { sockets, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    expect(client.send({ type: 'pass' })).toBe(true);
    expect(sockets[0]!.sent[1]).toEqual({ type: 'pass', id: 'id1', move: 3 });
    expect(client.send({ type: 'pass' })).toBe(false);
    sockets[0]!.say(view({ move: 4, ack: 'id1' }));
    expect(client.busy).toBe(false);
  });

  it('a view for someone else does not free the request', () => {
    const { sockets, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    client.send({ type: 'pass' });
    sockets[0]!.say(view({ move: 4, ack: null }));
    expect(client.busy).toBe(true);
  });

  it('keeps a refusal to show and frees the request', () => {
    const { sockets, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    client.send({ type: 'pass' });
    sockets[0]!.say({ type: 'rejected', id: 'id1', code: 'stale', reason: 'The table has moved on.' });
    expect(client.rejected?.reason).toBe('The table has moved on.');
    expect(client.busy).toBe(false);
  });

  it('does not send before there is a view', () => {
    const { sockets, client } = setup();
    sockets[0]!.open();
    expect(client.send({ type: 'pass' })).toBe(false);
  });
});

describe('closing', () => {
  it('reconnects with backoff after a drop, and starts over after a view', () => {
    const { sockets, timers, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    sockets[0]!.drop(1006);
    expect(client.status).toBe('reconnecting');
    expect(timers[0]!.ms).toBe(1000);
    timers[0]!.fn();
    sockets[1]!.drop(1013);
    expect(timers[1]!.ms).toBe(2000);
    timers[1]!.fn();
    sockets[2]!.open();
    sockets[2]!.say(view());
    sockets[2]!.drop(1006);
    expect(timers[2]!.ms).toBe(1000);
  });

  it.each([
    [4000, 'outdated'],
    [4001, 'elsewhere'],
    [4002, 'left'],
    [4003, 'full'],
    [4004, 'missing'],
  ] as const)('stays closed on %i', (code, status) => {
    const { sockets, timers, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    sockets[0]!.drop(code);
    expect(client.status).toBe(status);
    expect(timers).toHaveLength(0);
  });

  it('forgets the seat when you leave', () => {
    const { sockets, data } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    sockets[0]!.drop(4002);
    expect(data.has(tokenKey('ABC'))).toBe(false);
  });

  it('retries at once when asked while waiting to reconnect', () => {
    const { sockets, client } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    sockets[0]!.drop(1006);
    client.retryNow();
    expect(sockets).toHaveLength(2);
  });
});

describe('backoff', () => {
  it('doubles to a cap with jitter', () => {
    expect([0, 1, 2, 3, 4, 5, 9].map((n) => backoff(n, 1))).toEqual([1000, 2000, 4000, 8000, 15000, 15000, 15000]);
    expect(backoff(0, 0)).toBe(500);
  });
});

describe('closing', () => {
  it('acts on the message without waiting for a close frame', () => {
    const { client, sockets, timers } = setup();
    sockets[0]!.open();
    sockets[0]!.say({ type: 'closing', code: 4004, reason: 'no such table' });
    expect(client.status).toBe('missing');
    expect(sockets[0]!.closed).toBe(true);
    sockets[0]!.drop(1006);
    expect(client.status).toBe('missing');
    expect(timers).toHaveLength(0);
  });

  it('does not take the seat back from the phone that replaced it', () => {
    const { client, sockets, timers } = setup();
    sockets[0]!.open();
    sockets[0]!.say(view());
    sockets[0]!.say({ type: 'closing', code: 4001, reason: 'opened somewhere else' });
    sockets[0]!.drop(1006);
    expect(client.status).not.toBe('reconnecting');
    expect(timers).toHaveLength(0);
  });

  it('reconnects once after a close worth retrying', () => {
    const { client, sockets, timers } = setup();
    sockets[0]!.open();
    sockets[0]!.say({ type: 'closing', code: 1013, reason: 'not saved' });
    sockets[0]!.drop(1006);
    expect(client.status).toBe('reconnecting');
    expect(timers).toHaveLength(1);
  });
});
