# 11. The page is Vite, TypeScript and parts-bin web components, with no UI framework

Date: 2026-12-21
Status: Accepted

## Context
Slice 3B is the phone page (ADR 0003: a TypeScript page that draws the view it is sent). The shared design system `@djwirzz/components` is built as web components, and the page is about ten screens driven by one `view`.

## Options considered
1. **Vite, TypeScript and the components directly,** with a small state-to-DOM renderer and no framework.
2. **React, as Crapless does:** familiar, but a framework for ten screens, and the components need their own typings and event workarounds there.
3. **Server-rendered pages:** the view changes on every move and the socket is already the transport.

## Decision
Option 1. Vite builds `web/` to `web/dist`, which the server already serves (ADR 0009). The theme is `@djwirzz/tokens/crapless.css`, which has the card and seat tokens. Message types in `web/src/protocol.ts` are generated from `server/protocol.schema.json`, and CI fails if they differ. The table code goes after `#` in the invite link, so the server never sees it in a request. The table client (`web/src/client.ts`) has no DOM code and is tested with a fake socket. The page works out nothing about the rules: it draws `legal` and sends one of its entries.

## Why
Fewer moving parts, and the first real use of the components shows what they lack. Hash links need no server change, because the static handler has no fallback route.

## Consequences
- Render's build must run `npm`. Whether its Python build has Node is not confirmed; the runbook says what to do if it does not.
- A change to `web/` redeploys the one service and resets every table (ADR 0009).
- Moving to a framework later means rewriting the renderer, not the client.
