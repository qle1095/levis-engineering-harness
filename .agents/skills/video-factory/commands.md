# The line script

`video.py` is in the `line` folder beside this file. It needs Python 3 and nothing else. The commands below use `<line>` for that folder's path.

It keeps each ticket's state, refuses a move the line does not allow, saves Levi's words and approvals, runs the gates, and keeps the channel's tech trees.

| Variable | Default | What |
| --- | --- | --- |
| `VIDEO_FACTORY_HOME` | `~/.video-factory` | Tickets under `tickets/`, the channel trees under `trees/` |
| `VIDEO_ENGINE` | `~/code/claude-video` | The engine the draw and voice gates render with |

## Open a ticket

```bash
python3 <line>/video.py new --title "Shared alloy" --request - <<'REQUEST'
Levi's words, as he typed them
REQUEST
```

It prints the ticket id, the ticket folder, and the line that starts every brief. The ticket opens in idea.

## Save the brief

```bash
python3 <line>/video.py brief <id> - <<'BRIEF'
## Summary
...
BRIEF
```

In idea only. It refuses a brief missing any of: Summary, Hook, Tree, Node, Claim, For, The Number, Working Title, Levi Owns, Payments, or a hook with no `YYYY-MM-DD` date. It writes `brief.md` with `BRIEF: READY` on top.

## Save what Levi said

```bash
python3 <line>/video.py levi <id> --about "The script" [--approves idea|script] - <<'LEVI'
his words, as he typed them
LEVI
```

It appends to `levi.md`. Save his words before the next spawn, and do not tidy them.

`--approves` also records that he approved the files as they are now:

- `idea`: `brief.md`. In idea only.
- `script`: every chapter's `SCRIPT.md` and the ledger. In script only, and only after the script gate passed on them and `script-review.md` accepted them after that gate.

If a file changes afterwards, the approval no longer counts and he approves again.

## Write an update, or move the ticket

```bash
python3 <line>/video.py update <id> --note "what just happened and what happens next"
```

| Flag | When |
| --- | --- |
| `--stage <stage>` | The ticket moves to that stage |
| `--state waiting` / `stopped` | You asked Levi / the line cannot continue. An update without `--state` shows the ticket as working |
| `--video <path>` | The director made the video folder |
| `--title` | The first title turned out wrong |
| `--next-round` | Draw or voice: the art director rejected a chapter this round |
| `--more-rounds` | The stage hit its round limit and Levi said to keep going |

## The moves the script allows

Stages, in order: idea, research, script, draw, voice, sound, package, done.

| From | To | The script requires |
| --- | --- | --- |
| idea | research | `brief.md` saved with `brief`, and Levi approved it as it is |
| research | script | The `facts` gate passed on `facts.json`, `factcheck.json` and `tree.json` as they are |
| script | draw | The `script` gate passed on the chapters and ledger as they are; `script-review.md` starts `SCRIPT-REVIEW: ACCEPT` and is newer than that gate; Levi approved the script as it is. Starts round 1 |
| draw | voice | The art director accepted every chapter as it is now. Starts a round |
| voice | sound | No chapter is on the scratch voice, and the art director accepted every chapter as it is now |
| sound | package | Every chapter has `sound-<chapter>.md` starting `SOUND: READY` |
| package | done | The `package` gate passed on the description, thumbnail, chapters and ledger as they are |
| any stage | any earlier stage | Nothing. Coming forward again meets every check again |

Anything else is refused: a skip forward, a move from done, a move to the stage the ticket is in. The message says why.

## Run a gate

```bash
python3 <line>/video.py gate <id>
```

It runs the gate of the stage the ticket is in and prints `GATE: PASS` or `GATE: FAIL` with each problem. Its rules:

**facts** (research) writes `gate-facts.md`. It fails unless:

- every fact has `id`, `claim`, `value`, `unit`, `as_of` (`YYYY-MM-DD`, not in the future), `source` (a URL), `locator`, `primary` (true or false); ids are unique;
- no fact is more than 400 days old unless it is marked `"historical": true` (`--max-age-days` changes the limit);
- at least one fact is marked `"brief": true` and one `"hook": true`;
- each entry in `names` is a product name holding a digit (`Falcon 9`), not a figure in disguise;
- `factcheck.md` starts `FACTCHECK: ALL-VERIFIED`, and `factcheck.json` marks every fact `verified` with the same `value`, `as_of` and `source` the ledger has now;
- `tree.json` is valid: unique node ids, `kind` capability or product, `owners` a list of lowercase company names, `status` one of shipped / demonstrated / in-development / claimed-only / not-started; edges join two nodes and never go in a circle;
- every node whose status is not `not-started` cites at least one fact in the ledger, and `factcheck.json` verified that status as it is now.

On a pass it adds the tree's verified evidence to the channel trees.

**script** (script) writes `gate-script.md`. It refuses to run if the ledger or tree changed since the facts gate passed. It fails if:

- a beat whose narration or on-screen text holds a figure names no fact id. A figure is any digit, `%`, or a quantity word: hundred, thousand, million, billion, trillion, percent, per cent, half, double, triple, twice, dozen, eleven to nineteen, twenty to ninety, twofold and the like. One to ten are not counted. Names listed in the ledger's `names` are taken out first;
- a beat names a fact id that is not in the verified ledger;
- a beat holds an advice phrase: "you should buy", "buy the stock", "price target", "time to buy", "load up", "to the moon", "guaranteed returns", "can't lose", "before it's too late", "the stock will double", and the rest of the list in `video.py`;
- none of the first three beats of the first chapter cites a fact marked `hook`;
- there are not 4–8 chapters; a chapter is outside 60–150 seconds, or the video outside 8–15 minutes, estimated at 155 words a minute;
- a chapter's beat table has no facts column.

**draw** (draw) and **voice** (voice) write `round-<N>/gate.md`, `gate.log`, and `<chapter>-sheet.jpg` per chapter. In voice it first refuses while any chapter is on the scratch voice. For every chapter the art director has not accepted as it is now (its `film.html`, `timeline.js`, and the engine's `templates/holo.js` and `props/holo/`), it runs `node scripts/render.mjs film.html --verify` and `--sheet 1` in the engine. It fails if a film is missing, the purity check fails or the page throws, or the sheet is not made. A pass lists the chapters for the art director. A fail starts the next round. It refuses to run twice in one round, and refuses if the engine's `render.mjs` is not there. Run it in the background; it renders.

**package** (package) writes `gate-package.md`. It fails unless:

- the chapters and ledger are as Levi approved them;
- the source URL of every fact id the script cites is in `<video folder>/package/description.txt`;
- the description has a line starting `Disclosure:`, says "not financial advice", holds no advice phrase, and has three or more chapter timestamps, the first at 0:00;
- `<video folder>/package/thumbnail.png` is a 1280×720 PNG.

## Which voice a chapter is on

The script reads `<chapter>/voice/beats.json`. A `scratch` true/false, a `source` (`audio`/`take` or `tts`/`say`/`grok`), or an `audio` / `tts` key decides it. Without one it reads what today's `voice.mjs` leaves: `voice/vo16.wav` newer than every beat clip means a take; beat clips (`bNN.aiff`, `bNN.mp3`) otherwise mean the scratch voice. If neither tells, the voice gate refuses and says so.

## See where a ticket is

```bash
python3 <line>/video.py status <id>
python3 <line>/video.py list
```

`status` prints the stage, state and round; the video folder; Levi's approvals; each gate's last result; each chapter's art state (accepted, rejected, waiting, moved, new); the last update; then every `.md` file in the ticket folder with its verdict line and summary.

## The ticket folder

| File | Written by | What |
| --- | --- | --- |
| `ticket.json` | the script | The ticket's state |
| `request.md` | the script, at `new` | The request in Levi's words |
| `levi.md` | the script, at `levi` | His answers, approvals and take paths, in his words |
| `brief.md` | the script, at `brief` | The one-page idea |
| `scout-<topic>.md` | scout | What happened, with dates and links |
| `facts.json`, `tree.json`, `research.md` | researcher | The ledger, this video's tech tree, what the evidence says |
| `factcheck.json`, `factcheck.md` | fact-checker | A verdict per fact and per node status |
| `gate-facts.md`, `gate-script.md`, `gate-package.md` | the script | Gate results |
| `outline.md` | director | Chapters, props, the video folder |
| `script-review.md` | script reviewer | The verdict and findings |
| `props-<family>.md` | prop builder | What it built |
| `round-<N>/compose-<chapter>.md` | compositor | What it composed |
| `round-<N>/gate.md`, `gate.log`, `<chapter>-sheet.jpg` | the script | The picture gate |
| `round-<N>/art-<chapter>.md` | art director | Accept or reject, with frames and rules |
| `sound-<chapter>.md` | the sound builder | The chapter's score |
| `package.md` | packager | Titles, thumbnail text, where the files are |

## The channel trees

`trees/<company>.json` under the factory home. Per node: name, kind, owners, current status, the date it has held since, every piece of evidence (fact, claim, as-of date, source, ticket), and the history of status changes (date, from, to, facts, ticket). Edges are kept in the file of the company that owns the node they unlock. The `facts` gate writes them; nobody edits them by hand.

## Tests

From the `line` folder:

```bash
python3 -m unittest test_video
```
