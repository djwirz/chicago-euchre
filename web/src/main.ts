import '@djwirzz/tokens/crapless.css';
import '@djwirzz/components/announcer';
import '@djwirzz/components/button';
import '@djwirzz/components/invite-link';
import '@djwirzz/components/join-form';
import '@djwirzz/components/seat-ring';
import '@djwirzz/components/status-banner';
import './style.css';
import { announcements } from './announce.ts';
import { TableClient, tokenKey } from './client.ts';
import type { View } from './protocol.ts';

const app = document.getElementById('app')!;
const announcer = document.querySelector('pb-announcer')!;
const NAME_KEY = 'euchre:name';

/** The table code lives after `#`, so the server never sees it in a request (like Crapless). */
const tableFromHash = (): string | null => new URLSearchParams(location.hash.slice(1)).get('t');

function socketUrl(): string {
  const set = import.meta.env.VITE_SERVER as string | undefined;
  if (set) return set;
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;
}

function inviteUrl(table: string): string {
  return `${location.origin}${location.pathname}#t=${encodeURIComponent(table)}`;
}

function showJoin(table: string | null): void {
  app.replaceChildren();
  const title = document.createElement('h1');
  title.textContent = 'Chicago euchre';
  const form = document.createElement('pb-join-form');
  form.submitLabel = table ? 'Sit down' : 'Open a table';
  form.value = localStorage.getItem(NAME_KEY) ?? '';
  const note = document.createElement('p');
  note.className = 'muted';
  note.textContent = table
    ? 'You have been invited to a table.'
    : 'Open a table, then send the link to the other three.';
  form.addEventListener('pb-join', (event) => {
    const { name } = (event as CustomEvent<{ name: string }>).detail;
    localStorage.setItem(NAME_KEY, name);
    form.loading = true;
    play(name, table);
  });
  app.append(title, note, form);
}

function play(name: string, table: string | null): void {
  const client = new TableClient({
    url: socketUrl(),
    table,
    name,
    storage: localStorage,
  });

  const banner = document.createElement('pb-status-banner');
  banner.slow = true;
  const body = document.createElement('div');
  body.style.display = 'grid';
  body.style.gap = '1rem';
  app.replaceChildren(banner, body);

  banner.addEventListener('pb-action', (event) => {
    const { status } = (event as CustomEvent<{ status: string }>).detail;
    if (status === 'elsewhere') client.start();
    else if (status === 'outdated') location.reload();
    else {
      history.replaceState(null, '', location.pathname);
      client.stop();
      showJoin(null);
    }
  });

  let shown: View | null = null;
  let spoken: View | null = null;
  client.subscribe(() => {
    banner.status = client.status === 'live' ? '' : client.status === 'reconnecting' ? 'connecting' : client.status;
    const view = client.view;
    if (view && view !== spoken) {
      for (const line of announcements(spoken, view)) void announcer.announce(line);
      spoken = view;
      if (tableFromHash() !== view.table) history.replaceState(null, '', `#t=${encodeURIComponent(view.table)}`);
    }
    if (view !== shown) {
      shown = view;
      if (view) drawTable(body, view);
    }
  });
  client.start();
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') client.retryNow();
  });
  addEventListener('online', () => client.retryNow());
}

function drawTable(body: HTMLElement, view: View): void {
  body.replaceChildren();
  const seated = view.players.filter((p) => p.name !== null).length;
  const ring = document.createElement('pb-seat-ring');
  ring.seats = view.players.length;
  ring.you = view.you;
  ring.players = view.players;
  ring.acting = view.acting;
  ring.dealer = view.dealer;
  body.append(ring);

  if (view.phase === 'waiting') {
    const wait = document.createElement('p');
    wait.textContent = `Waiting for ${view.players.length - seated} more.`;
    const invite = document.createElement('pb-invite-link');
    invite.url = inviteUrl(view.table);
    invite.title = 'Chicago euchre';
    invite.label = 'Invite';
    body.append(wait, invite);
  } else {
    const next = document.createElement('p');
    next.className = 'muted';
    next.textContent = 'The hand is dealt. Bidding is not built yet.';
    body.append(next);
  }
}

const table = tableFromHash();
const name = localStorage.getItem(NAME_KEY);
// A link we already hold a seat for goes straight back in; anything else asks for a name first.
if (table && name && localStorage.getItem(tokenKey(table))) play(name, table);
else showJoin(table);
