# Launching this as a product

## How it is built

```
customer's laptop                                      your server
installer, 20 MB                             --->      checks the activation key and the plan
downloads its AI once (GitHub, Hugging Face)           free trial, plans   <---->  Razorpay
everything is understood and written here
        +--- pays on Razorpay's own page (card or UPI Autopay) ---->  reports each payment
```

**The AI runs on the customer's laptop** (since version 0.8), so it costs you nothing per customer, has no limit, and voice and screen stay private. The online AI is switched off in `skyagent/product.py`; the server can still serve it if you switch it on again.

What a laptop needs: 64-bit Windows 10 (1809 or newer) or 11, about 1 GB of free disk, and best 8 GB of memory. The offline AI takes about 1 GB of memory while it works and gives it back after 10 minutes; plain commands do without it. The first start downloads 590 to 780 MB. Measured on this PC: summary of a page 1 to 5 seconds, research over 5 pages about 1 minute. **On a weak laptop the texts will take several times longer; that has not been measured**, nor has Windows 10 or an ARM laptop been tried.

## Steps

1. **Choose a name.** The US company Skypoint already sells "skyAgent™", and Skydive is OpenAI's. Pick another name and have it checked against the trademark register.
2. **Paid AI access is not needed** while the online AI is off. If you switch it on later: free NVIDIA, Gemini and Groq keys must not be used for customers. The Nemotron model that Sky can use for longer tasks is also sold by paid services; price lists from late 2026 named about $0.10 to $0.30 for a million words in and $0.40 to $0.90 for a million out (not checked with the services themselves). Sky's own server would have to pass the requests on; that is not built yet for longer tasks. Groq's paid agreement says "not for consumer use" (ask them in writing), and Gemini needs a project with billing and allows no apps for under-18s.
3. **Think about the downloads.** The AI comes from GitHub and Hugging Face, at fixed versions and with a checksum. That is fine for a start; with many customers, put the two files on your own storage and change the addresses in `skyagent/brain.py`.
4. **Decide the plans** in `server/services.json`: 7 days free, Basic ₹399 (1 laptop) and Pro ₹999 (3 laptops) a month. These prices are my proposal from the time when the AI cost money. Without that cost you can go lower; since the program runs on the laptop, also think about a yearly or one-time price.
5. **Put the server online.** `server/Dockerfile` works with any host that runs containers and gives you https. Keep `/data` on a permanent disk (one server only; it uses SQLite). Build from this folder: `docker build -f server/Dockerfile .`
6. **Switch on payments** (see "Taking payments").
7. **Make the customer version:** copy `skyagent/product.example.json` to `skyagent/product.json`, fill it in, and run `build_tools\build.ps1`. The installer appears in `dist\`. Without that file you get the version without accounts, which anybody can use for free.
8. **Avoid the Windows warning.** An unsigned installer shows a strong SmartScreen warning.
   - **Microsoft Store as an MSIX package (best):** Microsoft signs it for free, there is no warning, and registration is free. The MSIX package still has to be made; it needs the identity you get after registering.
   - Outside the Store: a certificate for about $150 to 300 a year. Warnings fade only after many downloads. Microsoft's cheaper signing service is not offered to individuals in India.
9. **Write a privacy policy and terms of use, with a lawyer.** With the offline AI this is much simpler: voice, screen and texts stay on the laptop. The app sends your server the activation key and a code for the PC, so that the trial is used once and laptops can be counted; the code is a hash and says nothing about the PC. The terms also need your rules for refunds. India's data protection law (DPDP Act) and, for customers in Europe, the GDPR apply.
10. **Test with 10 to 20 people** on different laptops before taking money.

## What the customer sees

1. Installs the app and ticks that they accept the terms and the privacy policy.
2. Clicks **Start my free trial**: 7 days, once per PC, no card. Or enters an activation key.
3. Under **⋯ → Settings → Account**: the plan, the days left, buttons to buy a plan or cancel it, and "Copy the key" for a second laptop.
4. The app asks your server at the start and every 6 hours whether the plan is running. Without internet it goes on for 7 days. When the plan has ended, it says so and shows the plans. Somebody who knows how to change programs can get around this check; that is true for every program that runs offline.

## Taking payments

Razorpay takes cards and UPI Autopay. Your server never sees a card or UPI number.

1. Open a Razorpay account, finish its identity check (KYC) and ask for **Subscriptions** to be switched on. I cannot do this for you.
2. Start with its **test mode**. On the server, set the secrets `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` and `RAZORPAY_WEBHOOK_SECRET` (a long random text you choose). Never put them into a file or a chat.
3. Run `python -m server.admin sell` once. It makes the plans at Razorpay and prints the plan numbers to write into `server/services.json`.
4. At Razorpay, add the webhook `https://your-server/v1/razorpay` with the same secret and the events `subscription.charged`, `subscription.cancelled`, `subscription.completed` and `subscription.halted`.
5. Pay once in test mode, look at the Account page, cancel, then do the same with the live keys and a small real payment.

Without these secrets the app simply shows no buy buttons, and you hand out keys yourself.

- A payment gives time until the end of the paid month plus 3 days, because Razorpay tries a failed payment again.
- Changing the plan ends the old subscription once the new one is paid.
- **Refunds are made by hand** on Razorpay's website, then `python -m server.admin stop 3`.
- Recurring payments up to ₹15,000 need the customer's extra confirmation only the first time (RBI rules of April 2026).

## Looking after customers

| Command | What it does |
|---|---|
| `python -m server.admin list` | Customers, their use and what it cost |
| `python -m server.admin new trial "Asha"` | Makes a key by hand |
| `python -m server.admin newkey 3` | A new key for somebody who lost theirs |
| `python -m server.admin renew 3 31` | 31 more days |
| `python -m server.admin plan 3 pro` | Another plan |
| `python -m server.admin stop 3` / `start 3` | Switches a key off or on |
| `python -m server.admin devices 3` | Lets them move to a new laptop |
| `python -m server.admin payment sub_abc` | Whose Razorpay subscription is this? |

## What it costs you

With the offline AI there is **no cost per customer** except Razorpay's fee and a small server that only checks keys and payments. What is left of a plan, with 18% GST inside the price and about 3.4% for Razorpay (check both with your accountant):

| Plan | Price | Left after GST and fees |
|---|---|---|
| Basic | ₹399 | about ₹324 |
| Pro | ₹999 | about ₹812 |

For comparison: ChatGPT Go and Google AI Plus cost ₹399 a month in India, Wispr Flow $15. OpenAI includes Skydive in its Pro plans from $100 a month. **Be honest in your advertising:** Skydive's large model can do tasks it has never seen; this one is good at the jobs it knows, private and without limits.

Limits already in the server (the first three matter only with the online AI): dollars per day for each customer, dollars per day for everyone together (`all_customers_dollars_per_day`, now $5; raise it as you grow), requests per minute, devices per key, one trial per PC, 3 trials a day from one internet address and 50 a day altogether (`trials_per_day`).

## Not made yet

- Sending the key by email. A customer whose laptop breaks has to write to you, unless they copied the key.
- Payments from outside India (the prices are in rupees; ask Razorpay what it needs for other countries).
- Invoices with your GST number: switch them on at Razorpay or ask your accountant.
- Screens in Hindi and other languages. The offline speech recognition knows only English.
- Reports of crashes from customers' laptops.
- A website.

## Updates

The program updates itself: it looks twice a day, downloads a new version quietly and installs it when the user quits or starts it the next time. It trusts only what you signed. (From the Microsoft Store, the Store does it instead.)

**Once, before the first customer** (a copy given out before this can never update itself):

1. On your own PC, in this folder: `.\.venv\Scripts\python.exe build_tools\release.py key`. It writes the secret key into a file in your user folder and the public one into `skyagent\update_keys.txt`.
2. On GitHub: Settings → Secrets and variables → Actions → New repository secret. Name `UPDATE_KEY`, and paste the secret key. Never send it to anybody, and to no AI.
3. Keep a copy in a password manager and delete the file. **If you lose it, no installed copy can be updated any more. If somebody steals it, they can put a program on your customers' PCs.**
4. Commit `skyagent\update_keys.txt` and bring everything to the branch `main`. The workflow "Release" shows its button only from there.
5. For the customer version, save the content of your `product.json` as the secret `PRODUCT_JSON`. Without it the version without accounts is built.

**For each new version:**

1. Raise `VERSION` in `skyagent/product.py` (0.16.0 → 0.16.1).
2. Actions → Release → Run workflow. Write what is new; users read it. It runs the tests, builds, installs it once, signs it and makes a **draft**.
3. Under Releases, download the installer of the draft and try it. Then "Publish release", with "Set as the latest release" ticked. From that moment customers get it.

**Something is wrong with a version?** Going back is not possible, on purpose. Publish the good code again with a higher number.

The files must be open to everybody, so this repository has to stay public, or you put `update.json` and the installer on your own https address: name it under `updates` in `product.json` before the first customer.

## Before each release

```powershell
.\.venv\Scripts\python.exe -m unittest discover -t . -s tests
.\.venv\Scripts\python.exe -m unittest discover -t . -s server\tests
```
