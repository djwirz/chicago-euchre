// The table client: one WebSocket, the latest view, one request at a time (docs/protocol.md).
// No DOM here. It never works out legality or scores; it keeps what the server sent.
import type { Bid, Card, Closing, Rejected, View } from './protocol.ts';

export type Status =
  | 'connecting'
  | 'live'
  | 'reconnecting'
  | 'elsewhere'
  | 'outdated'
  | 'full'
  | 'left'
  | 'missing';

/** What the client sends after `hello`. `id` and `move` are filled in. */
export type Intent =
  | { type: 'bid'; bid: Bid }
  | { type: 'pass' }
  | { type: 'give'; cards: Card[] }
  | { type: 'discard'; cards: Card[] }
  | { type: 'play'; card: Card }
  | { type: 'leave' };

export interface SocketLike {
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: ((event: { code: number }) => void) | null;
  send(text: string): void;
  close(): void;
}

export interface Options {
  url: string;
  table: string | null;
  name: string;
  storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;
  open?: (url: string) => SocketLike;
  random?: () => number;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
  newId?: () => string;
}

export const VERSION = 1;
const BASE_MS = 1000;
const CAP_MS = 15000;

/** Close codes after which the client stays closed, and the status it shows. */
const STAYS_CLOSED: Record<number, Status> = {
  4000: 'outdated',
  4001: 'elsewhere',
  4002: 'left',
  4003: 'full',
  4004: 'missing',
};

export const tokenKey = (table: string): string => `euchre:token:${table}`;

export function backoff(attempt: number, random: number): number {
  const ceiling = Math.min(CAP_MS, BASE_MS * 2 ** attempt);
  return Math.round(ceiling * (0.5 + random / 2));
}

export class TableClient {
  view: View | null = null;
  status: Status = 'connecting';
  /** The last refusal, cleared by the next view or request. */
  rejected: Rejected | null = null;
  /** The text a `notice` came with, once. */
  private listeners = new Set<() => void>();
  private socket: SocketLike | null = null;
  private pending: string | null = null;
  private attempt = 0;
  private timer: unknown = null;
  private table: string | null;
  private stopped = false;
  private opts: Required<Omit<Options, 'table'>>;

  constructor(options: Options) {
    this.table = options.table;
    this.opts = {
      open: (url) => new WebSocket(url) as unknown as SocketLike,
      random: Math.random,
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
      newId: () => crypto.randomUUID(),
      ...options,
    };
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    this.cancelTimer();
    this.socket?.close();
    this.socket = null;
  }

  /** Try now, for when the phone wakes or the network returns. */
  retryNow(): void {
    if (this.stopped || this.status === 'live' || this.status === 'connecting') return;
    if (this.status !== 'reconnecting') return;
    this.cancelTimer();
    this.connect();
  }

  /** Send one request. False if another is still waiting for its answer, or not connected. */
  send(intent: Intent): boolean {
    if (!this.view || !this.socket || this.status !== 'live' || this.pending) return false;
    const id = this.opts.newId();
    this.pending = id;
    this.rejected = null;
    const message =
      intent.type === 'leave' ? { ...intent, id } : { ...intent, id, move: this.view.move };
    this.socket.send(JSON.stringify(message));
    this.emit();
    return true;
  }

  get busy(): boolean {
    return this.pending !== null;
  }

  private connect(): void {
    this.setStatus(this.view || this.attempt > 0 ? 'reconnecting' : 'connecting');
    const socket = this.opts.open(this.opts.url);
    this.socket = socket;
    socket.onopen = () => {
      const token = this.table ? this.opts.storage.getItem(tokenKey(this.table)) : null;
      socket.send(
        JSON.stringify({ type: 'hello', v: VERSION, name: this.opts.name, table: this.table, token }),
      );
    };
    socket.onmessage = (event) => this.receive(event.data);
    socket.onclose = (event) => {
      if (this.socket !== socket) return; // an old socket closing after a newer one took over
      this.socket = null;
      this.pending = null;
      this.closed(event.code);
    };
  }

  private receive(data: unknown): void {
    if (typeof data !== 'string') return;
    let message: View | Rejected | Closing;
    try {
      message = JSON.parse(data) as View | Rejected | Closing;
    } catch {
      return;
    }
    if (message.type === 'closing') {
      // The live host's proxy drops the server's close frame, so close from this end (ADR 0015).
      const socket = this.socket;
      this.socket = null;
      this.pending = null;
      socket?.close();
      this.closed(message.code);
      return;
    }
    if (message.type === 'view') {
      this.view = message;
      this.table = message.table;
      this.opts.storage.setItem(tokenKey(message.table), message.token);
      this.attempt = 0;
      this.rejected = null;
      if (message.ack !== null && message.ack === this.pending) this.pending = null;
      this.status = 'live';
    } else if (message.type === 'rejected') {
      if (message.id === this.pending) this.pending = null;
      this.rejected = message;
    }
    this.emit();
  }

  private closed(code: number): void {
    const final = STAYS_CLOSED[code];
    if (final) {
      if (code === 4002 && this.table) this.opts.storage.removeItem(tokenKey(this.table));
      if (code === 4002 || code === 4004) {
        this.view = null;
        this.table = null;
      }
      this.setStatus(final);
      return;
    }
    if (this.stopped) return;
    this.setStatus('reconnecting');
    const wait = backoff(this.attempt, this.opts.random());
    this.attempt += 1;
    this.timer = this.opts.setTimer(() => {
      this.timer = null;
      this.connect();
    }, wait);
  }

  private cancelTimer(): void {
    if (this.timer !== null) this.opts.clearTimer(this.timer);
    this.timer = null;
  }

  private setStatus(status: Status): void {
    this.status = status;
    this.emit();
  }

  private emit(): void {
    for (const listener of this.listeners) listener();
  }
}
