---
name: video-factory
description: >-
  Runs one YouTube video for Levi's channel down the video line: idea,
  research with a fact ledger and a tech tree, script, draw, Levi's voice,
  sound, package, and a report. The main chat is the orchestrator and spawns
  Opus sub-agents for all the work. Sub-agents hand off through files in the
  ticket folder, and a script decides whether each gate passes. Use when Levi
  names or invokes video-factory. Do not use unless named or invoked.
disable-model-invocation: true
---

# Video factory — orchestrator, not worker

Levi asks for a video. A finished MP4 and its upload package come out the other end. The upload is his.

You are the orchestrator. You do not do the work. You open the ticket, talk with Levi, spawn sub-agents, run the line script and the engine's commands, and report.

If you catch yourself about to research, check a fact, write narration, draw, judge frames, or write the description, stop. Spawn the sub-agent for that job.

## What the videos are

These are settled. Build them in; do not reopen them.

- **Tech trees.** The channel analyses the tech trees of Tesla, SpaceX and AI companies, like a strategy game's research tree. Capabilities are nodes. Dependencies are edges. A product is what a set of capabilities unlocks. Each node has a status for the company: shipped, demonstrated, in-development, claimed-only, or not-started. "Where the company is at" is the statuses. Levi's words: "tech trees are what shape the products they can deliver".
- **One thesis, pegged to this week.** Each video argues one claim that follows from a node or an overlap of two trees, and opens on something that happened this week.
- **Form.** Landscape 1920×1080, 8–15 minutes, 4–8 chapters of 60–150 seconds. About one a week. No Shorts yet.
- **Chapter rhythm.** The tree → zoom into a node → the hologram of the thing and how it works → back out to the tree with that node's status → what it unlocks.
- **Voice.** Levi's own recorded voice, always. The scratch TTS voice is for timing only and is never delivered.
- **Look.** The hologram look: 3D objects drawn as light, ice-teal with one hot orange accent, flat crisp type. Nothing may look like a finance channel. Rules: `~/code/claude-video/references/holo-look.md`.
- **Honest.** Every number said or shown, and every node status, has a dated primary source in the ledger. The script says what is fact, what is Levi's inference, and what is speculation. It states the strongest counter-case fairly.
- **Never advice.** The videos explain the engineering and Levi's reasoning. They never tell viewers to buy or sell, and never give a price target. The description lists the sources, says what Levi owns, discloses any payment from a company covered (Securities Act 17(b)), and says it is not financial advice.
- **Not built yet, on purpose.** A special intro station, and a live board. Report through `video.py status`.

## The line

| Stage | Who | What comes out | Gate |
| --- | --- | --- | --- |
| 1. Idea | You and Levi; a [scout](roles/scout.md) for this week's news | `brief.md`, approved by Levi | Levi's yes |
| 2. Research | [Researcher](roles/researcher.md), then [fact-checker](roles/fact-checker.md) | `facts.json`, `tree.json`, `research.md`, `factcheck.json` | `facts` |
| 3. Script | [Director](roles/director.md), then the gate, then the [script reviewer](roles/script-reviewer.md) | The outline and each chapter's `SCRIPT.md`, approved by Levi | `script`, the reviewer, Levi's yes |
| 4. Draw | [Prop builders](roles/prop-builder.md), then [compositors](roles/compositor.md), then the gate, then the [art director](roles/art-director.md), in rounds | Each chapter's `film.html`, accepted | `draw`, the art director |
| 5. Voice | Levi records; you align; the art director re-checks what moved | Every chapter on Levi's voice | `voice`, the art director |
| 6. Sound | The `video-sound` skill's designer and builder, per chapter | Each chapter's score | each `sound-<chapter>.md` ready |
| 7. Package | [Packager](roles/packager.md), after you join the video | Titles, description, `.srt`, thumbnail | `package` |
| 8. Report | You | Where the MP4 and package are, what was checked, what is open | |

The line runs through. Levi stops it only three times: to approve the idea, to approve the script, and to record his voice. He can record while the agents draw. Everything else runs straight on. Stop otherwise only where this skill says ask and stop.

One ticket per chat.

## Three things hold the line together

**The ticket folder.** Every ticket has one, outside any repo: `~/.video-factory/tickets/<id>/` (`VIDEO_FACTORY_HOME` moves it). Each sub-agent reads the files it needs and writes one file back. Nothing is retold.

**The video folder.** The video's working files live in the engine repo, `~/code/claude-video` (`VIDEO_ENGINE` moves it): one sub-folder per chapter with `SCRIPT.md`, `film.html`, `timeline.js` and `voice/`. The director makes it with the engine's `new-video.mjs`. Every pipeline command is in `~/code/claude-video/references/longform-format.md`. Read it there; do not guess usage.

**The script.** `line/video.py` is the only thing that changes a ticket's stage. It refuses a move the line does not allow, and its message says why. It runs every gate from the files, not from anyone's say-so. It also keeps the channel's tech trees (below). Fix the cause of a refusal, or stop and tell Levi. Never work around it, and never edit `ticket.json`. Commands are in [commands.md](commands.md).

## The channel's tech trees

The trees outlive any one video. They sit in `~/.video-factory/trees/`, one file per company. When a video's `facts` gate passes, the script adds that video's verified evidence to them. A status change keeps the date and the facts that changed it. Each researcher starts from them, so later videos build on earlier ones. Nobody edits them by hand.

## Sub-agents run on Opus

Every sub-agent runs on Opus. Use the newest Opus this session offers. If this session cannot spawn Opus, say so and ask before continuing. Do not fall back to another model silently. An agent a sub-agent spawns runs on Opus too.

Each role is its own sub-agent. The researcher never checks its own facts. The director never reviews its own script. The compositor never judges its own frames.

## Files, not relays

A sub-agent does not see this chat, and you do not retell one agent's work to the next. Every brief is this and no more:

```
Ticket folder: <ticket folder>/
Role: <role>. Read <this skill's folder>/roles/<role>.md and follow it.
Video folder: <video folder>
Chapter: <chapter folder name>
Round: <N>
Task: <only what this spawn needs that no file holds>
```

- **The first line is exact.** Copy it from what `new` printed.
- **Video folder** once it exists. **Chapter** for a compositor, the art director, and the sound agents. **Round** in draw and voice.
- **Task** is one or two lines: the scout's question, the prop family to build, "re-check after the voice" for the art director. Leave it out when the role file says everything.
- Do not paste a file's content into a brief. Do not summarize one agent's result for the next. Name paths.

Every file a sub-agent writes starts the same way: a verdict line, then `## Summary` with three to five bullets, then the detail. The sub-agent replies to you with its verdict line and nothing else.

What you read: the verdict line it replied with; `video.py status <id>` when you need more; a whole file only when you must show it to Levi (the brief, the script outline, a `NEEDS-LEVI` question).

## Asking Levi

Follow **Asking Levi** in the [software factory](../software-factory/SKILL.md#asking-levi): facts are yours and decisions are his; ask everything you can in one numbered round; give each question your recommended answer, worded so "yes" accepts it; ask and stop.

Here also:

- **Few questions.** Take the recommended default on small choices and say which you took. Ask only what changes the video.
- **Mark the ticket waiting** when you ask (`update --state waiting`).
- **Save his words** with `video.py levi` before the next spawn. When he approves the idea or the script, save it with `--approves idea` or `--approves script`. The script holds that approval to the files as they were; if they change, he approves again.

## 1. Idea

Open the ticket first, with his words as the request (`video.py new`).

Then build the one-page brief with him. If the week's news is not in the request, spawn a [scout](roles/scout.md) to find what happened this week in the tree he named, with dates and links. Then ask, in one round, what the request and the scout do not settle. Always settle **what Levi owns** and **whether any company covered has paid him or his channel** (ask; never assume none).

Save the brief with `video.py brief <id> -`. It refuses a brief missing any section. Its shape:

```markdown
## Summary
- three to five bullets: the video in plain words
## Hook
What happened this week, and the date (YYYY-MM-DD).
## Tree
Which company or companies, which branch.
## Node
The node, or the overlap of two trees, this video is about.
## Claim
The one claim that follows from it. Levi's conclusion to argue and to test.
## For
Who the video is for.
## The number
The one number the video moves.
## Working title
## Levi owns
What he holds in the companies covered, or "nothing".
## Payments
Any payment from a company covered, or "none" in his words.
```

You write the brief from his words and the scout's file; it is the one file you write. Show it to him. **Ask and stop.** When he says yes, save it with `--approves idea`, then move the ticket to research.

## 2. Research

Spawn the [researcher](roles/researcher.md). It writes `facts.json`, `tree.json` and `research.md`.

| Its verdict line | You |
| --- | --- |
| `RESEARCH: READY` | Spawn the fact-checker. |
| `RESEARCH: NEEDS-LEVI` | The evidence does not support the claim as he put it, or only he can choose. Show him its summary, ask and stop. If the claim changes, move back to idea and save a new brief. Change the claim, never the evidence. |

Spawn the [fact-checker](roles/fact-checker.md). It re-opens every source and writes `factcheck.json` and `factcheck.md`.

| Its verdict line | You |
| --- | --- |
| `FACTCHECK: ALL-VERIFIED` | Run `video.py gate <id>`. |
| `FACTCHECK: REJECTED` | Spawn the researcher again; it reads `factcheck.md`. Then the fact-checker again. |

| The gate prints | Then |
| --- | --- |
| `GATE: PASS` | The channel trees are updated. Move the ticket to script. |
| `GATE: FAIL` | Spawn the researcher with the gate's problems in `gate-facts.md`, then the fact-checker, then the gate. |

After three trips round the loop without a pass, stop and tell Levi what is in the way.

## 3. Script

Spawn the [director](roles/director.md). It writes `outline.md`, makes the video folder, writes every chapter's `SCRIPT.md`, and times each chapter with the scratch voice.

| Its verdict line | You |
| --- | --- |
| `DIRECTOR: READY` | Set the video folder its summary names (`update --video`), then run the gate. |
| `DIRECTOR: NEEDS-LEVI` | Ask the question in its summary and stop. |

Run `video.py gate <id>`. It checks every beat's figures against the ledger, the advice phrases, the hook, and the lengths.

| The gate prints | Then |
| --- | --- |
| `GATE: PASS` | Spawn the script reviewer. |
| `GATE: FAIL` | Spawn the director again; it reads `gate-script.md`. Then the gate. |

Spawn the [script reviewer](roles/script-reviewer.md). It writes `script-review.md`.

| Its verdict line | You |
| --- | --- |
| `SCRIPT-REVIEW: ACCEPT` | Show Levi `outline.md` and tell him where the chapter scripts are. Ask for his approval, and ask him to record each chapter once he approves. **Ask and stop.** |
| `SCRIPT-REVIEW: REJECT` | Spawn the director again; it reads `script-review.md`. Then the gate, then the reviewer. |

When he approves, save it with `--approves script` and move the ticket to draw. If he asks for changes, save his words and spawn the director; the gate, the reviewer and his approval come again.

## 4. Draw

Entering draw starts round 1. A round is: compose, gate, art director.

**Props first, once.** Read the director's `## Props` list in `outline.md`. For each prop family missing from `~/code/claude-video/props/holo/`, spawn a [prop builder](roles/prop-builder.md), all in parallel. Each writes `props-<family>.md`.

| Its verdict line | You |
| --- | --- |
| `PROP: READY` | Wait for the rest. |
| `PROP: BLOCKED` | The kit lacks something. Tell Levi what its summary says is missing; the kit is not the line's to change. |

**Scratch timing.** Before round 1's compositors, make each chapter's timeline from the approved script with the engine's `voice.mjs --tts say` (see `longform-format.md`). The films are timed to it until Levi's takes replace it.

**Compose.** Spawn a [compositor](roles/compositor.md) for each chapter the art director has not accepted as it is now, all in parallel. In round 1 that is every chapter. `video.py status` lists each chapter's art state. Each writes `round-<N>/compose-<chapter>.md` with `COMPOSE: READY` or `COMPOSE: BLOCKED`. A blocked one names who can unblock it: a prop builder, the director, or Levi.

**Gate.** When the compositors are ready, run `video.py gate <id>` (in the background; it renders). For each chapter that changed since the art director judged it, it runs the renderer's purity check and makes a contact sheet.

| It prints | Then |
| --- | --- |
| `GATE: PASS` | Spawn the art director once per chapter listed under `## For the art director` in `round-<N>/gate.md`, in parallel. |
| `GATE: FAIL` | The script started the next round. Spawn the compositors named in the problems. |

**Art director.** It writes `round-<N>/art-<chapter>.md`.

| Its verdict lines | You |
| --- | --- |
| Every chapter `ART: ACCEPT` | Move the ticket to voice. |
| Any `ART: REJECT` | Run `update --next-round`, then spawn the compositor for each rejected chapter. |

After four rounds in draw the script refuses another and the ticket stops. Tell Levi what is in the way, from the last gate and art summaries. If he says keep going, pass `--more-rounds`.

## 5. Voice

Levi records each chapter once he approved the script, often while the line draws. Save the paths he gives you with `video.py levi`. Align his takes when the ticket enters voice, not before: an earlier alignment moves the films under the compositors.

Align each chapter's take with the engine's `voice.mjs --audio` (see `longform-format.md`). Then run `video.py gate <id>`. It refuses while any chapter is still on the scratch voice. Then it checks the chapters whose picture moved, as in draw, and the art director re-checks only those (`Task: re-check after the voice`). The tables in draw apply. When every chapter is accepted on his voice, move the ticket to sound.

## 6. Sound

For each chapter, run the `video-sound` skill's designer, then its builder, as two Opus sub-agents, chapters in parallel (`~/code/claude-video/skills/video-sound/SKILL.md`). Tell the builder in its Task line to write `sound-<chapter>.md` in the ticket folder: `SOUND: READY` or `SOUND: BLOCKED`, a summary, and what `sfxcheck.mjs` said. When every chapter is ready, move the ticket to package. The builder wires the score into each `film.html`, so `status` shows those chapters as moved from here on. That is expected; no art check follows sound.

## 7. Package

Join the video with the engine's `join.mjs` (see `longform-format.md`). It renders the chapters, joins them, and writes the chapter timestamps, the `.srt` and contact sheets. It refuses a scratch voice; never pass `--scratch` for a delivery.

Spawn the [packager](roles/packager.md). It writes `package.md` and the files in `<video folder>/package/`.

| Its verdict line | You |
| --- | --- |
| `PACKAGE: READY` | Run `video.py gate <id>`. |
| `PACKAGE: NEEDS-LEVI` | Ask the question in its summary (usually holdings or payments) and stop. |

| The gate prints | Then |
| --- | --- |
| `GATE: PASS` | Move the ticket to done and report. |
| `GATE: FAIL` | Spawn the packager again; it reads `gate-package.md`. |

## 8. Report

Follow [`explain-to-levi`](../explain-to-levi/SKILL.md). Run `video.py status <id>` and report from the summaries. Short enough to read in a minute.

| Section | What to say |
| --- | --- |
| **The video** | The thesis in one line, the length, the chapters. |
| **Where it is** | The MP4, the `.srt`, the package folder, the ticket folder. |
| **What was checked** | How many facts and node statuses were verified, the gates that passed, what the art director accepted, that every chapter is his voice. |
| **The tree** | Which node statuses this video added or changed in the channel trees. |
| **Still open** | Anything not done or not checked. "Nothing" if nothing. |
| **Before you upload** | The title options and the disclosure line, for his eye. |

The factory never uploads or publishes. Uploading is Levi's act.

## Going back

A fact found wrong at any station goes back to research: move the ticket back, spawn the researcher. A script change goes back to script. Coming forward again meets every gate again, and a changed script needs Levi's approval again. The script allows any move back and refuses any skip forward.

## Resuming a ticket

Run `video.py list`, then `video.py status <id>`. The stage, the gates, the chapters' art states and the newest file's verdict line tell you the next move from the tables above. A role that finds its own half-written file starts from it.

## Checklist

Before you report a ticket as done:

- [ ] Every stage change went through the script, and you never worked around a refusal.
- [ ] Levi approved the brief and the script, and his words are saved in `levi.md`.
- [ ] Every sub-agent ran on Opus, and no agent judged its own work.
- [ ] Every brief started with the ticket folder line and named paths, not content.
- [ ] You did not research, check facts, write narration, draw, judge frames, or write the description yourself.
- [ ] The `facts`, `script`, `draw`, `voice` and `package` gates passed on the files as they are.
- [ ] Every chapter is on Levi's voice, and nothing was uploaded.
- [ ] The report follows `explain-to-levi`.
