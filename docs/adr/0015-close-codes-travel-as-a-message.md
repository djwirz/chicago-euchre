# 15. The close code travels as a message too

Date: 2026-12-28
Status: Accepted. Builds on ADR 0008.

## Context
The page decides what to do from the close code: offer a new table, stay closed, or reconnect. On the live service a close started by the server reaches the client with no close frame, about twenty seconds late, so a link to a missing table stayed on "Connecting…". The same server code delivers the codes on a local socket, and a close started by the client is answered through the live proxy. Where between the server and the client the frame is lost has not been established.

## Options considered
- Change uvicorn's WebSocket layer and hope the proxy treats it differently: untestable without deploying, and nothing says it would.
- Send the code in an ordinary message, then close: ordinary messages do arrive, and it does not depend on the proxy.

## Decision
Every server close is preceded by a `closing` message with the same code and reason. The page acts on it and closes its own end. The close frame is still sent, and a page that only sees the frame works as before.

## Consequences
An addition to protocol v1: a page from before this ignores the message. That the message gets through the live proxy is expected, not yet seen, until this is deployed.
