# Research: agents that use a computer, and AI that designs objects

Read in December 2026 for "design the back cover of this phone" and for drawing with the cursor. Mostly the summary and the results of each paper were read, not every page. The numbers are the authors' own; none was measured again here. "In Sky" says what came of it.

## In one minute

1. **Do not let the AI click through a CAD program.** The best agent did 17.5 % of 200 FreeCAD tasks that way, an expert 87 % (CADWorld). Sky's AI writes a short plan, and a program builds it.
2. **Do not let it write Blender code either.** Open models fail to write code that runs in more than 75 % of the geometry tasks (BlenderGym), and new Blender versions break old code (3DCodeBench). In Sky the AI writes no code at all.
3. **Named sizes, looked up, not guessed.** Plans with named sizes and a look into the real specification helped most (CRAFT). In Sky a size from the web counts only if the page really says it.
4. **A measuring program has to judge, not the AI.** Accepting every "improvement" of the AI made results worse, 0.546 → 0.501 (VISTA-CAD). Sky takes a change only if fewer faults are measured afterwards.
5. **Loose parts are the most common fault** (3DCodeBench). Sky measures that on the solid.
6. **Commands beat clicks where there are any** (CUA-Universe: 57 % fewer steps). Sky uses the program's own way first, then the screen.
7. **Agents say "done" too early** (critic with a memory, Latent Failure). Sky looks before it says so.

## AI that designs objects

| Paper | What it found | In Sky |
|---|---|---|
| [CADWorld](https://arxiv.org/abs/2609.16251) | 200 FreeCAD tasks by mouse: best agent 17.5 %, expert 87 % | a plan, no clicking |
| [3DCodeBench](https://arxiv.org/abs/2606.01057) | parts that do not touch are the main fault; Blender 5 broke old code | loose parts are measured; one tested Blender script |
| [CRAFT](https://arxiv.org/html/2611.00076) | a plan with named sizes; looking up the specification helped most | `design.py`: values and formulas |
| [VISTA-CAD](https://arxiv.org/abs/2612.02631v1) | a fixed judge has to decide which edit is kept | a change counts only with fewer faults |
| [ReliCAD](https://arxiv.org/html/2609.22325), [ProCAD](https://arxiv.org/html/2602.03045v1) | find what is missing and ask; invalid results 4.8 % → 0.9 % | asks which device; tells which sizes it chose itself |
| [IterCAD](https://arxiv.org/pdf/2606.13368), [CADDesigner](https://arxiv.org/html/2508.01031) | design, look, correct, again | up to 6 corrections with measured faults |
| [From Idea to CAD](https://arxiv.org/html/2503.04417v1), [ArtiCAD](https://arxiv.org/html/2604.10992v1), [ToolCAD](https://arxiv.org/html/2604.07960v2) | several roles or tools for one design | first what it needs, then sizes, then shape |
| [Text2CAD-Bench](https://arxiv.org/html/2605.18430v1), [Text-to-CadQuery](https://arxiv.org/html/2505.06507), [P3D-Bench](https://arxiv.org/pdf/2606.11152), [CADAgentBench](https://arxiv.org/pdf/2612.06015), [CIT-CAD](https://arxiv.org/pdf/2609.07434), [3DHarnessBench](https://arxiv.org/html/2609.06535v2) | how to test it: does it build, are size and shape right | `practice/design_things.py` judges the finished files, not the plan |
| [BlenderGym](https://arxiv.org/html/2504.01786), [BlenderLLM](https://github.com/FreedomIntelligence/BlenderLLM), [SceneCraft](https://arxiv.org/pdf/2403.01248), [3DCodeFactory](https://arxiv.org/pdf/2611.28783), [ShapeCraft](https://arxiv.org/pdf/2510.17603), [survey](https://arxiv.org/pdf/2612.17181) | AI that writes Blender code; weak with small open models | not used, see 2. |

## Agents that use the screen

| Paper | What it found | In Sky |
|---|---|---|
| [CUA-Universe](https://arxiv.org/html/2609.05374v1), [CUA-Master](https://arxiv.org/abs/2611.03126), [Hybrid Computer Use](https://arxiv.org/pdf/2610.41432), [UltraCUA](https://arxiv.org/pdf/2510.17790) | commands and clicks together: 43 to 57 % fewer steps | own ways first (`agent.own_way`), screen second |
| [HybridCUA](https://arxiv.org/abs/2609.38008v1) | giving a small model more tools without training made it worse, by 2.5 to 11.5 points | the program chooses the way, the small model gets few choices |
| [OSWorld 2.0](https://arxiv.org/html/2606.29537), [MCPWorld](https://arxiv.org/pdf/2506.07672), [EngiWorld](https://arxiv.org/html/2609.37686) | long real tasks still mostly fail | long tasks are cut into checked pieces |
| [VeriCUA](https://arxiv.org/pdf/2610.40578), [critic with a memory](https://arxiv.org/pdf/2606.11078), [Latent Failure](https://arxiv.org/pdf/2610.27645), [Lost in Recovery](https://arxiv.org/pdf/2610.27954) | agents stop too early or lose themselves while repairing | a second look at the end; repairs touch only what is wrong |
| [OpenGCUA](https://arxiv.org/html/2610.22200v1), [Qwen-UI-Agent](https://arxiv.org/pdf/2607.28227), surveys [1](https://arxiv.org/pdf/2609.02309), [2](https://arxiv.org/html/2412.13501v2) | how such models are built and trained | nothing yet; possible next models |

## Moving the cursor and drawing

| Paper | What it found | In Sky |
|---|---|---|
| [GUI-Cursor](https://arxiv.org/html/2509.21552v2), [GUI-Spotlight](https://arxiv.org/pdf/2510.04039), [BAMI](https://arxiv.org/pdf/2605.06664), [GroundAnything](https://arxiv.org/pdf/2609.39600), [ScreenSpot-Pro](https://gui-agent.github.io/grounding-leaderboard/) | hitting small buttons from a picture is hard; look closer, move, look again | places come from Windows itself (UI Automation), exact to the pixel; pictures only where that fails |
| [PSBench](https://lacuna.tiptreesystems.com/work/psbench-editing-image-via-gui-agents-in-photoshop/wrk_07745f0ac0142ef56ef7e83bc45b44be) | in Photoshop, 67 % of the errors: the right button was not found | pencil, fill and colours are found by name |
| [SketchAgent](https://arxiv.org/html/2411.17673v1) | a language model can draw on a grid with numbers, in strokes that are made smooth | `sketch.py`: grid of 100, smooth curves |
| [One Part at a Time](https://arxiv.org/html/2603.19500v2), [GenClaw](https://arxiv.org/html/2605.30248.pdf) | draw part by part, look in between | after each stroke it looks whether ink is there |

## Tasks the AI does not know

Read on 24 December 2026, these from the full texts. It is the base of `knowhow.py`.

| Paper | What it found | In Sky |
|---|---|---|
| [TutorialGUI](https://arxiv.org/html/2611.41263v1) | written tutorials turned into checked steps: +20.6 points on average in six science programs. Steps that were only read and never tried made three programs WORSE than no help | a way is kept and repeated only after it worked and the result was checked |
| [Tutorials or a world model](https://arxiv.org/html/2611.04073) | a tutorial adds 3 to 12 % on office tasks and 15 to 21 % on science programs; guessing what will happen adds almost nothing on top | looks it up instead of guessing |
| [R-WoM](https://arxiv.org/html/2510.11892) | an AI knows the next screen well, but plans the whole way badly; pages help up to 23 % | the page's steps stand in front of the AI at every step |
| [GUIDE](https://arxiv.org/html/2603.26266) | how-to videos help with unknown programs | not done, only text |
| [Reuse, Rewrite or Reject](https://arxiv.org/html/2610.31712) | a remembered way with places for the values, checked before and after each step: about 80 % less AI work, 1.2 to 1.9 times as fast | the same: {1}, {2} for what the user filled in, and a look before each press |
| [EchoPath](https://arxiv.org/html/2609.16635) | only checked ways are replayed: over 90 % less AI work, about 60 % less time | the same |
| [Subgoal memory graph](https://arxiv.org/html/2610.31307) | a graph of screens and steps with successes and failures: +11 % for a small model | ways share their steps in the graph; a way that fails is forgotten |
| [DeltaReplay](https://arxiv.org/html/2610.11707) | memory that does not fit misleads the AI | nothing is replayed unless the task is the same but for its values |
| [CUA-Skill](https://arxiv.org/html/2601.21123), [OSExpert](https://arxiv.org/html/2603.07978) | libraries of skills for programs: 57.5 % on WindowsAgentArena; learning by exploring: about +20 % | Sky's skills come from its own work; it does not explore programs by itself |

## Mistakes in long tasks

| Paper | What it found | In Sky |
|---|---|---|
| [Latent Failure](https://arxiv.org/html/2610.27645) | six agents noticed at most 44 % of the mistakes they were already in, and finished at most 25.5 % of those tasks | what one should see after a step is looked for at once, and told to the AI if it is missing |
| [Lost in Recovery](https://arxiv.org/html/2610.27954) | even the best agents rarely find back to the state before a mistake; the best open model under 1 % | the last step is mended while it is the last step; memory drops wrong turns |
| [Hidden failures](https://arxiv.org/html/2609.17930) | 2,518 runs: an agent recovers in 30.5 % after its first mistake; some "solved" runs had deleted data | deleting always asks first |
| [AgentRewind](https://arxiv.org/html/2608.14380) | saved points to go back to help | not done: Windows programs have no common undo |
| [openJiuwen](https://arxiv.org/html/2611.36988) | 93.5 % on OSWorld-Verified. Without repeating the task at the end of the question: −5.5 points on tasks over several programs | task, checklist and way are told again at every step |
| [CARE](https://arxiv.org/html/2610.30587) | a small AI works, a strong one takes over when it goes wrong: +6 to 18 points | not done: Sky never replaces the model that the user chose |
| [OSWorld 2.0](https://arxiv.org/html/2606.29537v1) | the best agents finish about a fifth of its tasks. Main reasons: loses track, waits wrongly, does not know the program, does not check | see above; long tasks stay the weakest point of all of these tools |
| [Tampering attacks](https://arxiv.org/html/2611.07640) | the dangerous page is not the one that shouts orders, but the one that states a false rule | pages that give orders to an AI are dropped, advice that weakens the computer too. A quiet false rule can still get through |

## NOCA by NVIDIA

Read: its [code](https://github.com/NVIDIA/NOCA) (planner, executor, repair of answers, ledger, instructions) and its [paper](https://arxiv.org/abs/2612.29645). Free (Apache 2.0), version 0.0.1 of 16 December 2026, a tool for researchers: started from a terminal, needs an API key, works in a virtual machine. No voice. Only ideas were taken, no code.

**How good is it?** By its own paper, always with a strong paid model: OSWorld 1.0 88.1 %, OSWorld 2.1 44.4 % whole and 83.0 % in part, WebArena 76.4 %, MyPCBench 63.6 % (with GPT 60.3 %; OpenAI's own agent there 55.4 %), WeaveBench 42.1 %. Sky was never run on these, so there is no fair number to put beside them. Sky's own practice tasks are easier and made by us.

**Where it still fails, by its paper:** the task was misread or the answer had the wrong form; the wrong value or thing was chosen; the steps ran out; it stopped although its own check found something missing; its last answers were too long. It also says that a proof is only checked for being there, not for being right.

| | NOCA | Sky before | Sky now |
|---|---|---|---|
| What it works on | a virtual machine, by pictures | your own Windows, by the names of the controls | the same, and a picture where a window has no names |
| Long tasks | a written plan; each part has a result and what proves it | one step after the other | a plan of up to 7 stages: result, "reached when", facts to hand on. A stage whose facts were not noted is not left |
| A way that fails | plans anew | looked up how others do it | the same, else a new plan that has to be another one |
| An answer in a wrong form | mended by code, for each model | asked once more, without a reason | mended by code; else the AI is told exactly what is wrong; the service itself is held to the form |
| "Done" | a proof for each requirement | the same | the same |
| Clicking in a picture | on the picture | not possible | things in it get numbers; a click only if the place still looks the same |
| Lists | the AI opens every row | the AI, then the program | the program learns the way back from the first row and opens the others itself |
| Small free model on the laptop | not meant for it | yes | yes, with the shorter instructions it was measured with |
| Voice, asking before sending, writing at a cursor, objects, following up | no voice, asks | yes | yes |
| Several machines at once | yes | no | no |
| KiCad, Overleaf, SolveSpace, photos | examples | not tried | not tried |

**Read once more on 25 December** (version 0.0.2, its newest state of 23 December, commit 0807956). New for Sky:

| In NOCA | In Sky |
|---|---|
| Its own settings for Nemotron 3.5 Super VL: places on a grid from 0 to 1000, one action at a time, a strict form for plans, answers mended by code | the same four already; nothing to change |
| The last check compares with "the original request's literal wording, not the plan's interpretation" | was there (`_MORE_CHECK`) |
| "An earlier observation cannot establish a final-state requirement if later actions invalidated it" | was there, and since today a program checks it too (`proof.still_so`, `changed_after_saving`) |
| "A conclusion is a claim to assess against its evidence" | the same. NOCA checks that a proof was named; Sky's program also looks whether it can be true |


**Read again on 27 December (version 0.0.2, commit 0807956), only for how it clicks.** `controllers/computer_controller/services/coordinator.py` does each action in stages: *preflight* (is the target still there, does the point belong to its window - `WindowFromPoint` -, else "occluded"), *dispatch*, *return*, *capture*. A "repaint watch" is armed just before the last input and ends the waiting as soon as the screen is really painted again; that part exists for Linux only (X11 DAMAGE), not for Windows. Its results keep "sent" and "seen to work" apart. Taken over as ideas in our own code (`skyagent/touch.py`), for Windows: the look under the point, the watch (by comparing pictures of the window), and the plain word when nothing changed. Not taken: the virtual machine, the coordinates as the first way (Sky goes by the names Windows gives).

Others say the same: [VeriGUI, "Don't Act Blindly"](https://arxiv.org/abs/2604.05477) checks each action against what it should have done, because agents that do not look repeat failed clicks for ever; [VLAA-GUI](https://arxiv.org/pdf/2604.21375) changes the way of clicking after "no change". A change on the screen is a hint and no proof that the task is done: Sky says only when there was NO change, and proves tasks as before.

**One word is hard to hear.** A recogniser of whole sentences lives from the words around ([paper on single words](https://arxiv.org/pdf/2601.20890)). Special models for a few fixed words answer sooner ([Microsoft](https://learn.microsoft.com/en-gb/azure/ai-services/speech-service/keyword-recognition-overview)), but would be a third model on the laptop. Sky instead compares the sound of what was written with its very short orders.

## What makes instructions for an AI good

| Found | Where | What Sky does with it |
|---|---|---|
| Say what "done" looks like before the work, and check it on the screen before finishing | [VLAA-GUI](https://arxiv.org/html/2604.21375v2), [StructAgent](https://www.alphaxiv.org/abs/2607.11388) | "reached when" in each stage; a second look with a proof for each instruction |
| After each step, look whether it brought what it should | [Anthropic's guide](https://claude.com/resources/articles/best-practices-for-computer-and-browser-use-with-claude) | every "seen" begins with what the last step really brought |
| Fixed answer forms belong into the switch of the service, not only into words | [OpenAI's guide](https://developers.openai.com/api/docs/guides/latest-model/gpt-5.5) | `response_format` or `output_config.format`; a model that refuses it gets the form in words |
| A form costs thinking; let it think first | [The Format Tax](https://arxiv.org/pdf/2604.03616) | "seen" comes first in the form, the action after it; hard questions may be thought about freely first |
| Words before the picture, about 1280 dots wide, no grid drawn over it | [Anthropic](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool) | the same; places from 0 to 1000, so the size does not matter |
| Goals still open, traps and what counts as success, handed on in long tasks | [Skill-guided continuation](https://arxiv.org/html/2606.18890) | the plan and up to 30 notes go with every step |
| One good run proves little | [reliability of such agents](https://arxiv.org/pdf/2604.17849v1) | open: most tasks here ran once in each version |

## Does an agent know whether it is done?

- [Overclaiming, September 2026](https://arxiv.org/abs/2609.20812): twelve models were asked to read all files. In 67.9 % of the runs they did not, and in 80.4 % of these the answer hid it or said the opposite. More reading did not make the answers more honest. So the words of an AI about its own work are no proof.
- [VeriCUA, October 2026](https://arxiv.org/abs/2610.40578): a checker that goes and looks for proof, and may say "not decided", beats one that only reads what is there.
- [Two small watchers, April 2026](https://arxiv.org/abs/2604.27151): a strong model is only asked when the work is stuck or a part is done. Up to 45.8 % less waiting with about the same success.

**Measured here** (`practice/check_checks.py`, 16 right endings and 16 false ones of made-up tasks, Nemotron 3.5 Super VL, 25 December):

| How the last look is done | Right | False "done" let through | Middle time |
|---|---|---|---|
| AI, thinks first (before) | 30 of 32 | 2 | 17.5 s |
| AI, answers at once (4 rounds) | 30, 30, 30, 29 of 32 | 2, 2, 2, 3 | 2.0 s |
| AI, has to write down "asked" and "found" first (3 rounds) | 30, 29, 29 of 32 | 2, 3, 2 | 3.0 s |
| **AI at once, and the program looks for itself (now)** | **32 of 32** | **0** | **2.1 s** |

The same by the free Qwen3.5 9B on a PC without a graphics card (`ab750d2`): 31 of 32, one false "done" (₹465 called the cheapest beside ₹310), middle time 67 s. Since then the program compares the prices itself (`proof.cheaper_there`); Qwen has not been measured again with it.

Thinking longer did not help; the program's own look did. The three new rules were written after seeing which endings slipped through, so these 32 are no independent proof for them: new false endings belong into `practice/checks.json`.

## Who is quick, and why: Skydive, Freefall, NOCA, Sky

Looked at on 27 December, after films of Sky and Skydive with the same practice quiz.

**Read:** the code of [Freefall](https://github.com/walidboulanouar/freefall) (MIT, commit f5e19ab: `brain/loop.py`, `brain/prompt.py`, `brain/settle.py`, `BENCHMARKS.md`) and of [NOCA](https://github.com/NVIDIA/NOCA) (Apache 2.0, commit 0807956). Ideas only, no code. **Not read:** Skydive itself; it is closed, there is no paper, and the pages of OpenAI cannot be opened from here. What is said about it comes from summaries of [OpenAI's page](https://openai.com/index/meet-skydive/), [VentureBeat](https://venturebeat.com/orchestration/openai-unveils-skydive-a-persistent-audio-visual-agent-that-controls-your-entire-computer-by-voice-in-near-realtime), [an attempt to explain it](https://dev.to/its-tahir/openai-hasnt-published-a-paper-on-skydive-so-i-pieced-together-how-it-works-from-the-livestream-19j2), and from the film.

| | Skydive | Freefall | NOCA | Sky |
|---|---|---|---|---|
| Sees | the screen as a running film | a picture when something changed | pictures of a virtual machine | the names and places Windows gives; a picture where there are none |
| Hears and thinks | one model for voice and screen | speech to text, then any model | text only | speech to text on the PC, then rules, then a model |
| First step after the last word | while the user still speaks | 0.9 s for "scroll", about 2.1 s for a search (its own simulation, 1.2 s of it a pretended model) | not made for that | 0.3 to 1.3 s for a plain order on real Windows, plus the hearing (middle 0.6 s) |
| Several steps for one question to the AI | not known | up to 6 lines, each one done as soon as it is written | one after the other; with Nemotron one for each question | the step and up to 4 more, each checked on the screen first |
| Waits after a step | not known | asks "still changing?" on every new picture | "repaint watch", Linux only | until the page stands still, no fixed pause |
| Plain orders without a model | not known | find, back, reload, new tab, undo, scroll | none | many ways to say things (clicks, keys, scrolling, tabs, windows, video, quiz) |
| Line to the service | always open | opened when the session starts (first step of a search 2.45 -> 0.92 s in its simulation, through one of its services) | n/a | kept open and made while the user speaks, since today |
| Its own tests with real models | 2 minutes for a task instead of 11 (OpenAI's word) | 26 of 30 small tasks with its two best models, 3.4 and 3.8 s in the middle | OSWorld 88.1 %, minutes for a task | see HANDOVER; no fair common test exists |
| Runs on | Mac, paid | Mac; Windows as a preview | a virtual machine | Windows |

**What Sky took over, in its own way:** the open line (`wire.py`), beginning while the user speaks (`Quiz.begin_ahead`), "I see the quiz" before the sentence is over, orders by hand while a long task runs (`Together._by_hand`), no fixed pauses in a quiz.
**What Sky does otherwise, and why:** Freefall and NOCA send a picture, wait, get one screen's worth of steps, and scroll to see more. Windows tells Sky the whole page, with what is scrolled away, in 0.02 to 0.07 s on the practice quiz. So a quiz costs one question of about 470 characters for each answer instead of about 4,750, and an AI online can click something far down the page without a turn for scrolling (`tasker.further`).
**What stays better in Skydive:** a model that hears and sees by itself knows what "this one here" is while it is said, and it needs no names from the program: games, drawings and odd programs. Sky needs a second AI for that, which takes seconds.

## How Skydive did in the same kind of work

People show [a wolf in Blender in 3 min 22 s](https://www.mindstudio.ai/blog/skydive-creative-use-cases). Others report [mixed results, and half of a week's Pro limit used in 90 minutes](https://x.com/Stefan_3D_AI/status/2132965291277873291), or [silly errors and a second round for a cabin](https://damex.digital/blog/openai-skydive-review/). Two leading models [failed at 3D prints in opposite ways](https://www.xda-developers.com/asked-claude-gpt-design-3d-prints-failed-opposite-ways/). The reel with the phone cover itself was not found, so nothing is claimed about it.

Sizes used as a check: [iPhone 18 Pro, 150.0 × 71.9 × 8.75 mm](https://support.apple.com/148590); [rules for phone cases](https://eu.qidi3d.com/blogs/print-lab/tpu-phone-cases) (walls 1.5 to 2.5 mm, 0.2 to 0.5 mm of air).

## A ticket at the nearest cinema, and a post with a picture

| Source | What it says | In Sky |
|---|---|---|
| [How to post from a computer](https://linktr.ee/blog/how-to-post-on-instagram-from-computer), [the same, another guide](https://socialpanda.io/blog/how-to-post-on-instagram/) | Create → Post → Select from computer → Next → Next → caption → Share | the practice page `leafgram` has the same order |
| [Booking on BookMyShow](https://www.thedailyjagran.com/trending/how-to-book-movie-tickets-on-bookmyshow-and-district-both-on-app-and-online-10255039) | city, film, language and format, cinema and time, number of seats, seat map, payment | the practice page `king` |
| [A look into its ticket flow](https://personal-site-3ed.pages.dev/blog/bookmyshow) (one person's blog) | the seat map comes encrypted, so its author clicked by position | not used; Sky works only with what is on the screen, and by a picture if the seats are drawn |
| [Location in Edge](https://learn.microsoft.com/troubleshoot/microsoft-edge/development/edge-geolocation-not-working), [in Chrome from version 144](https://developer.chrome.com/blog/changes-location-permissions-windows) | after the question of the site, Windows may ask a second one; location must be on in Windows | seen on real Windows too; both are pressed only after the user's yes |

## What ordinary people want done

Looked up on 25 December 2026, to choose the new practice pages.

| Source | What it says | In Sky |
|---|---|---|
| [Survey by Howdy](https://www.howdy.com/blog/ai-privacy-concern-statistics) | would let an AI: look up information 55 %, sum up mails 54 %, find deals 41 %, keep schedules 39 %, plan meals 32 %, book restaurants 27 %, order groceries 19 % | pages `summary`, `inbox`, `headphones`, `week`, `recipes`, `table`, `grocery` |
| [Channel V Media](https://channelvmedia.com/blog/state-of-ai-adoption-2026/) | really handed over so far: restaurants 12.1 %, groceries 11 %, smart home 10 % | the same pages; no smart home |
| [Menlo Ventures](https://menlovc.com/wp-content/uploads/2026/09/menlo_ventures_consumer_ai_report-2026.pdf) | half of the people compare prices with it | `headphones`, `shop`, `farms` |
| [Online-Mind2Web](https://arxiv.org/html/2504.01382v4) | 300 tasks on 136 real sites; those with several conditions fail most | `jobs`, `headphones`, `table`: conditions are checked by the program where it can |
| [A test of ChatGPT agent with five everyday tasks](https://www.tomsguide.com/ai/i-tested-chatgpt-agent-on-5-everyday-tasks-heres-what-happened), [NN/g on the same](https://www.nngroup.com/articles/impressions-chatgpt-agent/) | slow, and people want to see and stop what it does | every step is shown, and asked about before anything final |
| [NVIDIA forum on "Too Many Requests"](https://forums.developer.nvidia.com/t/429-too-many-requests-below-the-documented-40-rpm-limit/379374) | refused below the 40 a minute as well | measured here too; see `_keep_pace` and `relay.py` |
| [NVIDIA forum on the trial](https://forums.developer.nvidia.com/t/clarification-on-trial-api-use/334275) | the free key is for testing only | not for customers |

## Going on without a break, with several models

Looked up on 25 December 2026. Ideas only, no code taken over.

| Source | What it says | In Sky |
|---|---|---|
| [LiteLLM on reliability](https://docs.litellm.ai/docs/router/learn/reliability) | a model that refused gets a rest; the time the service names comes first; then the next model | `relay.py`: longer rests for troubles in a row, back to the first model afterwards |
| [Performance drift from model switching](https://arxiv.org/html/2603.03111), [The Handoff Tax](https://www.alphaxiv.org/abs/2608.24358) | another model in the middle of a talk does worse if it inherits the raw talk; it leans on what the one before said | no talk is handed on. Every question holds the task, the instructions, the steps with what the screen showed after each, and the facts. "Finished" is still checked by the program |
| [Handoff Debt](https://arxiv.org/html/2606.02875), [AgentBaton](https://alphaxiv.org/abs/2610.35959) | hand over what was done, what was found and what is open, in writing | older steps and facts are shortened, no longer left out (`tasker._numbered`, `_noted`) |
| [Arize on checkpoints](https://arize.com/glossary/checkpointing-agents/), [Pydantic AI on durable execution](https://pydantic.dev/articles/harness-aws-lambda) | keep the state after every step, outside of the program | `unfinished.py` |
| [Agents need idempotency before checkpoints](https://hackernoon.com/durable-agent-workflows-need-idempotency-before-they-need-checkpoints) | a step that was cut off between doing and noting must be looked at, not done again: else a mail is sent twice | the step is written down before it is done; if it sends, books or deletes, the user is asked |
| [NVIDIA forum on limits](https://forums.developer.nvidia.com/t/request-for-nvidia-build-api-rate-limit-increase-40-200-rpm/382866) | about 40 questions a minute for one key | the pace is kept for each model since 26 December; a second model is asked beside a slow one only while there is room |

## What people do on websites, and how not to be refused

Looked up on 26 December 2026. Ideas only, no code taken over.

| Source | What it says | In Sky |
|---|---|---|
| [YouTube's keys](https://support.google.com/youtube/answer/7631406) | keys for every function of the player | `onpage.py`: the button first, the key where there is none |
| [Voice Access](https://support.google.com/googlebook/answer/18059847?hl=en), [Windows voice access](https://support.microsoft.com/en-US/Accessibility/windows/voice-access/use-voice-to-work-with-windows-and-apps) | what people say to a page: names, numbers, scrolling | the same sentences are understood, and names need not be exact |
| [BrowserArena](https://arxiv.org/html/2510.02418v2) | agents fail at captchas, pop-ups and direct addresses | pop-ups and cookies have their own orders; captchas are for the user |
| [Online-Mind2Web](https://arxiv.org/html/2504.01382v4), [OpenWebRL](https://arxiv.org/pdf/2606.02031) | every fourth failure is a missed condition (price, size, rating), every eighth a missed small control | compared and chosen by the program, over the whole list |
| [Baymard on lists](https://baymard.com/research-articles/current-state-product-list-and-filtering) | sorting, filters, sizes and saving are what shoppers look for | the talk `shop` |
| [Client-side rate limiting](https://arxiv.org/html/2510.04516v3), [token buckets](https://dev.to/mukundakatta/token-bucket-rate-limiting-for-llm-calls-dont-429-your-own-agent-3bn4) | keep your own pace, slow down at a refusal, speed up slowly | `relay.py`, for each model |
| [NVIDIA forum on limits](https://forums.developer.nvidia.com/t/request-for-nvidia-build-api-rate-limit-increase-40-rpm-200-rpm/377433) | about 40 a minute | measured: for each model, 30 to 40 |

## Wishes in other words, and "done" that is not done

Looked up on 26 December 2026, mostly from the summaries. Ideas only, no code taken over.

| Source | What it says | In Sky |
|---|---|---|
| [Talk2Agent](https://arxiv.org/abs/2609.38867) | agents are tested with clean written orders; spoken ones lose names and conditions. What counts is whether the needed information arrives, not each word | sentences by another writer, judged by what happened on the page |
| [AmbiBench](https://arxiv.org/html/2602.11750) | four degrees of clearness; an agent should ask if it is unclear | "I see no way for that here, say it in other words" instead of a guess |
| [Indirect User Requests](https://arxiv.org/pdf/2406.07794), [Korean indirect speech acts](https://arxiv.org/pdf/2502.10995) | people hint more than they order | one small question to the AI: which order is that, here? (`meant.py`) |
| [Abstention in small models](https://aclanthology.org/2026.aacl-long.153.pdf) | small models answer a misleading question instead of saying "that is not there" | "The page does not say that"; the program checks each order of the AI against the sentence |
| [ClawBench](https://arxiv.org/html/2604.08523v2), [When Web Agents Finish but Still Fail](https://arxiv.org/html/2606.20724v2), [AgentProofBench](https://arxiv.org/pdf/2610.34634) | "finished" is often said too early; look at the state of the page | `proof.py` |
| [Silent form rejections](https://dev.to/custodiaadmin/your-agent-thinks-it-submitted-the-form-the-server-rejected-it-silently-2e31) | a form comes back with a small red word, and the agent says "sent" | `proof.still_asks`, `proof.not_chosen` |
| [Stuck detection](https://drewstone.github.io/posts/browser-agent-stuck-detection), [a recovery model](https://dev.to/web4browser/designing-a-recovery-model-for-ai-browser-agents-gg8) | the same step twice without a change is the sign | a sentence never starts itself again; the site's own search before the web |

## Right answers, quickly: two models at once

Read on 27 December, after a film in which a practice quiz was answered slowly and once wrongly.

- [LLMs as a Jury](https://arxiv.org/abs/2607.10139): whether **independently trained** models, each solving a question once, agree tells better which answer is right than asking one model several times, or letting it judge itself.
- [Cross-Model Disagreement](https://arxiv.org/abs/2603.25450): a model's own "I am sure" fails just where it matters, when it is wrong and certain. A second model notices more of that.
- [Probabilistic Consensus](https://arxiv.org/abs/2411.06535): 73 % of the answers right with one model, 94 % of those that two agreed on (78 cases).
- [Conformal Cascade](https://arxiv.org/abs/2607.25018): quick model first, the slow one only for what stays open; one model's confidence is a bad reason to stop.
- **The form of the answer:** reasons first and the letter last costs nothing; the letter first makes small models clearly worse ([a study at AACL 2026](https://aclanthology.org/2026.aacl-long.209.pdf), read in a summary only).

**In Sky** (`choices.vote`, `Provider.solves`): two models of the key answer at the same time without thinking; the same letter is taken, anything else is thought about by one model. For code the answer has a place where the value of every variable is written down step by step. What was measured with it stands in HANDOVER.md, "Right answers with the NVIDIA key".

**Reading code in a picture:** [RapidOCR](https://github.com/RapidAI/RapidOCR) with the models of [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) (both Apache-2.0) was compared with the recognition in Windows on 24 pictures of small programs; numbers in the same part of HANDOVER.md.

## Reading a whole page before clicking

Read on 27 December, after a film in which a choice was clicked before the question was read.

- [Chromium, accessibility overview](https://chromium.googlesource.com/chromium/src/+/main/docs/accessibility/overview.md): what other programs can read of a page is "off by default and enabled automatically on-demand". Measured here in Chrome on Windows: the first look gives nothing, the next one everything. [Native UI Automation](https://developer.chrome.com/blog/windows-uia-support-update) is on by default since Chrome 138.
- [An agent with the same trouble](https://github.com/NousResearch/hermes-agent/pull/92624): only the frame of the window was there, not the page.
- [Clicks that something else catches](https://birdeatsbug.com/blog/elementclickinterceptedexception): tools for testing websites look what lies at the point before they click; bars that stay at the top are the usual cause.
- [Tactile](https://arxiv.org/pdf/2607.14443): the list of controls can be missing, old or full of things that are not in view. (Read in a summary only.)
- No study was found about agents that choose an answer without having read the page to its end.

**In Sky:** `quiz._first_look`, `touch.lies_over`, `quiz._from_under`; numbers in HANDOVER.md, "The whole question first".

## Quick, and like talking with a person

Read on 28 December, after a film in which plain sentences took up to 34 seconds.

- [Voice agents that call tools](https://arxiv.org/pdf/2611.19118): each call of a tool or an AI adds about a second, in every design. What needs no AI must not ask one.
- [When is a sentence over?](https://www.assemblyai.com/blog/turn-detection-endpointing-voice-agent): looking at the words is better than a fixed time of silence. Sky does this already (`ui._early`).
- [Repairing what was misheard](https://arxiv.org/pdf/2501.06129): several readings, their sound and the list of possible commands together. (Read in a summary only.)
- [Indian English](https://arxiv.org/pdf/2307.10587): recognisers make clearly more mistakes with it.
- [Who repairs a misunderstanding](https://arxiv.org/pdf/2403.02421): people have to do most of it themselves. An assistant should say what it heard, and take a new order at any time.
- [Microsoft on errors](https://learn.microsoft.com/en-us/windows/win32/lwef/provide-good-error-recovery): ask only before what is serious; otherwise do it and make it easy to take back.
- [Voice Access in Windows](https://support.microsoft.com/en-gb/accessibility/windows/voice-access/history-of-voice-access-updates): "uh" and "um" are left out, and commands may be said freely.

**In Sky:** `ears.judge`, `aware.agreed`, `meant._plainly_said`, `instant.instead`; numbers in HANDOVER.md, "New on 28 December".

## Any program, at once, and changed in the middle

Read on 28 December, after the owner said: it must be interactive, not trained for some tasks only.

- [MiniSkydive](https://arxiv.org/pdf/2612.35593): act first, check after. One model with the words and the screen, short command lines that are done at once; new speech drops what is still waiting and is looked at with the new screen.
- [DuplexCUA-Bench](https://arxiv.org/pdf/2612.32416): how to test it. Sentences with false starts, a change of the wish, a question in the middle, talk to somebody else, stop. The best system reaches 78.4 %, an ordinary voice model with tools 45.6 %.
- [SayWhen](https://arxiv.org/pdf/2611.31101): before the sentence is over, only what does no harm.
- [Speculative actions](https://arxiv.org/pdf/2510.04371) and [Correct but late](https://arxiv.org/pdf/2607.28399): ask ahead, throw away what does not fit; a right answer that comes late is a wrong one.
- [A quick front and a slow back](https://arxiv.org/pdf/2609.19334): the quick part acts, the slow one takes over long work.
- [ElderBench](https://arxiv.org/pdf/2609.04850): people say what they want to have, not which button.

**In Sky:** `live.py`. What it reaches, and with which test: HANDOVER.md, "New on 29 December".

## Listening like Skydive

Read on 31 December, after the owner said: it is not like Skydive, mainly the listening. The films on YouTube could not be watched from the computer in the cloud (YouTube asks it to sign in); only their titles and descriptions were read, and written reports about the launch film.

- [OpenAI's help page](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows) and [a report on the launch film and the system card](https://dev.to/its-tahir/openai-hasnt-published-a-paper-on-skydive-so-i-pieced-together-how-it-works-from-the-livestream-19j2): the **sound itself** goes into the model, mixed with pictures of the screen and its own thoughts. Nothing writes the words down first. It can start before the sentence is over, takes new orders while it works, tells talk in the room from orders, waits a few seconds before it sends or deletes, and gives way to the user's mouse.
- [Skydive-Neo](https://arxiv.org/abs/2612.36607), an open copy: sound in pieces of 240 ms; first action 463 ms after the last word; 14 of 20 spoken scenarios right (a corrected number, "no, 800", a question in the middle, "coffee's cold, go on", pauses to think). Its reason for no recogniser: written words lose stress, pauses and "no".
- [ScreenASR-Bench](https://arxiv.org/html/2610.16260v1): with the screen beside the sound, a model gets 84 % instead of 59 % of the names that stand there; the screen as a **list of words** is as good as a picture. [Seeing the Context](https://arxiv.org/html/2603.07263): the danger is that names of the screen are written that nobody said.
- [RASSG](https://arxiv.org/html/2610.14659v1): acting before the sentence is over saves 5 seconds. What makes it safe is to take back quickly what was wrong. [When Intent Arrives Late](https://arxiv.org/html/2610.00272v1): a pause **before** the important word makes most systems act too early; no length of silence is a safe sign.

| | Skydive | Sky before | Sky now |
|---|---|---|---|
| What the AI gets | sound and pictures | written words and the names in the window | the same, and with a yes the sound too (`hearsound.py`) |
| A pause to think | goes on listening, acts already | cut the sentence in two, the second half was a new order | acts on the first half, the second half belongs to it (`live._all_said`) |
| First action | often while the person still speaks | after the last word | often in a pause, before the last word; never in the middle of a word |
| Numbers | HANDOVER.md, "New on 31 December" | | |

**A recogniser that writes while one speaks** was looked for, because Skydive never waits for the end of a sentence: [Nemotron streaming on a processor](https://softcery.com/lab/hosting-nemotron-asr-streaming-on-a-cpu), [what others use](https://openwhispr.com/blog/local-streaming-speech-to-text), [RealtimeSTT](https://github.com/KoljaB/RealtimeSTT). Tried here and left out: no better, and too heavy (numbers in HANDOVER.md). When a person is finished: [500 to 1000 ms of silence is usual](https://www.uniphore.com/blog/part-2-knowing-when-to-speak/); Sky already acts on a whole order before that.

## Email by voice, and other open projects (31 December)

Reviewers say that Skydive [opens the mail page and presses Compose before the request is finished](https://www.macstories.net/stories/openais-skydive-redefines-computer-use-again/), [asks who gets it and what to write](https://www.xda-developers.com/tried-openais-skydive-everything-i-thought-chatgpt-would-be-four-years-ago/) and [stops before sending](https://www.ayautomate.com/blog/openai-skydive). Only the short texts in the search results could be read.

| Project (only its description was read, nothing copied) | Licence | How it hears and acts |
|---|---|---|
| [Kelpie](https://github.com/HenriGrimm/Kelpie) | Apache-2.0 | the same kind of speech model as Sky; thinks in the pause; a small model on a graphics card with 8 GB |
| [Paraglide](https://github.com/sharat0/paraglide) | MIT | hold a key; acts when it is let go; names that sound alike |
| [Zuruf](https://github.com/Pusselz/zuruf) | MIT | opens pages from half a sentence, never types from one; OpenAI's cloud |
| [Jarvis](https://github.com/karrisubhash/jarvis) | none, so not usable | email through Google's own interface, not on the screen |

None of them tells how often it is right. What Sky took as an idea: the names on the screen come before everything else a sentence may mean.

## Not done yet

- Freely formed things (faces, animals, cloth). The shapes are boxes, cylinders, cones, balls, rings, outlines, turned shapes and letters.
- An AI that looks at the picture of the design and judges its beauty.
