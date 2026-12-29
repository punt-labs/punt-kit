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

The product's service or its saved settings hold the state. A form may hold the
last answer to draw it, but never decides or saves from it.

### UI-4: Show a change in both forms

**Applies to:** go, python, typescript

A change shows at once in the form where it was made. It shows in the other within
30 seconds while the service can be reached.

### UI-5: Use the same words in both forms

**Applies to:** go, python, typescript

A setting has one name and one set of values in the section, the applets and the
documentation. A command may have its own verb, such as `/vox:mute`. Its help and
its answer use the setting's name and values.

### UI-6: Work without the other product

**Applies to:** go, python, typescript

A product does its job when punt-panel or Lux is not installed. Its status or
doctor command says what is missing and how to add it. It never interrupts the
person to say so.

### UI-7: Support every theme

**Applies to:** go, python, typescript

Every applet reads well in both Lux themes, Dark and Light, and follows a change of
theme while it is open. The section reads well in every theme of its host. Text
reaches a contrast of 4.5 in each, and no state is shown by color alone.

## Controls

### UI-8: Make every toggle in the section clickable

**Applies to:** go, python, typescript

A person can click any toggle in the section, on every host that sends clicks. The
row shows the current state, not what a click would do.

### UI-9: Show the command beside the toggle

**Applies to:** go, python, typescript

Every toggle has a slash command for the same setting. The right side of the row
names it with its plugin prefix, as in `/biff:wake`. The click and the command
save the same choice. A command that is not installed is not shown. Where the host
sends no clicks, the command is the control.

### UI-10: Never ask for confirmation

**Applies to:** go, python, typescript

A product never asks a person to confirm what they typed or pressed. Turning a
feature on is all the consent it needs. A host's own prompts apply only to calls
the agent chose. A product may ask for a value it lacks.

### UI-11: Need only one switch

**Applies to:** go, python, typescript

A feature works as soon as it is turned on. It never waits for a second setting.

### UI-12: Offer a way back

**Applies to:** go, python, typescript

Where a mistake would lose something, the product keeps it and offers a way to
bring it back.

### UI-13: Work from the keyboard

**Applies to:** go, python, typescript

A person can open an applet and use every control in it without a mouse.

### UI-14: Say what failed

**Applies to:** go, python, typescript

When a product cannot reach its service, both forms say what failed and what to
do, without private content. Old state is marked as old.

### UI-15: Recover without being asked

**Applies to:** go, python, typescript

A product keeps trying to reach its service, with growing delays up to a limit, and
both forms return to normal by themselves.

## Wake

### UI-16: Give each product one Wake switch

**Applies to:** go, python, typescript

One switch, `/<product>:wake on|off`, covers everything of the product's that can
start an idle agent: channels, plugins, extensions, applet clicks and timers. No
other setting starts an idle agent. A product that never does so has no switch.

### UI-17: Keep Wake to idle agents

**Applies to:** go, python, typescript

Wake covers starting an idle agent and nothing else. A hook that runs at the end
of a turn is not Wake, and neither are sounds, spoken notifications or messages
shown to the person. None of them needs Wake to be on.

### UI-18: Let only the user turn Wake on

**Applies to:** go, python, typescript

Wake is off until the user turns it on. No agent, message, install or applet
acting alone can turn it on. A command the user typed counts as the user, even when
the host runs it through a tool. The tool refuses any other call.

### UI-19: Keep the Wake choice

**Applies to:** go, python, typescript

On and off both last through reloads, restarts, upgrades and crashes. It is
saved for the user in that checkout, so a new conversation there starts with it.

### UI-20: Turn Wake off at once

**Applies to:** go, python, typescript

Off takes effect immediately and cancels waiting wakes, even if saving fails.

### UI-21: Keep input that arrives while Wake is off

**Applies to:** go, python, typescript

The agent can read it later.

### UI-22: Retry only what did not arrive

**Applies to:** go, python, typescript

While Wake is on, a wake that certainly did not arrive is tried again, with
growing delays up to a limit and no limit on attempts. One that may have arrived
is not sent again as recovery.

### UI-23: Wake only the right conversation

**Applies to:** go, python, typescript

A wake reaches the conversation it is for and no other.

### UI-24: Send no content in a wake

**Applies to:** go, python, typescript

The text is one fixed line that names the product and the tool to call. It carries
nothing from the message or the applet.

### UI-25: Limit how often a product wakes the agent

**Applies to:** go, python, typescript

A product joins bursts into one wake and spaces out reminders about unread input.
It does not wake an agent that is already working.

### UI-26: Show whether Wake works

**Applies to:** go, python, typescript

In a product with a Wake switch, both forms show it in the same words. They show
`Wake on` alone only when a wake can arrive. Otherwise they add the reason and the
fix. When the host does not say whether it can, they say that it is not known.

### UI-27: Say when input is waiting

**Applies to:** go, python, typescript

When a click in an applet needs an agent and Wake is off, the applet says that the
input is waiting.

### UI-28: Explain what the host requires

**Applies to:** go, python, typescript

A host may need its own permission before a product can wake the agent, such as a
launch flag. That is not a second Punt Labs switch, and the product adds none of
its own. It names the permission, says how to give it, and prefers the way that
asks the user least.

## Proof

### UI-29: Test both forms through their real controls

**Applies to:** go, python, typescript

Tests press each toggle in both directions, run its command, and check that the
other form follows. They cover a restart, a lost and recovered service, a failed
save, and Wake turned off while a wake is waiting.
