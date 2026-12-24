# What people do with Skydive, and what Sky can do

Written on 24 December 2026. The left side comes from 1,288 collected cases ([Wanli-Lee/awesome-skydive](https://github.com/Wanli-Lee/awesome-skydive)), two smaller lists and about 30 articles (at the end). OpenAI's own pages could not be opened from the cloud session, only what search engines and others say about them.

**Read the marks with care.**

- ✅ Sky does it. It was tried on practice pages or practice files.
- 🟡 Partly, or only the way there is built and it was not tried for real.
- ❌ Sky cannot do it.

Nothing here was tried on real web sites, with a real voice, or on a real Windows desktop with somebody's own files.

## How Skydive does it, and how Sky does it

| | Skydive | Sky |
|---|---|---|
| Sees | live video of the whole screen, at OpenAI | the names, places and values of the controls of the window in front, and the words in its picture; nothing leaves the laptop unless you add a key |
| Hears | voice goes straight into the model, all the time | speech is written down on the laptop at each short pause, then understood |
| Acts | mouse and keyboard, for everything | mouse and keyboard in programs; files and tables **directly**, which is quicker and can be taken back |
| Decides | one very large model in the cloud | rules first (at once), then a model on the laptop (Qwen3.5 9B), or the service whose key you add |
| Asks first | before sending and deleting for good | before sending, deleting, paying, submitting, moving files, or sending papers to an online AI |
| Limits | paid plan, some hours a week | none with the model on the laptop |

The biggest difference: Skydive sorts files and fills spreadsheets by clicking in Finder and Excel, and people report wrong moves (3 of 5 screenshots moved). Sky reads and writes the files itself, counts what it did, never writes over a file, and says what is missing.

## The big list

"Before" is Sky on the morning of 24 December.

| What people have Skydive do | Cases | Before | Now | How Sky does it, or why not |
|---|---|---|---|---|
| **Files:** sort Downloads, tidy the desktop, new names, move, zip, find doubles | 67 (desktop) | ❌ | ✅ | `files.py`: shows the plan, waits for Allow, moves, keeps a diary for "undo the last sorting" |
| New names from what stands in the files (invoices → date and company) | | ❌ | ✅ | the task AI reads each file; only words that stand in it are used |
| Find a file by what is in it | | ❌ | ✅ | looks into Word, Excel, PowerPoint, PDF, text and pictures |
| Settings: dark mode, Bluetooth, volume | | ✅ | ✅ | |
| Two windows side by side, programs at the start of Windows | | ❌ | 🟡 | built; not tried on a real Windows desktop |
| **Data:** receipts or invoices → table | 35 | ❌ | ✅ | reads each paper, the total is added up by the program, what is not in the paper stays empty |
| Page → Excel or CSV | | 🟡 | ✅ | reads the rows of the page while scrolling |
| Questions to a table, totals, charts, doubles, comparing two files | | ❌ | ✅ | the program computes, never the AI; the old file stays as it was |
| Changing cells in an open Google Sheet or Excel window | | 🟡 | 🟡 | step by step like any window; not tried |
| Pivot tables, large formulas | | ❌ | ❌ | Sky gives totals per group instead, or teaches the steps |
| **Research** with a report | 46 | ✅ | ✅ | own browser tabs, notes with the sources |
| Research → Word file or table | | ❌ | 🟡 | built, tried with made-up answers only |
| **Documents:** Word file, slides | 35 | ❌ | ✅ | written by the task AI, made as real .docx and .pptx |
| Working on the look of slides | | ❌ | 🟡 | single changes step by step, no eye for beauty |
| **Mail, chat, calendar** | 57 | ✅ | ✅ | practice pages; you see the whole message and press Allow |
| Going through many emails, checking the calendar for a clash | | 🟡 | 🟡 | longer task over several pages; a 9B model does this less surely |
| Joining meetings and speaking for you | | ❌ | ❌ | not wanted either: Sky does not pretend to be you |
| **Shopping:** compare, best rated, into the basket | 23 | ✅ | ✅ | stops before paying |
| **Travel:** bus, flight, hotel, route | 26 | ✅ | 🟡 | the bus is tried on a practice page; flights and hotels go the same general way and were not tried |
| **Forms, bookings, services** | 14 + 6 | ✅ | ✅ | stops before submitting; signing in, codes and captchas stay with you (with Skydive too) |
| **Reminders, timers, "every Monday …"** | | ❌ | ✅ | `later.py`; Sky must be running |
| **Waiting:** "tell me when the download is finished", "when the page shows Ready, click Download" | 52 (several things at once) | ❌ | ✅ | reads the window every few seconds in the background |
| Several tasks truly at the same time | | ❌ | 🟡 | files, tables, papers and making things run beside; short commands come in between; two long tasks that both need the mouse still wait for each other |
| **Guidance:** circle a button, "where do I click", teaching step by step | 39 + 11 | 🟡 | ✅ | `teacher.py`: marks the place, you click, it goes on by itself. Tried on one practice page |
| **Questions about the screen**, a PDF, an error message | 16 | ✅ | ✅ | reads words; it does not understand photos |
| **Music and video:** search, play, pause, next, speed | 29 | ✅ | ✅ | practice page |
| **Social media:** write a post or comment, sum up comments | 42 | 🟡 | 🟡 | longer task, Allow before posting; not tried on real sites |
| **Testing web pages:** try a form, find dead links | 26 | ❌ | 🟡 | longer task; not tried |
| **Programs** (Python, a web page, SQL) | 17 | ✅ | ✅ | writes, runs, reads the result, mends |
| **Handing work to coding agents** | 32 | ❌ | 🟡 | "every …" and "wait until … then" help; no own link to them |
| **Engineering:** chips, circuits | 22 | 🟡 | 🟡 | see the results in [HANDOVER.md](HANDOVER.md) |
| **3D parts and objects** | 27 | 🟡 | 🟡 | sizes from the web, built and measured, shown in Blender (`design.py`); no freely formed things such as animals. See [RESEARCH.md](RESEARCH.md) |
| **Accessibility:** using the PC without hands | 12 | ✅ | ✅ | voice only, numbers on the controls, works without internet |
| **Dictation** | 21 (voice) | ✅ | ✅ | English |
| **Text by voice:** take back, remove a sentence, copy from … to …, paste elsewhere, replace | – | ❌ | ✅ | reads the whole text, selects the part, checks it; tried in the real Notepad and Edge on GitHub's Windows. Word and Google Docs not tried |
| Live captions and translation of others | | ❌ | ❌ | Sky hears only you |
| **Business:** leads and prices into a table | 20 + 11 | ❌ | 🟡 | research → table |
| **Finance:** bills, statements, comparing | 40 | ❌ | ✅ | tables; Sky does not trade and does not pay |
| **Pictures and video editing** | 79 + 19 | ❌ | ❌ | needs eyes. Sky presses menus you name, or shows where to click |
| **Design** (Figma, Canva), drawing | 87 | 🟡 | 🟡 | simple pictures drawn with the cursor in Paint or a drawing page (`sketch.py`); no layouts in Figma or Canva |
| **Games** | 124 | ❌ | ❌ | needs live video. People report that Skydive loses fast games too |
| **Reacting to live video or the camera** | 69 + 18 + 9 | ❌ | ❌ | Sky has no video |
| **Board games, chess by eye** | 49 | ❌ | ❌ | the same |
| **Robots, machines, phones on a cable** | 52 + 38 | ❌ | ❌ | only what has a window with named buttons |
| **Food, care, home** | 13 + 5 | 🟡 | 🟡 | search, basket, reminders |

The numbers are the cases of that kind in the collection; they say what people like to show, not what they do every day.

## DeskDive

[DeskDive](https://github.com/lymvista/DeskDive) is free and open (MIT or Apache 2.0, Rust, about 6,000 stars, looked at in version 0.4.2). Its code was read on 24 December 2026. Only ideas were used, nothing was copied.

| | DeskDive | Sky |
|---|---|---|
| Is for | people who use a terminal; you bring a model, on the PC or online | anybody; one installer, two buttons |
| Works by | pictures and controls of the screen, up to three steps at a time, a picture before and after | names and text of the controls, one step at a time; many sentences at once without an AI |
| Text | types, presses keys, pastes; the AI has to plan each step | own commands for a part of a text, checked word by word |
| “Remove what you wrote”, “copy from … to the end” | no command of its own | yes |
| Stop | touch the mouse or the keyboard; Escape twice | the same: mouse, keyboard, “stop” |
| Better there | Mac and Linux too, other programs can use it (MCP), small (10 to 14 MB) | – |

The better model for text by voice was Voice Access of Windows (“select from … to …”, “scratch that”). It needs the exact words and does not know an answer, a paragraph “about” something, or another program to paste into.

## What people complain about, and what Sky does there

Looked up on 24 December 2026. These are single reports of users, a few days after the start, not measurements. Rows marked * were read only as the short text of a search result, because the page could not be opened from here.

| Complaint about Skydive | Sky |
|---|---|
| It eats the weekly limit, also while it only listens: [84 % → 72 % left in about 30 minutes; 25 points gone in a 95-minute task](https://github.com/openai/codex/issues/69512) | no limit with the model on the laptop; listening costs nothing. With your own key you pay your service only for what the AI is asked |
| * [Acts before one has finished speaking, and pressed "update" by mistake](https://community.openai.com/t/skydive-feels-magical-but-it-still-has-problems/1442215) | waits for the pause, and goes on listening if the sentence is not finished; buttons that change something for good ask first |
| * [Whole screen and microphone go to the cloud, other voices can start it](https://www.digitaltrends.com/computing/chatgpt-skydive-is-watching-your-whole-screen-live-leaving-zero-room-for-private-tabs/) | words are written down on the laptop, the screen is read there. Another voice in the room can start Sky too: not solved |
| * [A draft was published before it was looked over](https://www.digitaltrends.com/computing/chatgpt-skydive-is-watching-your-whole-screen-live-leaving-zero-room-for-private-tabs/) | shows it and asks first |
| * [Nothing it did can be kept and repeated](https://networked.substack.com/p/early-impressions-of-openais-skydive) | keeps a way that worked, and does it again with other values; routines by voice |
| [Could not connect](https://smartscope.blog/en/blog/chatgpt-skydive-couldnt-connect-skydive-reports-windows-mac-2026/) | works without the internet, apart from looking things up |
| Only in the expensive plans, not in Free and Plus | free with the model on the laptop |

Where Skydive is far ahead: how fast it is, how well it understands unclear speech, pictures and 3D on the screen, long tasks, Mac.

## Freefall and NOCA

What stands here about Freefall comes from the short texts of search results; its code was not read.

| | Freefall | NOCA | Sky |
|---|---|---|---|
| Is | free (MIT), a rebuilt Skydive | free (Apache 2.0), by NVIDIA, for researchers | – |
| Runs on | Mac with an Apple chip; Windows and Linux only as a preview | a virtual machine, started from a terminal | Windows |
| Talks | both can speak at the same time | no voice | hears while it speaks, one after the other |
| Brains | many | many, one for planning and one for doing | on the laptop, or your key for one of many |
| Its best idea | works in the background while you go on | "done" needs a piece of evidence for each requirement | – |
| Sky has that | only for files, searches and music, not for clicks | yes | |

## Which way does a sentence go?

| Sentences | Before | Now |
|---|---|---|
| `practice/phrases/skydive.txt`, 84, one for each kind of work. The rules were made with them | 38 | 82 |
| `skydive2.txt`, 42 others, written after the rules | – | **34 at the first try**; 42 after the gaps were closed |

This shows only that Sky begins the right kind of work, not that it ends well. Of the two that count as wrong, "what is on my screen" needs a real window, and "whenever I say start my day …" becomes a routine, which is right.

## Results of the work itself

See "Office work" in [HANDOVER.md](HANDOVER.md). Run it yourself: `python practice/office.py` (makes its own files in a temporary folder and opens no program).

## Sources

Cases: [Wanli-Lee](https://github.com/Wanli-Lee/awesome-skydive), [cnych](https://github.com/cnych/awesome-skydive), [Huangzisu](https://github.com/Huangzisu/awesome-skydive), [75 demos](https://suedeai.ai/blog/openai-skydive-gpt-6-3-astra-use-cases), [15 demos](https://www.franksworld.com/2026/12/18/the-15-craziest-openai-skydive-demos-you-have-to-see-to-believe/), [30 demos](https://damex.digital/blog/openai-skydive-review/), [15 use cases](https://torimukami.com/chatgpt-skydive-use-cases/), [7 use cases](https://www.clientascension.io/blogs/chatgpt-skydive-use-cases), [10 business uses](https://note.com/engineer_words/n/n6b44caf61097?hl=en).
How it works and where it fails: [Meet Skydive](https://openai.com/index/meet-skydive/), [help page](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows), [architecture](https://agentconn.com/blog/openai-skydive-agent-architecture/), [five tasks and a trap](https://dev.to/aleksei_aleinikov/chatgpt-skydive-review-i-gave-it-my-mac-five-tasks-and-a-trap-26hc), [hands-on tests](https://goremy.ai/blog/articles/openai-skydive-computer-use-hands-on), [limits in the browser](https://skydivechatgpt.org/blog/chatgpt-skydive-browser-automation-limits), [48 hours](https://medium.com/activated-thinker/openai-skydive-explained-2026-how-it-works-what-it-costs-and-what-people-built-in-48-hours-104e1882892c), [openSkydive](https://github.com/ThinkFlowLab/openSkydive).
