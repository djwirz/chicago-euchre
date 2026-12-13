# 3. Python server, TypeScript client

Date: 2026-12-13
Status: Accepted

## Context
Dan wants more Python where it fits. Crapless already pairs a Python server with a TypeScript page.

## Options considered
1. **Python (FastAPI) server and a TypeScript page.**
2. **TypeScript on both sides:** shares types for free, less Python.
3. **Elixir:** a good fit for tables as processes, but slower to build here.

## Decision
Option 1, with the message types for the page generated from the server's models, as in Crapless.

## Why
A familiar path, which suits a project picked up now and then.

## Consequences
The rules live in Python only, so the page asks the server which moves are legal.
