# User interfaces

**Introduced:** 2026-12-29

Every Punt Labs product works in two forms: a section in
[punt-panel](https://github.com/punt-labs/punt-panel) for the terminal, and
applets in [Lux](https://github.com/punt-labs/lux) for windows. This standard
says what each form owes the user, and when a product may start the agent.

It applies [user intent](architecture.md#user-intent-across-punt-labs-products)
to what people see and press. Each form has its own design guide: the
[punt-panel design system](https://github.com/punt-labs/punt-panel/blob/main/docs/DESIGN-SYSTEM.md)
and the
[Lux design system](https://github.com/punt-labs/lux/blob/main/docs/design-system.md).

## Terms

- **Product:** anything Punt Labs releases that a person installs to use with a
  coding agent. Shared services count. Libraries and SDKs do not.
- **Section:** the block of rows a product adds to punt-panel.
- **Applet:** a program that adds an entry to the Lux menu, opens a frame (a
  Lux window) from it, and answers clicks itself, without an agent.
- **Toggle:** a control that changes a setting between fixed values.
- **Wake:** starting the agent when it is idle.

## Two forms

### UI-1: Ship a section and an applet

**Applies to:** go, python, typescript

Every product ships a punt-panel section and at least one Lux applet. The product
chooses which applets it needs. It does not choose whether to have one. The first
applet shows the product's state and its settings.

### UI-2: Give each form the work it suits

**Applies to:** go, python, typescript

The section shows status at a glance, offers quick toggles, and names the command
for more. Applets are for browsing, detail, editing and longer tasks. Every
setting in the section is also in an applet.

### UI-3: Keep one source of truth

**Applies to:** go, python, typescript

The product's service or its saved settings hold the state. Neither form keeps
its own copy. A change made in one form, or by a command, shows in the other
within 30 seconds, and at once in the form where it was made.

### UI-4: Use the same words in both forms

**Applies to:** go, python, typescript

A setting has one name and one set of values. The section, the applets, the
commands and the documentation all use them.

### UI-5: Work without either form

**Applies to:** go, python, typescript

A product does its job when punt-panel or Lux is not installed. It says once what
is missing and how to add it. It does not repeat this or stop working.

## Controls

### UI-6: Make every toggle in the section pressable

**Applies to:** go, python, typescript

A person can click any toggle in the section where the host sends clicks. The row
shows the current state, not what a click would do. Where the host does not send
clicks, the command beside the toggle is the control.

### UI-7: Show the command beside the toggle

**Applies to:** go, python, typescript

The right side of a toggle's row names the slash command that does the same as
the click, with its plugin prefix: `/biff:wake`. The click and the command have
the same effect and save the same choice. Show only a command that is installed.

### UI-8: Ask once

**Applies to:** go, python, typescript

Turning on a feature is all the consent it needs. A product never asks a person
to confirm what they typed or pressed, and never needs a second switch for the
feature to work. Where a mistake would lose something, offer a way to undo it.
A product may ask for a value it lacks.

### UI-9: Reach every applet action by keyboard

**Applies to:** go, python, typescript

A person can open an applet and use every control in it without a mouse.

### UI-10: Say what is wrong

**Applies to:** go, python, typescript

When a product cannot reach its service, both forms say so, keep trying, and
recover without being asked. A form never shows old state as current. An error
says what failed and what to do, without private content.

## Wake

### UI-11: Give each product one Wake switch

**Applies to:** go, python, typescript

One switch, `/<product>:wake on|off`, covers everything of the product's that can
start an idle agent: channels, plugins, extensions, applet clicks and timers. No
other setting starts an idle agent. A product that never does so has no switch.

### UI-12: Keep Wake to idle agents

**Applies to:** go, python, typescript

Wake covers starting an idle agent and nothing else. A hook that runs at the end
of a turn is not Wake, and neither are sounds, spoken notifications or messages
shown to the person. None of them needs Wake to be on.

### UI-13: Let only the user turn Wake on

**Applies to:** go, python, typescript

Wake is off until the user turns it on. An agent, an applet acting alone, a
message or an install never turns it on.

### UI-14: Keep the Wake choice

**Applies to:** go, python, typescript

On and off both last through reloads, restarts, upgrades and crashes. Off takes
effect at once and cancels waiting wakes, even if saving fails. Input that
arrives while Wake is off is kept for the agent to read later. Delivery is
retried without end, with growing delays up to a limit.

### UI-15: Wake the right conversation, without content

**Applies to:** go, python, typescript

A wake reaches only the conversation it is for. Its text is one fixed line that
names the product and the tool to call. It carries nothing from the message or
the applet.

### UI-16: Limit how often a product wakes the agent

**Applies to:** go, python, typescript

A product joins bursts into one wake and spaces out repeats for input that has
not been read. It does not wake an agent that is already working.

### UI-17: Show whether Wake works

**Applies to:** go, python, typescript

Both forms show the Wake switch in the same words. They show `Wake on` alone only
when a wake can arrive. Otherwise they add the reason and the fix. When a click in
an applet needs an agent and Wake is off, the applet says the input is waiting.

### UI-18: Explain what the host requires

**Applies to:** go, python, typescript

A host may need its own permission before a product can wake the agent, such as a
launch flag. That is not a second Punt Labs switch, and the product adds none of
its own. It names the permission, says how to give it, and prefers the way that
asks the user least.

## Proof

### UI-19: Test both forms through their real controls

**Applies to:** go, python, typescript

Tests press each toggle in both directions, run its command, and check that the
other form follows. They cover a restart, a lost and recovered service, a failed
save, and Wake turned off while a wake is waiting.
