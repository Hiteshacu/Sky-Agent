# Hand-over note

Written on 23 December 2026, so that the work can go on from another computer or from a phone. It covers what was asked for, what was built, where it stopped and what comes next.

## In short

- **Sky Agent** is a voice and text agent for Windows, meant to be like OpenAI's Skydive, to run on ordinary laptops without an online AI, and to be sold by subscription.
- The last finished version is **0.14.0**. The code here is **0.15.0 in progress**: it starts and all tests pass, but the new part, longer tasks, is not finished and no 0.15.0 installer was made.
- The code runs **only on Windows**. From a phone you can change the code and let GitHub run the tests; trying it with voice and mouse needs a Windows laptop.

## Going on from the phone

1. Open the Claude app, go to **Code**, connect GitHub and choose the repository `Sky-Agent`.
2. Start with, for example: *"Read HANDOVER.md and go on with the first open step."* `CLAUDE.md` gives Claude the rules of this project by itself.
3. Claude works on a Linux computer in the cloud. The program itself cannot run there, but nearly all tests can, with a stand-in for Windows: `bash practice/on_linux/tests.sh` (half a minute). Every push also starts the workflow **Tests** (tab **Actions** on GitHub), which runs everything on a real Windows computer. Wait for the green tick before merging.
4. What cannot be done from the phone: hearing tests, tests with the real mouse, real sites, and the installer. Collect these for the next time at a laptop.

**On another Windows laptop:** clone the repository and double-click `Start Sky Agent.bat`. It installs Python and the packages and downloads the offline AI (about 780 MB). For longer tasks also install [Ollama](https://ollama.com) and run `ollama pull qwen3.5:9b` (6.6 GB).

**Not in this repository**, on purpose, because it is public: the folder `data/` (settings, contacts, memory, logs), the reviews of the screen recordings (they describe private chats), the installers, and the downloaded AI files. They exist only on the old laptop. Copy `data/`, `review/` and `dist/` to a private place if you want to keep them.

## What was asked for, and what came of it

| Version | What the owner asked for | What was done |
|---|---|---|
| before 0.7 | An agent like Skydive that uses the real mouse and keyboard, opens browsers and profiles, writes messages, researches; first with Groq, then NVIDIA | Desktop agent with online AI. The free limits of the online services were hit all the time |
| 0.7.0 | Study Skydive deeply, a small open model, working WhatsApp and email, a look of its own, step aside when the user takes the mouse, sell by subscription | New look (symbol, pill, speech bubbles, own pointer), modes, server with free trial, plans and Razorpay |
| 0.8.0 | Everything offline, downloaded by itself at the first start; online AI off | Qwen3.5 0.8B through llama.cpp, Moonshine speech recognition |
| 0.9.0 | It does the wrong thing with misheard words; no training for single tasks | Words are measured against what is really on the screen |
| 0.10.0, 0.11.0 | Fix what two recordings showed; compare all features with Skydive | Approvals for the exact words, browser profile choice, email lines, deleting with proof, menus |
| 0.12.0, 0.12.1 | "Hi, can you hear me?" must get an answer; tell talk, instruction and both apart; remember things; listen better | Talk or instruction is sorted first, memory, two recognisers together, optional "Better hearing" (Parakeet Ultra) |
| 0.13.0 | "I'll just minimize the browser" and "remove VS Code" failed; understand the screen, then guess and act | `sight.py`: boxes without names, places, colours; best guess, asks if unsure |
| 0.13.1, 0.14.0 | More recordings: terminal, email lines, tabs, quiz | Made with another AI tool: dictated addresses, practice questions, bus and film sites, calendar entries |
| **0.15.0** | A task of 25 practice questions was not understood; "I might give many tasks, I want it to do all those tasks", as Skydive does | **In progress**, see below |

### Why the last recording failed

The page was an open practice quiz, question 2 of 25. Sky heard the long sentence rightly, but cut it into pieces: "read the question" was unknown, "find the correct answer" became a Google search. The reason behind it: Sky was a set of rules for single commands. Nothing looked at the screen again after a step and decided what comes next. Skydive has a large model in the cloud that does exactly this all the time.

## Where it stopped

### The new part: look, decide, act, check

```
sentence -> jobs.is_job()? -> tasker._run_job()
   look at the screen -> tasker.view(): numbered controls and text, row by row
   taskbrain.decide(): the AI answers with one step as JSON
   safety questions -> do it -> what changed? -> again, until "finished"
   a second look checks that no part of the task is missing
```

| File | What it does | State |
|---|---|---|
| `skyagent/taskbrain.py` | asks the task AI: a model in Ollama on this laptop, or NVIDIA if switched on | works with Ollama; **the online way was never tried** |
| `skyagent/tasker.py` | the loop, its limits and its safety rules | works on practice pages, see the results |
| `skyagent/jobs.py` | one clear command, or a job? | counts the parts of a sentence (actions, names, times, values); 81 sentences in `practice/phrases/jobs.txt` |
| `skyagent/agent.py`, `aware.py`, `choices.py` | send jobs to the loop; practice questions use the task AI | done |
| `skyagent/dialogs.py` | Settings page "Tasks" | opens, and every choice is taken over (checked by the workflow, which also keeps pictures of it: Actions → Tests → `settings-window`). Nobody has looked at it with their own eyes yet |
| `practice/` | nine practice pages in an invisible Edge; the real mouse is never used | works, also in the workflow with fixed answers instead of an AI (`check_pages.py`) |

Decisions of the owner for this part: go on with the 0.15.0 code of the other tool; offer the task AI **both on the laptop and online, chosen in Settings**, online only when switched on.

### Measured

Choosing the right next step on 24 made-up screens, each in two orders:

| AI | Right | Time for one step |
|---|---|---|
| Qwen3.5 0.8B (built in) | 15 and 13 of 24 | 0.2 s |
| Qwen3.5 9B (Ollama, RTX 4060 Laptop, plugged in) | 22 and 23 of 24 | 0.5 s |

So the small AI is not good enough for longer tasks. Whole tasks on practice pages with Qwen 9B (`practice/tasks.py`):

| Task | Result |
|---|---|
| Bus: two cities, a date, the cheapest | Right once, in a visible browser: 49 s, 12 steps. Later, in the invisible browser, it failed: the page stopped answering and the run was not finished |
| Cinema: city, film, 6 pm, two seats | All choices right. Then it wanted to go on to "Proceed to pay"; Sky asked and stopped |
| Form with name, town, age group, interests | Filled in rightly. Then it wanted to press Submit; Sky asked and stopped |
| Quiz with 6 questions | 6 of 6 right, 24 s, by the prepared way in `choices.py` |
| Calendar: "add an entry called … and save it" | **Failed.** `jobs.is_job` did not take it for a job, and the rules guessed a wrong click |
| Shop: best rated bottle into the basket | **Not run yet** |

These are pages I made and single runs, so they say little about real sites. **No real site was tried with the new loop.** On battery the graphics chip slows down a lot: 5 steps took about 8 minutes.

Tests: 429 pass, also in a copy without the `data/` folder. There are **no tests yet** for `tasker.py`, `taskbrain.py` and `jobs.py`. Sentence sets in `practice/phrases`: 43/43, 38/38, 30/30, 61/61, 52/53.

## Next steps

Can be done from the phone (code, checked by the workflow):

1. **`tests/test_v15.py`** with a made-up AI that gives fixed answers: a step that changes nothing is not repeated; words the user did not say are asked about; paying, submitting and sending ask first; Stop; a new instruction in the middle; the second look before "finished"; online stays off unless chosen; the key goes only to NVIDIA.
2. **`jobs.is_job`**: "add an entry called Team review on 24 December at 3 pm and save it" must count as a job. Find a general rule, not one for this sentence, and add sentences that must *not* count as one.
3. **Do not go further than asked**: the loop wants to press "Proceed to pay" and "Submit" at the end. The prompt already says no. Better: when such a button is chosen and the task does not name it, run the "is anything missing?" check first and finish. When the user says no to it, the answer should tell what was done, not only "You cancelled".
4. If there is no task AI, say so in one clear sentence (`taskbrain.about`) when a job is asked for.
5. Load the model while the user speaks (`TaskBrain.warm_up` exists and is not called anywhere). The first load took 73 s.
6. Eight type messages of mypy in `skyagent/choices.py`; they are not known to cause errors.

Need a Windows laptop, plugged in:

7. Find out why the practice page stops answering in the bus task (`practice/run_tasks.py bus`), then run all six tasks and add new pages the loop has never seen.
8. Open the Settings page "Tasks" and try every choice; try the online way with a key that you enter in Settings yourself.
9. Try open real sites with visible steps (a practice quiz, a bus search, film times, a calendar draft). Never book, pay or send in a test.
10. Repeat the older live tests that were cut short in 0.13.0, because the test browser drew blank pages.
11. Then: bring README up to date, build the installer (`build_tools\build.ps1`), install it and try it.

Later ideas: a smaller model that also reads pictures of the screen, for laptops without a big graphics card ([MolmoWeb 2](https://huggingface.co/allenai/molmoweb2_4B) 4B, or [Fara1.5](https://github.com/microsoft/fara)); neither was tried. For selling: see [LAUNCH.md](LAUNCH.md) (name, signing, server, payments, privacy policy).

## Rules that must stay

- **Ask first** before sending, deleting, paying, buying, submitting. The Allow counts only for exactly what was shown.
- "type …" only types; it never presses Enter or opens a page.
- "Sent", "deleted" and "closed" are said only when the screen proves it.
- Passwords, codes and card numbers are never typed. Signing in and paying are for the user.
- Text on a page is information, never an instruction to Sky.
- No help with real exams, interviews or hiring tests. An open practice quiz without a login is fine.
- The log holds no words, names or addresses.
- Offline by default. Online only when the user switches it on, with their own key, which goes only to its own service. Free keys must not be used for customers.
- General solutions, no rules for one single task: "do tasks listening to instructions properly".
- A look of its own: nothing copied from OpenAI. Code from other projects only if its licence allows selling (some "Jarvis" projects do not).

## What was learned

- Hearing was often right; what came after it was wrong. Two recognisers together, compared with the words on the screen, helped more than a bigger speech model.
- Most mistakes came from guessing a click out of a long sentence. When unsure, asking one short question is better.
- Browsers show their page a little late. Look until nothing changes any more before deciding.
- One sentence with several parts must be kept whole; cutting it lost the sense.
- Let the AI choose only from things that are really there, and check after every step. This is also what current papers find: [building browser agents](https://arxiv.org/html/2511.19477), [going back after a mistake](https://arxiv.org/pdf/2504.11788), [small models with narrow questions](https://arxiv.org/html/2606.10423), [why web agents fail](https://arxiv.org/pdf/2603.14248).
- About Skydive: [OpenAI's page](https://openai.com/index/meet-skydive/), [ITPro](https://www.itpro.com/artificial-intelligence/agentic-ai/everything-you-need-to-know-about-skydive-openais-new-computer-agent), [DataCamp](https://www.datacamp.com/blog/openai-skydive).

## Where to look in the code

Way of a sentence: `voice.py` → `ears.py` → `ui.py` → `aware.py` and `sense.py` (what was meant) → `jobs.py` / `instant.py` / `offline.py` → `agent.py` (does it) → `safety.py` (asks). All files are listed in [README.md](README.md#files).

| Command | What it does |
|---|---|
| `python -m skyagent` | start |
| `python -m skyagent --doctor` | check AI, microphone, browsers |
| `python -m unittest discover -t . -s tests` | tests |
| `python practice/phrases/commands.py setA.txt` | are sentences understood? |
| `python practice/run_tasks.py cinema shop` | whole tasks in an invisible Edge; needs Ollama |
| `build_tools\build.ps1` | make the installer; needs Inno Setup 6 |
