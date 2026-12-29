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

**Implements:** UI-1, UI-2, UI-3, UI-4, UI-5, UI-6 · **Gate:** `review` (architecture evaluator)

Ship both forms. Define each setting once, with its name and allowed values, in
the engine. The section, the applets and the commands read and write through the
same engine calls. Put every setting of the section in an applet. Test that a
change in one form reaches the other within 30 seconds, that the product starts
with neither form installed, and that its status command names the missing form.

## TS-UI-2: Route a press and its command to one operation

**Implements:** UI-7, UI-8, UI-9, UI-10, UI-11, UI-12, UI-13 · **Gate:** `review` (interface evaluator)

A press, an applet control and the slash command call one operation. Test that all
of them save the same value, and that the row shows the current state and an
installed, prefixed command. No code path asks for confirmation after a press or a
typed command. Use every applet control with the keyboard alone in a test.
Take colors from Lux styles and panel tones, not fixed values. Check each applet on
Dark, on Light, and after a change of theme while it is open.

## TS-UI-3: Report failure and recover

**Implements:** UI-14, UI-15 · **Gate:** `review` (interface evaluator)

Show the state as unavailable, or label it as last known. Retry with a delay that
doubles up to a limit, and never stop. Test an outage longer than the limit and the
recovery after it. Test that the message names the failure and the remedy, without
private content.

## TS-UI-4: Check Wake at the point of delivery

**Implements:** UI-16, UI-17, UI-18, UI-19, UI-20, UI-21, UI-22, UI-23, UI-24, UI-25, UI-26, UI-27, UI-28 · **Gate:** `review` (security evaluator)

Send every wake through one function. It reads the saved choice immediately before
delivery, and joins or delays repeats. Accept on only from a user action: test that
no MCP tool, skill or shell command that an agent runs can turn it on. Build the
notice from a constant. Test on, off, restart in both states, a failed save, off
during a retry, an uncertain delivery, and two conversations at once. Test the
reason shown when a wake cannot arrive, the waiting message, and the instructions
for the host's permission.

## TS-UI-5: Drive the real controls in tests

**Implements:** UI-29 · **Gate:** `review` (test evaluator)

Run the installed product. Press each toggle, run its command, and read the state
back from both forms. Repeat across a restart, a lost service, a failed save, and
Wake turned off while a wake waits. A test that calls the handler directly does not
count. Where the host sends no clicks, test the command.
