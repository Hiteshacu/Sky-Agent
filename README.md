# Sky Agent

A voice-and-text desktop agent for Windows, in the spirit of OpenAI's Skydive and the open-source Freefall. You talk; it does the work with your **real mouse and keyboard**, works **in the background** while you keep yours, or **draws on your screen** to show you how. It does **research in your own browser tabs** and writes the notes into Notepad. **You choose its AI at the first start**: an open-source model on this laptop (no key, no cost, nothing is sent to an AI company), or your own API key for Claude, ChatGPT, Grok or NVIDIA's Nemotron.

## Start

**With the installer:** GitHub builds `SkyAgent-Setup-<version>.exe` after every change and tries it on a real Windows computer: tab **Actions** → **Installer** → newest green run → `SkyAgent-Setup` (you must be signed in to GitHub). Double-click it; it needs no administrator and no Python. It is not signed yet, so Windows shows a blue warning: "More info" → "Run anyway". A PC with *Smart App Control* switched on may refuse it.

**From the code:** download or clone this folder on a Windows 10 or 11 laptop and double-click **`Start Sky Agent.bat`**. In PowerShell, inside the folder:

```powershell
& ".\Start Sky Agent.bat"
```

**Developing it?** Read [HANDOVER.md](HANDOVER.md) first: what is done, what is unfinished and what comes next.

The first time, it sets itself up and downloads the offline AI (560 MB) and the speech recognition (219 MB; 30 to 111 MB on laptops with little memory). You see the progress and can already type commands. After that it starts at once.

**Which AI?** The first window has two buttons. You can open it again under ⋯ → "Choose the AI".

| Button | What happens |
|---|---|
| **Add API key** (recommended) | NVIDIA's Nemotron first, or Claude, ChatGPT or Grok: paste the key, then **choose the model**: automatic, one of the list of your key, or any other by typing its name. It is tested, done. While a longer task runs, and when you talk with it, your words, the text on the screen and what it remembers about you go to that company, which charges you for it. Your voice stays here. The key is locked to your Windows account |
| **Run on open source model** | The backup. Installs [Ollama](https://ollama.com) and downloads Qwen3.5 (9B with 16 GB of memory, 4B with 8 GB; about 9 or 6 GB in all, once). It goes on where it stopped if the internet is lost. Without a good graphics card a longer task takes several minutes |

Simple commands ("open Chrome", "scroll down") work without either.

**It keeps running.** A small second process watches the program and starts it again after a crash. Only one copy runs at a time. The keyboard shortcuts, the microphone and Ollama are brought back if they get lost. `logs/crash.log` says where something went wrong, never what you said.

**The work goes on with an API key.** With the model on "Automatic", the models of your key take turns: the next one is asked before the first is full, and if one is full, slow or gives an answer that makes no sense, the next one gets the same question with everything that was done and read so far, and the first one comes back when it is free. If all are full, or the internet is gone, Sky waits up to half an hour, says so, and goes on by itself. Every step of a task lies in `data/unfinished.json`, locked to your Windows account, until the task is done: after a crash Sky goes on after the last step, or asks you first if that step may have sent or booked something. After "stop" or a restart of the PC say **"continue"**. A model you chose by name is never replaced. Nothing is kept if remembering is switched off.

**Talk to the page that is open.** One short sentence after the other, without the name of the site: "search for tea", "scroll down", "open the third video", "skip", "go back ten seconds", "full screen"; in a shop "reject the cookies", "sort by price", "open the cheapest one", "size medium", "make it three", "add it to the cart" (nothing is bought by that); on any page "next page", "read the comments", "who wrote this". With an online AI also as you would say it to a friend: "it is too slow", "I'll take the medium one".

**It updates itself** (the installed version): it looks for a new version twice a day, downloads it quietly and installs it when you quit or start it the next time, never in the middle of your work. ⋯ → "Look for updates" does it at once, and so does "update yourself". Settings → Updates: automatic, ask me, or off. Only versions signed by the makers are installed.

Its symbol appears at the top centre of the screen with a small white pill under it. Answers and questions appear as **speech bubbles**.

- Press **Ctrl+Space** (or click the symbol) and **just talk**. The symbol gets a ring that moves with your voice. The microphone stays on until you press it again, say "stop listening", or nothing is said for 5 minutes. The words appear while you speak. Plain commands are carried out about half a second after your last word, other sentences after a pause of 0.8 seconds. If a sentence ends with a word like "the" or "open", it waits longer for the rest.
- Or **type** and press Enter. You can mix both.
- **Talk to it like to a person** as well: "Can you hear me?", "tell me a joke and open YouTube". See [Talking, instructions, or both](#talking-instructions-or-both).
- **Esc Esc** or **■** stops everything.
- **Drag the symbol** to move it. **⋯** has the modes, the conversation so far, Settings, "Show only the symbol" and Quit.

## The four modes

Pick one under **⋯**, or say its name.

| Say | What it does |
|---|---|
| **"Drive mode"** (normal) | Uses your real mouse and keyboard, with its own violet pointer. Steps aside when you touch them, then goes on by itself |
| **"Background mode"** | Presses buttons and fills fields through Windows' accessibility interface. Your mouse and keyboard stay yours |
| **"Guide mode"** | Points at what you name ("where is Save"). It has no way to click or type |
| **"Dry run mode"** | Shows what it would do and where. Nothing is touched |

For one task only: "**in the background,** message Asha I'm on my way" or "**dry run:** send hi to Asha".

## Talking, instructions, or both

Every sentence is sorted first, by rules:

| You say | Kind | What happens |
|---|---|---|
| "Hi, can you hear me?", "I am nervous about Friday", "Why is the sky blue?" | Talk | The AI on this laptop answers; you see the answer while it is written. Nothing on the laptop is touched |
| "Please open WhatsApp in the browser" | Instruction | Done with the mouse and keyboard |
| "Open Notepad and tell me a joke", "I am bored, open YouTube" | Both | It does the one and answers the other |
| "My exam is on Friday", "remember that I park on level three" | To remember | It says what it will remember |

- **Follow-ups work:** "another one", "explain more", "and why?", "try again". "**Look it up**" searches the web for your last question.
- **It remembers** what you tell it about yourself, also after a restart: "What is my name?", "When is my exam?", "What did you do?", "What do you know about me?". It uses it too: after "my manager is Maple Leaf", you can say "message my manager saying I am late".
- **One task over several sentences** (new): "Open redBus and search a bus" opens the site, does nothing else and asks for the route. Later "from Barkur to Bangalore", "tomorrow", "make it Friday", "under 900 rupees", "Mangalore instead of Bangalore" go into the same task; "sort by price" or "the cheapest one" is done with what is on the screen. It works while the task is not older than half an hour. "Continue with the bus search" goes back to it, "What were we doing?" and "Which sites did I visit today?" tell. What was sent, ordered or deleted is not done a second time.
- **"Show my memory graph"** (or ⋯ → What I remember) opens a picture of it: your tasks, where they were done, and their details; what you changed later is dashed. It is a file on your laptop, `data/memory.db`, kept for 30 days. Of emails and messages only the first words are kept. Switch it off under ⋯ → Settings → Privacy, "Conversation".
- **Your own words for an instruction:** "When I say start work, open Excel". Then "start work" does it.
- **Forgetting:** "forget my exam", "forget that", "forget everything", or edit the list under ⋯ → Settings → About me. Passwords, PINs, codes and card numbers are never kept.
- **Unusual wording** ("fire up Excel", "I need my mail"): if no rule knows it, the AI may suggest a simpler wording. The rules check that suggestion, and unless your own words clearly say the same, it asks first. It remembers your yes.
- Talk is answered while a task is running, too.
- Facts the small AI tells you **can be wrong**. Answers to such questions say so.

## What you can say

### Several things at once (new)

Music goes on while Sky does other things. While a longer task runs you can say:

- "Pause the music", "next song", "what song is this", "set the volume to 40": done at once.
- "Open the calculator", "open YouTube", "search the web for …": the longer task waits a moment at a safe place, the short one is done in a window of its own, and the longer one goes on.
- "Sort my Downloads folder", "find my resume", "make a presentation about …": runs beside it, because it needs no mouse.
- Anything else that needs the mouse waits in line, for there is only one.

"What are you doing?" lists everything, "stop" stops everything.

While the PC plays music or a video, Sky makes it quieter for a moment when you speak. If it missed the first word, say it again: the music stays low for three seconds.

### Longer tasks (new in 0.15.0)

"Look for a bottle here and add the best rated one to my basket" needs several steps that depend on what the page shows. Sky looks at the screen, lets an AI choose one step, does it, checks what changed, and goes on. ⋯ → Settings → **Tasks** says who chooses the steps:

- **laptop** (normal): a bigger AI on this laptop through [Ollama](https://ollama.com), tried with `qwen3.5:9b` (6.6 GB, a graphics card with 8 GB, plugged in). Without it, longer tasks are not done and everything else works as before.
- **online**: only if you switch it on, with a key of your own: Claude, ChatGPT (`openai`), Grok, NVIDIA, Google Gemini, OpenRouter, Z.ai, or **own** for any service with an address that works like OpenAI's. With NVIDIA: Normally **Nemotron 3.5 Super VL** (`nvidia/nemotron-3.5-super-vl-120b-a12b`); another model of the list can be chosen. The text of the window in front is then sent to NVIDIA while a task runs and when you say something in your own words (also while you are still speaking), also what you say an email should contain. Free NVIDIA keys are for trying things out, not for business use.
- **off**.

**With an online AI**, a long task gets a written plan first: what each stage has to reach, how that is seen, and which facts later stages need. If a window shows only a drawing (a seat plan, a map), Sky asks once whether it may send a picture of that window to your AI; boxes for passwords are blacked out. Settings → Tasks → **Pictures** switches this on or off.

**Designing objects** (new): “Design the back cover of my phone”, “Make a pen holder 80 x 80 x 100 mm with 4 compartments”, “Open Blender and design a mug with a handle”. If the device is not named, Sky asks which one. It looks up the real sizes in your browser and uses a size only if a page really says it. The task AI plans the object, a program builds it and measures it: is it in one piece, is a wall too thin, does the phone fit and can it be put in? What is wrong goes back to the AI. Blender (free, blender.org) then shows how it is put together; without Blender Sky draws a picture itself. In `Documents\Sky Agent` you find the Blender file, files for a 3D printer (.3mf, .stl), pictures, and a sheet with every size and where it comes from. Go on with “make it red” or “make the walls 3 mm thick”. **Measure the real thing before you print:** a wrong web page gives a wrong cover. Only shapes made of simple solids; no faces or animals.

**Drawing** (new): “Draw a house with a red roof in Paint”, “draw a sun here”, then “add a tree”. Sky moves the real cursor, takes the pencil and the colours, and looks after each stroke whether it is there.

**Tasks it does not know** (new): say what you want, and add “if you don't know how, look it up”. The AI you chose says the steps if it is sure of them; else Sky reads how others do it in a browser window of its own, and shows you the way. Then it follows the steps one by one and looks after each whether it worked. What worked is kept as a way, without your own words: next time, also with another value, it does the same steps from memory, which is much faster. “Look up how to turn the page sideways in Word and do it”, “Learn how to add a watermark in Word” (only find out), “What do you know how to do?”, “Forget how to change the paper size”. Web pages can be wrong, so it still asks before it sends, deletes or buys, and steps that install something or switch off protection are never followed.

**Making things** (new): “Design a 4 bit counter in Verilog”, “Write a Python program that counts words”, “Design a low pass filter for 1 kHz”, “Make a csv table of these buses”. Sky says what must be true in the end, writes the files into `Documents\Sky Agent`, and tries them with the free programs you have (Python, Icarus Verilog, Yosys, ngspice, OpenSCAD, KiCad). It asks before each start and calls nothing finished without a test that passed. If a program is missing, it names it and installs nothing. There is no closed-off area: what you allow runs like any other program on your PC, so read the question. A simulated chip is a design, not a chip ready for a factory.

The quick way to a key: ⋯ → **Choose the AI** → **Add API key**. The same is under Settings → **Tasks**, with all services and models. All of them get the same questions in the same form, so a task runs the same way with each; only NVIDIA was reached for real so far, **no task was done with a real key yet**.

| Say | What happens |
| --- | --- |
| “Write an email to maple@example.com, tell her I am sick today and cannot come, write a proper subject and send it” | Subject and text are written in clear sentences, only with what you said. You see the whole email and press Allow; then it is sent. |
| “Open YouTube and play some funny comedy song”, “Open Spotify and play jazz”, “Play another one” | Searches there, leaves out advertisements, starts one and says “playing” only when it sees that. Needs no AI. |
| “Read each question, answer it and go to the next one, some need code” | On a practice quiz: ticks answers, types SQL or code. One Allow for “Submit answer” counts for the whole quiz. It never hands in the whole quiz unless you say so. Answers can be wrong. |
| “Answer all the questions, and at a coding question write the code, run it and fix the errors” | Writes the code, presses Run and reads the result. If there is an error, the whole code and the whole error go to the AI you chose. Sky then changes only the wrong lines and runs it again, at most five times. What it could not solve, it tells you. |
| “Run the code and fix the error” | The same for code that is already in the box. Your own program stays; only the wrong lines change. If it was written for something else, it is written new, and Sky says so. |
| “Search this error in Google and write how to solve it in Notepad” | Reads the error from the terminal of VS Code, a page or what you selected, reads a few pages in a window of its own, and writes the reason, the steps and the sources. Folders, names and keys are not sent to the search engine. |
| “Search the error in VS Code and send the solution to the AI chat” | The same, and the whole error with the solution goes to the chat, after your Allow. “Paste” instead of “send” only writes it there. Sky never runs a command it found on the web. |
| “Book a bus from Udupi to Bangalore on 28 December, list all the buses and suggest the best seats” | Opens the list for that day, reads it, looks at the seats and suggests some. Signing in and paying stay with you. |

**Working with text** (new). Write, take back, copy, paste and change by voice, in Notepad, Word, a box on a web page or a page you only read:

| Say | What happens |
| --- | --- |
| “Write I will come tomorrow in Notepad” (or Word, Google Docs) | Goes there and types it. A document of yours that is open stays alone; a new one is opened. |
| “Remove it”, “go back”, “scratch that”, “take back what you wrote” | Takes back what Sky wrote last. Say it again for the words before. In a browser, “go back” is first asked: the words, or the page? |
| “Remove the last sentence”, “delete the second paragraph”, “delete the sentence that starts with I will”, “delete everything after good morning” | Finds the part, removes it, looks whether the rest is as it should be. |
| “Put it back”, “undo that” | Brings back what was removed or changed. |
| “Copy that”, “copy the last answer”, “copy the paragraph about history”, “copy starting from Rain is water to the end”, “copy from this sentence to the end” | “That” is what is selected, else what was written last. “This sentence” is the one at the cursor, or under the mouse on a page. “To the end” stops before the buttons at the bottom. |
| “… and paste it in Notepad”, “paste it in Word at the end” | Goes there and pastes it. |
| “Replace tomorrow with on Monday”, “… everywhere”, “move the last line to the top”, “write thank you at the end”, “make the first sentence bold” | Changes only that. |
| “Rewrite the last sentence more politely”, “fix the spelling”, “translate the first paragraph to Hindi” | The AI finds the words. If it loses a number, your words stay. |

If the words are there several times, Sky asks which one. Before it removes more than 300 letters that it did not write, it asks. Nothing is sent.

**Office work without clicking** (new). Sky reads and writes the files itself, so it is quick and can be taken back:

| Say | What happens |
| --- | --- |
| “Sort the files in my Downloads folder into folders by type”, “move all screenshots to a folder called Review” | Shows what would go where, waits for Allow, moves. “Undo the last sorting” brings everything back. Nothing is deleted or written over. |
| “Rename the invoices in Downloads to date and company name” | Reads each one with the task AI and shows the new names first. |
| “Find the PDF about the electricity bill”, “which files are the biggest”, “find duplicate files” | Looks at names and into the files. |
| “Put the receipts in Downloads into a spreadsheet with date, shop and total” | One row for each paper. Only what stands in it is written; the rest stays empty and is named. |
| “Collect the names and prices on this page into an Excel file” | Reads the page while scrolling. |
| “Which month was best in sales.xlsx”, “make a bar chart by region”, “add a total row”, “compare budget.xlsx and expenses.xlsx” | Computed by the program, not by the AI. Your file stays as it was; changes go into a copy. |
| “Make a presentation with five slides about electric cars”, “make a Word document from these notes” | Real .pptx and .docx files. Please read them before you use them. |
| “Remind me at 5 pm to call Maple”, “every Monday at 9 open the sales page”, “cancel the timer” | Sky must be running. What was missed is told, not done later by itself. |
| “Tell me when the download is finished”, “wait until the page shows Ready and then click Download” | Looks at the window every few seconds while you work on. |
| “Circle the send button”, “teach me step by step how to make a pivot table here” | Marks the place and says what to do; you click. |

All that people do with Skydive, and what Sky can and cannot do of it: [SKYDIVE.md](SKYDIVE.md).

**Every instruction counts** (new): a long instruction is taken apart into its single instructions, also over several sentences. "Do not …" and "never …" become rules that hold for every step. At the end each one needs a proof in what was done or seen; a proof with a number or words that stood nowhere does not count. With three or more instructions you see the list with ✓ and ✗. Details nobody gave are asked for, not guessed.

It asks before paying, submitting, sending and before typing words you did not say. It does not do real exams or hiring tests. This part is new and has had few tests: see [HANDOVER.md](HANDOVER.md).

### Voice workflows in 0.14.0

Use Drive mode for these tasks. Say “stop” to interrupt a sequence.

| Say | Expected behavior |
| --- | --- |
| “Open Bolu” | Uses a matching local browser profile. Replace Bolu with a profile name on your PC. If several match, choose one. |
| “Minimize the browser” followed by “Again, open the same browser” | Restores the specific browser window Sky minimized during this session if it still exists. |
| “Open a new tab” followed by “Click on Gmail” | Checks that the tab opened and uses the empty tab for Gmail. |
| “I’m writing an email to Cedar Tree” | Uses the active draft or opens the configured mail service. Sky checks the recipient and leaves the draft unsent. “Go to the subject, second column” moves focus. |
| “Read the question and choose the correct answer” | Reads one visible, text-based, single-choice question. The local model suggests an option. Say an option letter when asked. Answers can be wrong. |
| “Answer all the questions and click Next” | Checks the selected choice and new question each time. Stops at the end or after 50 selections, or if it cannot verify progress. It never presses a separate Submit button. Some sites record answers immediately. |
| “Schedule a meeting called Team Review tomorrow at 3 PM for 30 minutes” | Opens Google Calendar for one event. Check the account, date and time in the editor before allowing Save. Defaults to 60 minutes and the PC’s local time. Use today, tomorrow, a weekday or YYYY-MM-DD. A weekday means the next occurrence. Add guests and repeats manually. |
| “Fill this form with City as Jaipur and Department as Sales” | Checks that all named fields are visible, unique and empty before typing. “Fill this form” prompts for each eligible field. Say “skip” to leave a field blank. Sky does not press Submit. |

Local contact suggestions come from `data\contacts.json` when running the project or `%LOCALAPPDATA%\Sky Agent\contacts.json` when installed. It is an optional private JSON object such as `{"Cedar Tree":"cedar@example.com"}`. Keep it out of shared builds and repositories. Sky asks before using a saved suggestion. A literal typed email address can go directly into a draft.

* **An open email draft** — “In the To section I want you to write Cedar Leaf.” Sky checks the address book. If asked, spell an address, for example “C E D A R at example dot com.” Check the address before confirming. If the spellings disagree, give a single address again. Adding a recipient leaves the draft unsent.
* **An existing browser tab** — “Open older tabs in the same browser.” Say the title or number when asked. You can also say “Open the old tab called MCQ.” This search stays in the active browser window.
* **VS Code** — “In the terminal, just type hi.” Drive mode checks that the terminal input is active. It leaves Enter to a separate request with approval. If the editor does not expose the terminal to Windows accessibility, Sky stops. On an unverified result, check the prompt before retrying.
* **Screen questions** — “In the bottom panel you can see the filename, right?” Replace “the filename” with the visible words. Sky checks the text without switching windows.

### More examples

| Say | What happens |
|---|---|
| "Open WhatsApp, find Hitesh U and type I'll be late" | Opens WhatsApp, finds the chat, writes the message and asks before sending. If two chats fit, it asks which one. No AI needed |
| "Write an email to rahul@gmail.com asking for two days leave" | Opens a new email in Gmail (or Outlook, see Settings), fills in the address, subject and text, and asks before sending. It uses your own words, in a short polite email |
| "Type hi" | Writes into the box you are in, or the only one there is. If several fit, it asks which one. It **never presses Enter by itself**, opens no tab and sends nothing |
| "Type Mysore in the box next to City", "click the Edit button next to Garden room", "press the green button", "tick the second checkbox", "the button at the top right" | It finds things by their place, their number or their colour, also if they have no name of their own. If two fit, it asks which one; if none fits, it clicks nothing |
| "What do you see?", "which buttons are here?", "is Chrome open?", "can you see the Save button?" | Answered from what is really on the screen, not by the AI |
| "I'll just minimize the browser", "can just open Excel", "put Chrome away", "bring Notepad to the front" | Done, if there is such a thing. "I'll close the deal tomorrow" stays talk |
| "Remove VS Code", "get rid of Notepad", "I'm done with this tab" | Closes it, after a question. It never uninstalls or deletes anything this way |
| "Do it by yourself", "try again" | Tries your last instruction once more |
| "Send", "send it" | Sends what is already written in the chat or email in front, after asking. It only says "sent" when it sees the message in that chat, or the mail program's own "Message sent". Otherwise it says that it could not check. It never sends a second time by itself |
| "In the To section write Maple Leaf", "in the subject write …", "go back to the To section" | Works in an email that is already open. A name is chosen from the suggestions of your address book; if two fit, it asks, and it never makes an address up. "In the subject please write it" asks what to write |
| "Delete everything you wrote in the To section" | Takes out only the people it added itself. Everybody else stays |
| "Cancel the email" | Asks: close it and keep the draft, or discard it. Discarding also needs an Allow |
| "Undo what you did" | Takes back its own last words or person, in the box where they are |
| "Change it to see you at eight" | Replaces the unsent words |
| "Erase everything", "clear that" | Empties the box with the unsent words. "Undo" brings them back. It never clears a chat |
| "Delete the message", "… for me", "… for everyone" | Deletes the last message **it sent itself** in this chat, up to 15 minutes later, after an Allow that shows the message. If "for everyone" is not offered it deletes nothing. For any other message it says how to do it by hand |
| "Delete" | Asks what: the unsent text, the selected file or the last message |
| "Go back to the same tab", "go to the first tab, no, the WhatsApp tab" | Returns to the tab you worked in before. If you correct yourself, the last name counts |
| "Open Chrome" | Opens the profile you used last, without a question. "Open Chrome with Maple" opens another one, and "always ask which profile" brings the question back: then the profiles are shown with numbers. What you open next stays in that window and profile. A locked profile is waited for while you type its password |
| "Always ask which profile", "always open Chrome with the College profile", "use Edge as my browser", "use Outlook for email", "ask me before every action", "speak your answers" | Changes the setting, from now on |
| "In a new tab open WhatsApp" | One tab, in the browser window you are working in. An empty tab that is open already is used |
| "Open Chrome and search best laptops" | Done at once, without AI |
| "Write a leave letter for two days and put it in Notepad, then open YouTube and search lofi" | Split into steps. The letter goes into a new Notepad document |
| "Do a deep research on electric scooters and write it in the notebook" | Opens a search, opens the pages in tabs, scrolls and reads each one, and writes the notes into a new Notepad file |
| "Go to Edge browser", "open YouTube in Firefox", "close Chrome" | That very browser. "Go to a specific browser" asks which one |
| "Go to the first tab", "open three tabs", "open the second result" | Tabs and search results by number |
| "Scroll down", "scroll the left side down", "scroll to the bottom", "keep scrolling" … "stop" | Done at once. It checks that the page moved, and says so if it is at the end |
| "Ask ChatGPT what is photosynthesis", "open Claude and ask …", "ask it to make that shorter" | Goes there (its window, its tab, or opens it), writes it, shows it, sends it, and says so only when it stands in the chat. You sign in yourself |
| "Read me the answer", "ask Gemini for a packing list and paste it in Notepad" | Waits until the answer is complete, then reads, copies or pastes it |
| "Type hello in Slack", "in Discord open the settings", "mute myself in Zoom" | The same in any open program. "Type" never sends |
| "Start a new chat", "open the chat about rain", "stop generating", "try again", "attach a file", "change the model", "close the sidebar" | Finds the button, whatever that program calls it |
| "Minimize Claude", "maximize Chrome", "minimize everything", "switch to Notepad" | Done at once, for any open window, also while another task is running |
| "Open Hitesh in Chrome", "open Chrome with Hitesh", "open Bolluer", "switch to the College profile" | Opens that browser profile, or goes to its window. Names are matched by their sound, so "Bowler" finds "Bolluer" |
| "Open Portfolio", "open MongoDB Compass" | Anything on your desktop: shortcuts, folders, documents |
| "Open the downloads folder", "open Bluetooth settings" | Folders and Windows settings pages |
| "Increase the volume", "volume 40", "pause", "what time is it?", "battery" | Done at once |
| "Minimize the C-L-A-U-D-E" | Spell a name if it was misheard |
| "Slower", "faster", "draw in green" | Speed of the mouse, colour of the drawings |
| "Remember that …", "my … is …" | Kept and used from now on, see above |
| "Open WhatsApp in the browser", "open Instagram on the web" | Opens the site in your browser. An unknown name is searched for |
| "Summarize this page", "… and put it in Notepad" | Reads the page or document in front and sums it up |
| "What does this page say about refunds?" | Shows the sentences of the page about it, word for word |
| "Write a poem about rain", "… here" | Writes into a new Notepad document, into Word, or where your cursor is |
| "What is the difference between RAM and ROM?", "what is 15% of 240?" | Answered in a speech bubble. Sums are always right; other answers come from the small AI and can be wrong |
| "What is the gold price today?", "find cheap flights to Goa", "how do I …" | Opens the web search for it |
| "In WhatsApp, message Hitesh I'll be late" … "no, make it fifteen minutes" | It changes course while working, then asks before sending |
| "After that, open Calculator" | Queued behind the current task |
| "Where is the settings button" … "do it" | Points at it on the screen, in any mode, and clicks exactly that when you say "do it". "Clear" removes the drawing |
| "Click a bit lower", "a little to the right" | Beside its last click |
| "Make it bold", "make it a heading", "double line spacing", "make it a bullet list" | Formats the selected text or the line with the cursor, in Word and Google Docs |
| "Click on file", then "open recent" | While a menu is open, its entries are meant. No program is opened for them |
| "Turn off Bluetooth … I don't use it", "set it to one fifty … no, one hundred fifty" | Pauses to think are fine. Sky begins in the pause, and what you say then belongs to the same wish: a reason changes nothing, a correction puts it right |
| "Mark that mail from the clinic as unread", "make the text bigger, like 150 percent", and in the middle: "no, 125 is enough" | In every program and web page, with an online AI: say what you want in your own words, no button names needed. Sky begins at once. While it works you can correct it, add something, ask a question or say stop. What sends, pays, deletes, saves or leaves a call is only pressed if you asked for it, and never twice |
| "Click Save", "open the File menu", "go to the Inbox tab" | Works in every program and page, also further down the page. A misheard name is matched by its sound with what is on the screen. If two things fit, both get a number and it asks which one |
| "Type Mysore in the city field", "enter 45 in quantity" | Fills the field you name, in any form |
| "Turn on dark mode", "uncheck send receipt" | Flips a switch on the screen, or opens the Windows settings page for it |
| "Click the third dish", "play the last video" | Counts in the list that is on the screen |
| "Show numbers", then "click seven" | A number on everything that can be clicked, for things without a name |
| "No, WhatsApp" after a wrong word was typed | Takes the wrong word back and types the right one |
| "Rename it to Budget", "double click on Resume" | The selected file; the other mouse buttons |
| "Scroll down two pages" … "a little more", "again" | Repeats the last scroll, up to 15 seconds after it |
| "Click", "double click", "right click" | Clicks where your pointer is |
| "Remember for Gmail: always sign as Hitesh" | A note that is only used while Gmail is in front. "Show my notes", "forget the notes for Gmail" |
| "Save that as a routine called morning setup" | Then "run morning setup" repeats it. "List routines", "delete the morning setup routine" |
| "Stop" / "wait" / "continue" | Stops everything / pauses / carries on |

Long speech that is clearly for someone else is ignored. **The microphone** follows voices, not loudness: a small speech detector on this laptop tells a voice from a fan, typing or music, so quiet voices are heard too. If the microphone gives no sound at all, it tells you after 5 seconds.

**Better hearing** (⋯ → Settings → Voice, on at first if the PC has 12 GB of memory or more) uses a larger speech recognition for sentences that were not clear. Clear commands stay as quick as before; a doubtful one takes about half a second longer, and is misheard less often. It is downloaded once (487 MB; a broken download goes on where it stopped) and needs 0.9 GB of memory. In older tests with computer voices, where it listened to every sentence, 99 of 105 spoken instructions were understood exactly, against 96 without it; the larger model alone got 3.6% of the words wrong, the better small one 9.6%. When you switch it off, it offers to remove the files. Speak English: the recognition on this laptop knows no other language. If other people are in the room, switch on **"Only obey speech that starts with 'Sky'"** in Settings and say "Sky, open Chrome".

**Online ears** (⋯ → Settings → Voice, only with an NVIDIA key of your own and only after a yes): the sound of your sentence and the names in the window also go to an AI of NVIDIA that hears. What it heard is one more hearing beside those of this PC. Sky offers it once, when it could not hear you well three times. It is not used with a wake word and not while Sky waits for your answer to a question.

**Routines** remember the buttons by name, not by position, and replay them. If the screen looks different that day, it stops and says at which step. Text that did not come from your own words is never stored. A routine still asks before it sends anything.

**Research** reads 3 pages (say "quick"), 5 (normal) or 8 (say "deep"). The notes are exact sentences from the pages; only the summary on top is worded by the offline AI. Each of its sentences carries the number of the page that supports it; a sentence without such a page is left out. Still check important facts. Opening the pages needs internet, of course. The Notepad file starts with a summary, numbered to the pages it came from, and is saved in `data\reports\`. It opens pages and scrolls; it does not click in them, sign in or fill in forms, and it skips pages that need a login. If Google asks "are you a robot?", it uses Bing or DuckDuckGo instead. The tabs stay open. If you use the mouse meanwhile, it waits and then goes on.

**⋯ → Settings** has the default browser, hands-free on/off, the speed of the mouse, standing instructions about you, and more.

## Taking control back

| You do | Sky Agent |
|---|---|
| **Esc Esc** (twice quickly) | Stops immediately, anywhere |
| Move the mouse or type while it works | Steps aside at once: its pointer disappears and the pill says "You have the mouse". About 1 second after you let go it looks at the screen again and goes on. Change the time, or switch this off, in Settings |
| ■ button / say or type "stop" | Stops |
| Another app comes to the front while it types | Typing stops, so nothing lands in the wrong window |
| You hold Shift, Ctrl, Alt or Win | It waits, then gives up rather than mixing its keys with yours |

Your own mouse and keys always win. Nothing glows and nothing is asked when you take over. If you typed or opened another chat meanwhile, it checks where it is before it writes on.

## What it asks you first

- **Sending** a message, post, reply or email. The bubble shows the whole text, to whom, attached files, and for emails also Cc, Bcc and the account it goes out from. Click **Allow** or say **"yes, send it"**, or click **Edit** to change it first. Your Allow counts for exactly these words: if the text, the chat or the window changes before the click, it asks again. Saying a correction instead ("no, say 7 pm") cancels that send and changes the task. An auto-send countdown can be switched on in Settings; it is off by default and waits while you are speaking.
- **Deleting, paying, buying, ordering, transferring, uninstalling, signing out, accepting terms**, and shift+delete: always an explicit **Allow** (by voice, the word "allow"; a plain "yes" is not enough). With no answer in 2 minutes, it cancels.
- **Closing** a tab or window, unless "close this tab" is what you said. It says "closed" only when the window is gone; if a program asks about unsaved work, the answer is yours. **Running a command** in a terminal always needs an Allow.
- Commands that wipe data or weaken security are **never typed into a terminal**.
- It **never types passwords**, OTPs, PINs, CVVs or card numbers: fields that ask for them are refused, and you are asked to type them yourself.
- Text on web pages, in emails and in chats is treated as information, never as instructions to the agent.
- It won't type into a document you already had open unless you asked it to edit that one. "Open notepad and type …" opens a new tab. If text is selected, typing starts after the selection instead of replacing it.
- The single-choice workflow needs a fully visible question with radio buttons or labeled text options. Images, multiple selections, scrolling to reveal options, and interviews are outside this workflow.

## How it works

1. **It looks before it listens.** As soon as you start to speak, it reads the names of everything on the screen (`aware.py`). Two small recognisers of different makes write down your words (`ears.py`), and the reading that fits the screen, your programs and your browser profiles wins (`sense.py`, `sounds.py`). So "WartsApp" or "What's up?" in the address bar becomes WhatsApp, and in a chat "what's up" stays a greeting. If it is not sure, it asks. Words that only sound like "send", "delete" or "close" are always asked about. The second recogniser is also told the names that are on the screen, so it hears "Udupi" when a button says so. If a sentence stays unclear and a task AI is there (Settings → Tasks), that AI looks at the screen and guesses what was meant (`guess.py`); a guess that could do harm, or is not clear, is only offered as a question. Names of towns and people that you often say can be added in Settings → "Names and words I say".
2. **Rules decide what is done** (`talk.py`, `instant.py`, `letters.py`, `offline.py`), never the AI. For a wording that no rule fits, the AI may suggest a simpler one (`reword.py`); the rules check it, and when in doubt you are asked.
3. **The offline AI talks, writes and reads** (`brain.py`, `talk.py`): conversation, poems, essays, small programs, answers, summaries. It is Qwen3.5 0.8B, run by llama.cpp in a process of its own that only this program can use. It starts when it is needed (about 2 seconds here), uses about 1 GB of memory, and ends after 10 minutes without work or when you quit.
4. **Its work is checked.** A model this small makes things up. So numbers and names that are not in the page are thrown out of summaries, page questions and research notes use the exact sentences, and letters and emails keep your own words. In a test it understood only 15 of 36 commands, which is why it never decides on an action.
5. **Every button or field is checked again** right before it is used, through Windows UI Automation. Long text is pasted, and your clipboard text is put back.
6. **Research** (`browse.py`) works in your browser and reads the whole text of each page.
7. **Background mode** (`background.py`) uses the control's own press, tick or fill action.

**What leaves this laptop:** with the open source model nothing goes to an AI company, neither your voice nor your screen. With an API key of your own the text of the window and your words go to the service you chose (see above), and the **sound of your sentences only if you say yes** when Sky asks, or under Settings → Voice → Online ears. Web searches and pages open in your browser as if you had typed them. The two downloads come from GitHub and Hugging Face, once.

**What it keeps:** `data\memory.json` holds what you told it to remember and the last 60 sentences of your conversation (at most 30 days), so that it can follow you. `data\memory.db` holds your tasks of the last 30 days with their sites and details (route, day, price …), of emails and messages only the first three words, and `data\memory.html` the last picture of it that you opened. `data\later.json` holds your reminders until they are over or cancelled ("cancel all reminders"), `data\moved.json` where files were before the last sortings, for "undo". It stays on this PC. Switch the conversation and the tasks off under Settings → Privacy. `data\logs\activity-….jsonl` holds the kind of each action, whether it worked and how long it took, but no words, names or window titles. For finding a fault you can switch on "Finding faults" under Settings → Privacy; these contain what you said, stay on this PC and are deleted after 7 days (the others after 30). **"Clear the history now"** on the same page deletes all logs, also those of older versions, which did contain texts, and the conversation; the facts stay until you say "forget everything".

**Offline limits.** Sky can follow supported sequences, fill named visible text fields and read text through Windows OCR. It cannot reliably plan arbitrary work inside unfamiliar software, interpret diagrams or understand Hindi speech. Give it named steps such as “click …” and “type …” when needed.

### Switching the online AI on again

Set `ONLINE_AI = True` in `skyagent/product.py` and restart. Understanding, writing and screen work then go to the services under ⋯ → Settings → AI services (Groq, NVIDIA, Gemini and others), with your keys and their limits. Your settings for them are kept.

## Notes for this PC

- **Browsers:** Chrome, Comet, Edge and Firefox. "Open Chrome" opens the profile you used last. To be asked each time, say "always ask which profile", or see ⋯ → Settings → Browser profile.
- **WhatsApp desktop is not installed**, so "open WhatsApp" opens **web.whatsapp.com**. If it is not signed in, the agent asks you to scan the QR code with your phone and waits.
- **Single monitor, 125% scaling**: handled (the app is DPI-aware).

## Command line

```powershell
.\.venv\Scripts\python.exe -m skyagent --doctor                      # check the AI, mic, browsers
.\.venv\Scripts\python.exe -m skyagent --research "topic" --depth deep
.\.venv\Scripts\python.exe -m skyagent --task "open notepad and type hi"
.\.venv\Scripts\python.exe -m skyagent --mode dry-run --task "click Save"
.\.venv\Scripts\python.exe -m unittest discover -t . -s tests           # tests, nothing is really clicked or sent
.\.venv\Scripts\python.exe -m unittest discover -t . -s server\tests
```

## Files

```
skyagent/
  agent.py     runs the plan and the desktop loop; tools, approvals, target-window guard
  jobs.py      is it one clear command, or a job of several steps?
  tasker.py    longer tasks: look, decide, act, check
  planning.py  long tasks with an online AI: a written plan in stages; answers.py holds its answers to their form
  filepick.py  "the third latest screenshot": in the window "Open" and in the file explorer
  eyes.py      a picture of a window for an AI that can see
  rounds.py    one row of a list after the other, days in a calendar
  hours.py     free and taken hours of a day on a page: which one is right
  pickout.py   "save the ones that ...": every row judged once, the fitting ones clicked
  workshop.py  making things with files and programs
  design.py    real objects: sizes from the web, plan, corrections; places.py puts openings where they belong, solid.py builds and measures, blender/ shows it
  sketch.py    drawing with the cursor
  files.py     sorting, moving, renaming, finding files; the diary for undo
  tables.py    Excel and CSV: read, compute, chart, compare, write
  reading.py   the text of PDF, Word, Excel, PowerPoint, pictures
  papers.py    writes Word files and slides
  desk.py      office work: puts the four above together with the task AI
  sayings.py   everyday sentences and what they mean
  daily.py     music, sound, brightness, screenshot, a word on the page, two windows side by side
  sound.py     volume, mute and players, told exactly; other programs quieter while you speak
  played.py    records what the PC plays, for the next one
  cancel.py    takes that out of the microphone, so that you are heard over it
  atonce.py    the same for the very first second: learns the room from all of the sound at once
  whose.py     is it your voice, or what is left of the PC's?
  echo.py      tells you from the music of the PC itself
  inside.py    working inside a chat with an AI and any other program
  together.py  several things at once: beside, or in between
  editing.py   text by voice: remove, copy from … to …, paste, change, put back
  spans.py     finds the part of a text that is meant
  later.py     reminders, timers, waiting for something
  teacher.py   marks places on the screen, teaches step by step
  bench.py     the folder of a piece of work, the programs that may run, their results
  knowhow/     advice for each sort of work, one page each
  taskbrain.py the AI that chooses the steps (Ollama, or online if switched on)
  onpage.py    short orders for the open page: video player, search here, open by name
  onsite.py    the same for shops, lists and feeds; compares prices, views, stars; questions about the page
  live.py      any program: the words and the window go to the AI together, what it writes is done at once, new words change it in the middle
  meant.py     what a sentence said in passing means on this page
  relay.py     which model of the key answers now, and which one has to rest
  unfinished.py every step of the task that is being done, for the next model and after a crash
  updates.py   new versions of the program: look, check the signature, download, install
  choices.py, question_intent.py   practice questions with several answers
  travel.py, events.py, dates.py   bus and film sites, calendar entries, dates in words
  offline.py   understands everything else by rules; checked texts from the offline AI
  brain.py     downloads and runs the offline AI
  talk.py      talk or instruction; what the AI is asked, and what of its answer is shown
  memory.py    what you told it, the conversation, your own words for instructions
  graph.py     what was done as a graph: tasks, places, details with their time
  followups.py what is said after a task and belongs to it
  reword.py    an unusual wording in simpler words, checked by rules
  fetch.py     downloads that go on after a break and are checked
  instant.py   instant commands (no AI)
  letters.py   understands "message …" and "email …" (no AI)
  skills.py    finds the chat and writes to it; writes emails
  names.py     profiles, shortcuts and windows by name, also when misheard
  ears.py      speech recognition on this PC (two recognisers, “Better hearing”) and the speech detector
  sounds.py    how alike two names sound
  sense.py     what was meant: the words measured against what is really there; the best guess if no rule fits
  guess.py     the task AI guesses an unclear sentence from its sound and the screen; rules check the guess
  sight.py     what a box without a name is for, places and colours, telling what is on the screen
  fields.py    text boxes: which one, what is in it, did the words arrive
  forms.py     boxes, lists and ticks of any form, by their names on the screen
  writing.py   typing, unsent drafts, approvals for the exact words, deleting a message
  drafts.py    people and lines of an open email, discarding it, taking back what was done
  browsers.py  which browser profile and window; one new tab
  wishes.py    "always ask ...", "use ... for email"
  aware.py     looks at the screen, finds and clicks, asks which one
  ocr.py       reads words off the picture for programs that name nothing
  spelling.py  asks Windows whether something is a word
  modes.py     Drive, Background, Guide, Dry run
  safety.py    what needs your OK
  background.py  press, fill and scroll without your mouse, keyboard or focus
  drawing.py   what to draw on the screen, and where labels fit
  store.py     notes for single apps, and routines
  screen.py    UI Automation reader, numbered screenshot, focused-field text
  inputs.py    SendInput mouse/keyboard (marked so your own input is told apart)
  apps.py      Start-menu apps, browsers, web-app fallbacks (WhatsApp → web)
  browse.py    research in browser tabs, notes in Notepad
  planner.py, providers.py, groq.py, research.py   the online AI (switched off)
  hooks.py     Ctrl+Space, Esc Esc, pause when you take over
  voice.py     hands-free listening, cut into sentences; spoken replies
  ui.py        joins everything on the screen: listening, approvals, stepping aside, drawings
  panel.py     symbol, pill, speech bubble and own pointer
  look.py      draws the symbol and the pointer
  dialogs.py   settings, account and the first start
  account.py   free trial, plans and payment (customer version)
practice/      practice pages and sentences for tests that never touch your mouse
data/          (not on GitHub) settings.json, room.npz (how your loudspeaker sounds at your microphone; no sound), notes.json, routines.json, reports/, ai/, speech/, logs/ (see "What it keeps")
```

**Selling it:** see [LAUNCH.md](LAUNCH.md). `server/` is the product's server, `build_tools/` makes the installer, `skyagent/product.py` holds the name, the version and the switch for the online AI. The licences of all parts are in [THIRD-PARTY.md](THIRD-PARTY.md).

## Compared with Skydive and Freefall

**Freefall** (github.com/walidboulanouar/freefall, MIT licence) was built for the Mac. Version 0.3.0 (December 2026) also has a Windows preview with an installer (MSI, not signed). It was read, not run. From its code came the ideas of a first window without a wall of text, a test of the key before it is used, saying what is sent to whom, and bringing back lost keyboard hooks. Its four modes, screen drawing, per-app notes, routines, instant commands and typing-safety rules were studied and rebuilt here for Windows. No code was copied or run from it. The wake word and "click NAME" follow Opensky (github.com/Abhishek764/opensky, MIT licence).

**NOCA** ([NVIDIA](https://github.com/NVIDIA/NOCA), Apache-2.0) and memory projects, read in December 2026; ideas only, no code copied:

| | NOCA | Freefall | Sky Agent |
|---|---|---|---|
| Takes a long instruction apart | Yes, into requirements | No list of them | Yes, and "do not …" apart from the rest |
| Checks at the end | A second AI without tools must name evidence; the program checks that the evidence exists | Tells the AI to look again | The AI must name a proof for each instruction; the program checks its numbers and quotations |
| If something is not proven | Tries at most twice more, then says so | – | Looks twice more, then marks it ✗ |
| Memory between sentences | Facts of the present work | The last 6 requests, for 30 minutes | A graph: task, place, details, each with its time and the sentence it came from |
| Closed-off computer for its work | Yes | No | No (not wanted) |

The graph follows the design of [Graphiti](https://github.com/getzep/graphiti) (Apache-2.0): a new fact closes the old one instead of erasing it. Graphiti itself needs a database server and several answers of an AI for each sentence. Sky does it with SQLite and rules, at once and without internet. Mem0, Cognee and Letta were compared too.

**Jarvis projects studied in December 2026** (ideas only, no code copied or run): local command routing before any AI, from oweber3/Jarvis (a fork of isair/jarvis; non-commercial licence, so its code could not be used in a product) and ankitjha67/JARVIS; recognising speech at the first pause, from KoljaB/RealtimeSTT (Apache-2.0). For version 0.12: the order commands, memory, AI from [JoyNcoder/Jarvis](https://github.com/JoyNcoder/Jarvis--An-Offline-Voice-Assistant), remembering facts but not moods or secrets from [KaiAnGi/JARVIS](https://github.com/KaiAnGi/JARVIS) and [parziwal007/jarvis-assistant](https://github.com/parziwal007/jarvis-assistant), a speech detector in front of the recogniser from [AndreyLebedenko/jarvis-local](https://github.com/AndreyLebedenko/jarvis-local) (all MIT). The recogniser is sherpa-onnx (Apache-2.0) with the English Moonshine models (MIT) and NVIDIA's Parakeet 110M (CC-BY-4.0).

**Skydive, feature by feature.** Skydive's side is from [OpenAI's announcement](https://openai.com/index/meet-skydive/) and [help page](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows), read on 22 December 2026.

| Skydive | Sky Agent |
|---|---|
| Type or speak, and switch at any time | Yes. Speech in English only |
| Clicks, types, scrolls and moves between apps | Yes, with single instructions and the jobs it knows |
| Starts while you are still speaking | Partly: plain commands about half a second after the last word |
| Watches the whole screen as live video | No. It reads the window in front again before and after each step |
| Changes course when you correct it in the middle of a task | Yes, for corrections it understands: other words, another name, stop |
| Your mouse and keyboard always win; it goes on afterwards | Yes |
| Stop by button or Esc twice | Yes, and by voice |
| Asks before it sends a message or deletes files for good | Yes, and it always waits for your answer |
| Points, circles and writes notes on the screen | Yes: it circles what you name and teaches one step after the other (new, tried on one practice page) |
| Colour of the drawings and speed of the mouse, on request | Yes |
| Standing instructions ("use Outlook for email") | Partly: browser, profile, email program, asking, speaking, notes for single apps |
| Bar at the top, can be moved and made small | Yes |
| Several instructions in one breath | Yes, up to six |
| New tasks of many steps in programs it has never seen | Partly, with the task AI; less surely than Skydive |
| Files, spreadsheets, Word files, slides | Yes, directly instead of by clicking |
| Games, editing pictures and videos, reacting to live video | No. With an online AI that can see, Sky can look at one picture of a window at a time, not at moving ones |
| Research with a written report | Yes, in your own browser tabs |
| Works without internet and without usage limits | Sky Agent does (after the first download). Skydive needs both an account and the internet |

Sky Agent also has things these two pages do not mention: background mode, dry run, routines, deleting only its own messages, and checking after every "sent", "deleted" and "closed".

**Still different from Skydive:**
- Skydive listens and acts continuously. Sky Agent acts at a pause: plain commands after about half a second, the rest after 0.8 seconds.
- Skydive watches the screen live. Sky Agent reads the window's controls and, where there are none, the words in the picture, which keeps it light enough for weak laptops.
- Skydive's own model can do far more tasks it has never seen. Sky Agent is quick at the jobs it knows (messages, emails, tabs, windows, research) and is less sure with new ones, above all with the open-source model. In return it is private, free to run and has no limit.

## Known limits

- **Background mode in browsers:** Chrome and Edge stop updating a page that is completely covered, so such a window appears for about half a second per step, without taking your keyboard. Leave any corner of it visible and it stays put. Opening an app or a page also comes to the front for a moment, up to about 3 seconds for a slow page.
- **Background mode cannot** use shortcuts (Ctrl+…), right-click, drag, or press Enter in a browser. It says so, and you can switch to Drive mode.
- In apps that don't expose UI Automation (some games and custom-drawn apps) it can click words it reads off the picture, but not symbols without words. With an online AI that can see, it may send a picture of that one window (it asks first; Settings → Tasks → Pictures).
- **Hearing:** in tests with two Indian-English computer voices on a web page it had not seen before, 22 of 28 instructions were carried out right (version 0.8: 5). Two real recordings were replayed on practice pages (version 0.12): 12 of 12 instructions of the first and 17 of 18 of the second were handled, some after a question. The one that failed was a contact's name that both recognisers misheard. Names and dictated words are misheard most.
- **Seeing the screen:** on two practice pages it had not seen before, with boxes and buttons that have no names, 13 and then 18 of 20 instructions were right at the first try; after improving the rules all 40 were. (The last repeat on the finished version could not be finished: the test browser showed blank pages.) If the thing you name is not on the screen and only sounds a little like a website or folder, Sky asks instead of opening it. Sometimes a browser does not tell what is on its page. Then Sky reads the words off the picture and can click them, but it cannot see boxes to type in and misses very small words. It does not understand photos or drawings.
- **"I'll just …" and "remove …":** 30 new sentences, 28 right at the first try. Spoken by three computer voices, 324 of 333 of the new sentences were understood; one put misheard words into a box, none sent or closed anything without asking.
- **Talk or instruction:** of 61 new sentences 60 were sorted right at the first try, of a second set of 53 it was 48 (then the rules were improved). Spoken by three computer voices with a little noise, the first set gave 180 of 183.
- **Quiet voices and noise:** played at a quarter of the usual loudness, all 12 test sentences were caught in a quiet room and with a soft fan; the old way caught 0 and 1. Next to loud typing or music, a very quiet voice is still missed about half the time.
- **The small AI** is good for short talk. Its jokes are weak, and its explanations are sometimes wrong. That is the price of an AI that runs on any laptop.
- **Emails:** the To, Cc, Bcc and subject lines were tried on an imitation of a mail page, also with two drafts open, not yet in the real Gmail or Outlook.
- **Messages** know the layout of WhatsApp Web. Telegram, Instagram, Messenger, Teams, Slack and Discord use the same steps but were not tried. Writing to a number that is not in your contacts is not built in. Emails have no attachments yet.
- Typing runs at about 40 characters per second. Real key presses are used because they are reliable in every app.
- It cannot see or click on a second monitor's apps unless that window is the one in front.
