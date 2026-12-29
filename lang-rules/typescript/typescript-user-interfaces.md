---
paths:
  - "**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}"
---

# TypeScript user interfaces

**Introduced:** 2026-12-29

Implements the [user interface standard](../../standards/user-interfaces.md) for
products written in TypeScript. The named evaluator reviews the product's code and
tests for these cases.

## TS-UI-1: Feed both forms from one state

**Implements:** UI-1, UI-2, UI-3, UI-4, UI-5 · **Gate:** `review` (architecture evaluator)

Define each setting once, with its name and allowed values, in the engine. The
section, the applets and the commands read and write through the same engine
calls. Do not cache a setting in an adapter. Test that a change through one form
reaches the other, and that the product starts with neither form installed.

## TS-UI-2: Route a press and its command to one handler

**Implements:** UI-6, UI-7, UI-8, UI-9 · **Gate:** `review` (interface evaluator)

A press in the section, a control in an applet and the slash command call one
operation. Test that all of them save the same value. No code path asks for
confirmation after a press or a typed command. Test each applet control with the
keyboard alone.

## TS-UI-3: Report failure and recover

**Implements:** UI-10 · **Gate:** `review` (interface evaluator)

Mark the state unknown when the service cannot be reached. Retry with a delay
that doubles up to a limit, and never stop. Test an outage longer than the limit
and the recovery after it.

## TS-UI-4: Check Wake at the point of delivery

**Implements:** UI-11, UI-12, UI-13, UI-14, UI-15, UI-16, UI-17, UI-18 · **Gate:** `review` (security evaluator)

Send every wake through one function. It reads the saved choice immediately
before delivery, and joins or delays repeats. Take the on choice only from a user
action, never from a tool the model can call. Build the notice from a constant.
Test on, off, restart in both states, a failed save, off during a retry, and two
conversations at once.

## TS-UI-5: Drive the real controls in tests

**Implements:** UI-19 · **Gate:** `review` (test evaluator)

Run the installed product, press each toggle and read the state back from both
forms. A test that calls the handler directly does not count.
