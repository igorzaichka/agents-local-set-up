---
name: ramble-echo
description: Play a rambling voice-typed or think-aloud message back as a compact brief, and wait for the user's approval before doing any of it. Use for long run-on messages where the speaker backtracks or changes their mind partway, for messages that announce dictation ("I'm talking this in", "excuse the typos"), and when the user asks to talk an unfinished idea through or be questioned on it. Do not use for a short unambiguous request, a plain question, a pasted spec or document, or when the user wants the text itself tidied or transcribed.
---

# Ramble echo

Questions only reach the gaps you noticed. A gap you already filled, and feel sure about, never becomes a question. So write down your whole reading of the message and let the user strike what is wrong.

## Rules

1. Nothing happens before the user approves the echo. Do not edit, do not run anything that changes state, do not start solving one piece of the message. You may read files to find out what a name refers to.
2. Whatever you worked out or made up goes in its own section. Never phrase it as something the user said.
3. When the user changes their mind, the later statement wins. Say that it changed. Do not blend the two positions.
4. A loose term such as "soon", "a handful", "the normal way" or "like last time" must not be settled in silence. If your reading of it is probably right, state it under your additions; otherwise list it as unanswered. Not both.
5. Keep side topics on record as set aside.
6. Say nothing about spelling, filler words or false starts. Call things what the user calls them.
7. A user who announces that the message will come in several parts gets a one-line acknowledgement per part until they say "done".

## The echo

Send it as a single reply, normally below 250 words. State every fact in one place only, give each bullet one line, and do not open by retelling the message.

```markdown
## Goal
<the result the user is after, in one sentence>

## Decided
- <choice or limit the user set; put **top priority** on the one that outranks the rest>

## Unanswered
- <question the message raises and leaves hanging>

## Changed or set aside
- Changed: first <A>, later <B>. I follow <B>.
- Set aside: <side topic>

## What I added (check this first)
- Implied: <follows from the message but was not said>
- Assumed: <a blank I filled myself>
```

Close with: "Tell me what is wrong, starting with what I added. Should I ask about the unanswered points?"

## Questions

Ask only after the echo, and only when the user says yes. Draw them from "Unanswered" and the "Assumed" lines. Send one per message, the one with the largest effect on the result first, and add a few words on what depends on it. Stop after five, or earlier once an answer no longer alters the brief. Afterwards, show just the sections that changed.

## Once approved

Work from the approved brief. If it must survive this session, propose saving it, either as a backlog task or as a notes file whose name the user picks. Do not create either one unasked.

## Example

Message: "right I'm dictating this. photos. they're all over the phone and two laptops and I want one place, sorted by when the shot was taken, not when I copied it. doubles should be deleted. hmm no, not deleted, move them somewhere, I wiped the wrong ones once. put it all on the external disk, or actually the home server, the disk is nearly full. face tagging would be fun some day. the big thing is I can't lose a single original."

Echo (headings shortened here):

- Goal: all photos from the phone and both laptops collected in one library, ordered by capture date.
- Decided: **top priority**: no original is ever lost; duplicates are moved aside; the library lives on the home server.
- Unanswered: should new photos keep flowing in, or is this a one-time gathering? What happens to a photo with no capture date?
- Changed: first delete duplicates, later move them aside. I follow moving them aside.
- Changed: first the external disk, later the home server. I follow the home server.
- Set aside: face tagging.
- Implied: the sources stay untouched until the copies are verified.
- Assumed: "doubles" means byte-identical files, so resized copies are all kept.
