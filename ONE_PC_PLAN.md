# Plan: stay with one PC, and search only when asked

Branch: `feat/one-pc`, from `main` at `5a542cb` (protocol 1.8).
Status (2027-01-01): **O1 to O7 built and installed on the tablet; most checks in §6 passed, see §9
for the results and what is open.** Written on the Windows laptop from reading the code, built on
the Ubuntu PC.
It changes the Android app, the shared host code, and the Ubuntu window. The Windows window is
changed on `feat/windows` (its `WINDOWS_PLAN.md` §12), which then merges this branch.

## 1. Goal

1. The tablet belongs to **one PC, the one chosen on the tablet**. Restarting, refreshing, or
   turning on any other PC never moves it. If the chosen PC is away, the tablet waits for it.
2. Nothing searches all the time: not the app, not the Ubuntu window, not the Windows window.
   A search starts with a button and ends by itself.

## 2. Why it switches today

| Where | What happens |
|---|---|
| `ConnectPlan.steps` | Tries **every** paired PC with "Connect automatically" on, which is the default. When the PC in use restarts, the next one that answers gets the tablet |
| `PadBridgeService.chosen` | The user's choice is kept in memory only, and `onState` clears it as soon as something connects. So the choice is forgotten exactly when it is needed |
| `ConnectPlan`, first step | The cable is offered to all PCs at once, so a PC that is plugged in and restarts also takes the tablet |
| `PcAsk.pcToConnect` | While the tablet is between two connections, a PC can call it over without a question on the tablet |

Example: the tablet uses PC A, and A restarts. The app tries A, gets no answer, tries B, and
stays with B. When A is back, nothing returns, because a working connection is never left.

## 3. One chosen PC

- `PcStore` keeps one more value: `selected`, the key ID of the chosen PC. It survives app
  updates, restarts, and reboots.
- `ConnectPlan.steps` returns steps for the selected PC only: the cable, where it announces
  itself, its last address. No other PC is ever in the list.

| Event | The selected PC |
|---|---|
| Connect is tapped for a PC on the tablet | That PC, at once, even if it does not answer yet |
| A code is confirmed on the tablet while pairing | The new PC |
| Pairing over USB, which is started on the PC | The new PC only if none was selected; otherwise unchanged |
| The PC restarts, sleeps, or leaves the network | Unchanged; the app waits and tries again |
| Disconnect, on the tablet or on the PC | Unchanged, but the app stays disconnected as today |
| The selected PC is forgotten | None. The app shows the list; it does not pick another |
| Update from an older app | The PC used last among those with "Connect automatically" on |

- While it waits, the app says "Waiting for kaustav" with a button **Choose another PC**, not
  "Looking for the PC".
- "Connect automatically" in the PC's menu goes away: the chosen PC is the one that connects.
  The stored `auto` value is still read for the update above.
- **Connect clicked on a PC:** if that PC is the selected one, the app connects. If it is another
  one, the tablet asks "Use B instead of A?", and only Yes selects it. Without an answer
  nothing changes.
- A PC older than protocol 1.8 does not say who it is, so over a cable only the selected PC's key
  is tried on it. That can fail, and must not loop fast: keep the wait after `auth_failed`.

## 4. Search only when asked

| Today | Change |
|---|---|
| App, `finder`: runs whenever there is no connection, also in the background | Runs on the Devices page after **Search** is tapped, for 30 s, then stops |
| App, `asks`: runs while the app is on screen | Runs only while the app is on screen **and** is not connected or shows Devices |
| Ubuntu window, `NearbyBrowser`: runs while Devices is visible, which is the first page | Runs after **Search** is clicked, for 30 s, then stops. Also stops when the page is hidden |
| Windows window: the same | The same, on `feat/windows` |

- After a search the results stay listed until the page is left, and the button says **Search
  again**. The spinner is shown only while a search runs. Connecting or pairing ends it.
- `NearbyBrowser.stop` clears what it found, so the page must keep its own copy.
- Paired devices that are not connected get a **Connect** button even if no search saw them, when
  their `device_id` is known. Today the button needs a search first, so it would disappear.
- **One short exception, so that the chosen PC is still found after its address changed:** if its
  last address fails twice, the app looks for that one PC for at most 10 s, without showing a
  search. At most once a minute, only while the app is on screen, and again at once after a change
  of network. Without this a new address from the router would mean pairing again.
- The announcements stay (`_padbridge._tcp` while Wireless is on, `_padbridge-app._tcp` while the
  app runs). They do not search, and without them the other side's Search would find nothing.
  The multicast lock is held only during a search or while `asks` runs.
- `find_adb_port` for the second screen is already limited in time and stays.

## 5. Steps and commits

One commit per row with its tests, after `make check`. Push after each, so that the Windows
session can merge it.

| Step | Commit | Done when |
|---|---|---|
| O1 | `feat(protocol): a PC may only ask to be chosen` | `PROTOCOL.md` §1.2 says: `do=connect` connects to the selected host; for another paired host the app asks its user. Messages and the version (1.8) stay the same |
| O2 | `feat(android): stay with the chosen PC` | §3. `ConnectPlanTest` proves that no other PC is ever in the steps: with the chosen PC away, with another one visible, and with another one on the cable |
| O3 | `feat(android): ask before changing the PC` | The question, and "Waiting for …" with Choose another PC |
| O4 | `feat(android): search only when asked` | §4 for the app, with the time limits unit-tested without real waiting |
| O5 | `feat(host): a search that ends by itself` | Shared, without GTK or Qt: a small `Search` (idle, searching, finished; 30 s; keeps the results), `search_hint` for the three states, and the Connect wait raised from 12 to 30 s for the tablet's question, with `COMMAND_TIMEOUT` above it. Tests run on Linux and Windows |
| O6 | `feat(gui): search button on the Devices page` | §4 for the Ubuntu window, usable by keyboard and at 360 px |
| O7 | `docs: one chosen PC` | README, and `UI_PLAN.md` §4 and D-2 point here |

Shared files (`app.py`, `control.py`, `nearby.py`, `gui/text.py`) have small differences on
`feat/windows`. Keep changes in them small, do O5 early, and do not reformat them.

## 6. Checks on the real tablet

With both PCs on, Wireless on, and the tablet paired with both:

1. Choose A. Restart PadBridge on A 10 times: the tablet returns to A each time, never to B.
2. Choose A. Restart B 5 times, and log in again on B: nothing happens on the tablet.
3. Choose A and turn it off: after 5 minutes the tablet still waits, and returns when A is back.
4. The same as 1 with the cable in B and A on Wi-Fi.
5. Choose B on the tablet: it changes within 5 s and then stays with B.
6. Connect clicked on B while the tablet waits for A: the question appears; No keeps A.
7. Restart the tablet: it goes to the PC chosen before.
8. Give A another address (reconnect with another DHCP lease): the tablet finds it again.
9. Leave every window open for 5 minutes: `avahi-browse`/`tcpdump port 5353` show no repeated
   queries from PadBridge after the 30 s.

Install with the same signing key as today's app, over it. Never uninstall it: that would
delete its pairings.

## 7. Risks

| Risk | Answer |
|---|---|
| The chosen PC is gone for good and the tablet seems broken | "Waiting for …" always names the PC and offers another |
| The update selects the wrong PC | It takes the last one used; one tap changes it |
| Android reports nothing during the first seconds of a short search | 30 s for the user's search; the 10 s lookup is tried again after a minute |
| Both branches change the same shared file | O5 first on this branch, then `feat/windows` merges before it starts its own part |

## 8. Decisions, with the default I will use

1. Clicking Connect on another PC asks on the tablet. The alternative is to ignore it. Default: ask.
2. Search lasts 30 s. Default: yes.
3. Pairing over USB does not change the chosen PC. Default: yes.

## 9. Results (2027-01-01)

Built as planned. `make check` passed before every commit. A test first showed the bug
(`expected:<[pc2]> but was:<[pc2, pc1]>`) and then the fix.

**Found while building, and fixed in O2:** a PC older than protocol 1.8 on the cable does not say who
it is. After refusing the chosen PC's key it kept the app from trying Wi-Fi, and it would have pulled
a working Wi-Fi session to the cable again and again.

**Different from the plan:** the button in the Ubuntu window stays in place and says **Stop** during a
search, so that the keyboard focus is not lost.

Checks on the tablet. ZBook is this Ubuntu PC (cable and Wi-Fi), kaustav the Windows PC (Wi-Fi):

| Check | Result |
|---|---|
| 1. ZBook chosen, its host restarted 10 times | Passed: back after 1.1-1.2 s each time, no connection to kaustav, which was on |
| 2. Another PC restarts | Passed with the roles swapped: kaustav chosen, ZBook restarted 5 times with the cable in it. One unbroken connection to kaustav, none to ZBook. **Open:** restart kaustav, and log in again there, while ZBook is chosen |
| 3. ZBook chosen and off for 5 minutes | Passed for a stopped host: only ZBook was tried, "Waiting for ZBook" was shown, and it was back 1.3 s after the start. The PC itself was not turned off |
| 4. Cable in the other PC | The half above passed. **Open:** the chosen PC on Wi-Fi restarts 10 times |
| 5. Choose the other PC on the tablet | It changed to kaustav after a tap and stayed there. The time was **not measured** |
| 6. Connect clicked on the other PC | The question "Use kaustav instead of ZBook?" appeared, for a request that ZBook sent with kaustav's ID. **Not tested on the tablet:** the answer No (unit-tested only), and a real click on kaustav |
| 7. Restart the tablet | Only the app was stopped and started: it went to the chosen PC. **Open:** a restart of the tablet |
| 8. Another address for the chosen PC | **Not tested** on the tablet, only in unit tests. The short lookup was seen on the network: three questions, once a minute |
| 9. No repeated searches | See below |

Questions on the network (mDNS), recorded on ZBook:

- App, after Search: the last one within the 30 s.
- App, while it waits or shows Devices: `_padbridge-ask._tcp` every 20 s, as §4 allows. So check 9 as
  written is **not met** while the app is on one of these pages; it listens for a PC's request.
  While it is connected and shows another page it should ask nothing: a recording of 50 s was silent,
  but the tablet was unplugged by then, so what it showed is **not confirmed**.
- Ubuntu window: none before Search was clicked, the last one 15 s after it, none after the 30 s.

Not tested: pairing with a new PC after this change, and the phone size of the new pages on a device.

Known, and older than this plan: when the host starts and the tablet is on its cable, it opens the
PadBridge app on the tablet. The app then stays with its chosen PC, but comes to the front.
