# Changelog

Two version numbers move independently:

* **the bot** (`vyron.__version__`) — user-facing: commands, playback, the Mini App;
* **the API** (`API_VERSION`) — the contract at `/v1`, documented live at `/v1/docs`.

## Bot

### 1.10.33 — 2026-11-05

**The callback router was rewritten.** Every button the bot draws eventually
lands in `vyron/modules/callbacks.py`, and that file had grown into one
`_dispatch()` function of 995 lines holding **48 `if action == …` branches** and
111 `return`s. Adding a button meant editing the middle of the biggest function
in the codebase, and a missing `return` silently made the next branch run too —
the failure mode behind more than one dead button.

It is now a dictionary:

* one `async def _on_<action>(tap)` per button — 46 of them, each the size of
  what it does;
* `HANDLERS: dict[str, Handler]` maps an action to its handler; `_dispatch()` is
  40 lines, resolves the player and the chat's state once, and calls the handler;
* a `Tap` dataclass carries the client, query, chat, action and the resolved
  player/state, so no handler re-reads `runtime.player` or re-checks the boot;
* a button nobody handles is still acknowledged (`HANDLERS.get()` → `None`) — the
  old fall-through that left taps dead is impossible to write now.

The gates that must be first are now explicit and named, in the same order as
before: `_authorized()` (control verbs need an admin), `_OWNED_ELSEWHERE`
(`logs`/`unblock` belong to their own routers — a second ack makes Telegram
reject both), `_PRE_PLAYER` (`captcha`, owner tokens, API keys and the group
panel work while the player boots), `_NEEDS_CATALOG` (only handlers that print a
translated string pay for the i18n read).

Two real bugs surfaced while lifting the bodies: `v:fx` called `chatcfg` without
importing it (every tap raised `NameError` and answered "Something went wrong"),
and `v:admin` fell through with no trailing `return`. Both are fixed.

`tests/test_callbacks.py` now also pins the shape: the dispatcher stays under 60
lines, no handler passes 140, the action chain cannot grow back, and every
handler the module defines must be routed to.

### 1.10.32 — 2026-11-05

**The Mini App's stylesheet was rewritten.** It had reached 3,777 lines through
five generations of *appending*: three different `:root` blocks, `.app`
declared four times, `.lr-foot` three, 87 selectors duplicated outright. The
browser silently applied the last of each and threw the rest away, which is how
a designed app ends up looking like nothing in particular — and why tuning one
value often did nothing at all.

The rewrite keeps the declarations that were actually winning (last-wins, as
the browser resolved them), groups the media queries by condition instead of
scattering them through the file, drops rules nothing references, and replaces
the tokens with one coherent set. That last part fixed a concrete bug: the final
`:root` set `--accent` to mint while `--accent-rgb` stayed violet, so every
tinted surface — chips, glows, focus rings — was violet while every accent fill
was mint. Every accent preset now sets the hex, its channels and its ink
together.

Two more things the rewrite surfaced:

* the room stage was sized as `100dvh − head − foot − 330px`, and 330 px was
  only true on a 390 px phone — on a smaller handset the artwork ran underneath
  the controls. It now subtracts a `clamp()` of the chrome that is really there.
* `--motion` was referenced nowhere: the reduced-motion preference worked only
  because of a global `!important` catch-all, so any rule written after it kept
  animating. The token now exists, defaults to 1, and the media query sets it
  to 0.

**A test keeps it that way.** `src/lib/styles.test.ts` reads the sheet and fails
on a second top-level `:root`, on any selector declared twice in the same
at-rule context, on an accent whose channels do not describe it, on a tinted
colour without its `-rgb` twin, and on the file growing past 1,400 lines. It was
written *after* the rot and immediately found 87 duplicates the first rewrite
missed.

### 1.10.31 — 2026-11-05

**The Mini App follows a voice chat live.** Until now the app described a room
by asking for one document every five seconds. That is the wrong instrument for
a player: a poll can only say where the room *was* when the request left, so the
playhead arrived already a round trip stale and had to snap forward on every
answer.

`/ws/room?chat_id=…` is a socket per room (`vyron/web/live.py`). It carries
three kinds of message, each with one job: `state` when something actually
changed (track, queue, volume, loop, effects, who is listening), `sync` once a
second while a track plays — a timestamped position, nothing more — and `event`
when something happened, derived from the state diff so a bot command, a button
and an app tap produce the same line. The client keeps the offset between its
clock and the server's from the fastest `ping`/`pong` pair it has seen, advances
the playhead itself in between, and corrects instead of jumping. One ticker per
room is shared by every socket in it and stops shortly after the last one
leaves.

**A tap is a request, never an instruction.** The socket never trusts a client's
idea of the room: a control runs against the player, and the room's own ticker
re-broadcasts the result to everybody — including the person who tapped. A
listener who is not the owner, an admin of that chat, or holding a token minted
for it is told `denied` instead of being silently ignored.

**Lyrics are the room's, not the phone's.** A third deck tab shows the words,
and the line that lights up is the one at the *room's* second — the same word
highlighted on every screen in the call, because it is driven by the socket's
clock rather than a local `<audio>` element. It follows the song only while
nobody is reading (a manual scroll buys four seconds of peace), blank LRC lines
draw as short bars instead of a wall of empty rows, tapping a line seeks the
room for those allowed to, and a track with no words says so rather than
spinning forever — which is exactly the bug the first test caught.

**The queue can be reordered by hand.** A grip on each row drags it: the list
reorders under the finger (a local preview, the same remove-then-insert rule the
server uses), one `move` request confirms it on release, and dropping a row
where it started sends nothing at all. The grip is deliberately the *only*
draggable part — the rest of the row is a large "play this now" button, and a
long-press that also started a drag would make the deck impossible to scroll.
A malformed or stale drag is refused rather than half-applied.

**A song can be asked for from inside the room.** The deck could play, skip,
reorder and drop what the chat had queued, but it could not *add* anything: a
listener who wanted the next song still had to leave the app and type `/play` in
the group. The socket now takes a `request` message — the same search and
enqueue `/play` performs, with the listener as the requester — and answers with
a `toast` the room's own words ("Added Gerua at #4"), so the deck never has to
guess where the song went.

Anyone in the room may ask, exactly as anyone in the group may `/play`: a
request is not destructive the way pause or stop is. It does need an identity,
because a song has a requester, so an anonymous socket is refused with a reason
rather than silently. Requests are limited to one every three seconds per
socket — each one is a yt-dlp search, which is the most expensive thing a
stranger could ask this process to do in a loop. Enqueue's own answers (queue
full, duplicate) are reported instead of second-guessed.

**Queue rows are controls, not labels.** A tap starts that track now (the same
jump the bot's own "play next" does) and the cross drops it; both are hidden for
a listener who cannot drive the room, so the list never offers a tap it would
refuse. A tapped row stays dimmed until the room's own state lands, which stops
the deck showing the old order for a beat after the room has already moved on. A
row that has moved is refused rather than guessed at.

**You land in the room you are already in.** Opening Rooms used to mean finding
the row again in a grid; if this phone is attached to a chat, or the URL carries
`#room=-100…` from a link pasted in the group, that room opens directly. It
happens once per visit: closing it means the user meant it.

**Rooms are a player now, not a list.** Tapping a room in the app opens a screen
built the way a phone expects: a bar that says where you are, artwork that is
square for audio and 16:9 for video, a scrubbable playhead drawn from the live
clock, transport (pause, skip, loop, volume, radio, effects), a deck that tabs
between **Up next** and **who is listening**, and a quiet activity line. The
header is measured with a `ResizeObserver` rather than assumed, so the stage is
exactly the space left over on any phone; on a wide screen the deck moves beside
the artwork. Seek is optimistic for the length of one round trip and then defers
to the room. There is also an optional **listen here** mode that plays the same
stream in the app and nudges itself back to the room's clock when it drifts more
than a second and a half.

**Downloads choose tracks that actually play.** The format selector now excludes
E-AC-3/AC-3 surround audio (`DECODABLE`), which downloads cleanly and plays as
*silence* in Telegram calls, `<audio>` and most webviews; audio is sorted AAC
first, then bitrate, so an Opus/WebM stream cannot win a tie it only plays on
iOS 17.4+. Video picks H.264/AAC inside the requested height with a sort list
that prefers MP4. Both keep a decodable fallback chain, so a catalogue that
declares no `acodec` degrades instead of failing.

**"Sign in to confirm you're not a bot" is waited out, not retried.** That
message is an IP throttle, not a broken extraction, so the ladder now backs off
(2 s, then 6 s, at most twice) and says so on the progress line, instead of
burning every client and failing.

**A rebuild of the Mini App no longer deletes its own artwork.** `npm run build`
empties `webapp/dist`, and the brand images only existed in the built output:
every rebuild silently removed the avatar, the icons the manifest points at and
the start/room art. They live in `frontend/public/brand` now, and the HTML uses
`%BASE_URL%` so the URLs stay under `/app/static/` instead of being patched by
hand.

### 1.10.26 — 2026-10-31

**`cards.py` was a `SyntaxError`, so no card had ever been sent.** A stray `,,`
in the help table made the module unparseable: every handler that posts a Rich
card raised `ImportError` the moment it was called, which is most of the bot.
The suite died at *collection* on the same character, so there was no red test
pointing at a handler — and nothing in it had ever executed a card builder to
notice. Six nested same-quote f-strings in the same file were also Python
3.12-only syntax, so even with the comma fixed the module would not load on
3.11 while the deploy targets 3.12.

**`/play` crashed before it searched.** The working card is called with a query,
a stage and a label; the builder only accepted a headline, so every `/play`
raised `TypeError` at the first `working_card(...)`. It now takes both shapes:
the old title-and-sentence one five commands still use, and `/play`'s live one —
including the promise "this card updates itself", which is only printed when a
ticker is actually going to edit it.

**The group `/start` card and the API-key panel referenced functions that never
existed.** `GROUP_NEEDS` was unpacked but never defined (so `/start` in a group
died), and the key cards called `_scope_chips`, `_expiry_state` and `_ago` —
none of which were ever written. They exist now, and a revoked or expired key
no longer gets a Revoke button that could not change anything.

**A finished queue posted a card that was never written.** `player.stop()` calls
`cards.queue_finished_card(...)`, which did not exist: the assistant left the
voice chat and the last thing in the chat was a poster claiming it was still
streaming. The card says the session ended, that the assistant has left, and
offers **Play again** / **Radio**.

**Four buttons did nothing.** `/doctor` and `/ping` grew a Refresh button, the
now-playing card a heart, and the settings card a Volume button — the router
acknowledged each tap and fell through. All four do their job now, and a test
walks every `v:` action a card can emit against the actions the router handles,
so the next dead button fails the build instead of the user.

**Background tasks could be collected before they ran.** `asyncio` keeps only a
weak reference to a task, and three `create_task(...)` calls dropped theirs —
including the boot cookie refresh and every log delivery. `utils.helpers.spawn`
holds the reference and logs a failure instead of losing it.

**Importing the preview tool opened the API.** `vyron/tools/preview.py` set
`MUSIC_API_OPEN=true` and `WEBAPP_ALLOW_ANON=true` at *import* time, so any
process that mentioned the module ran keyless and anonymous. The defaults are
now applied when the preview actually starts.

**Smaller, but user-visible:** lyrics always said "no lyrics found" (the card
read `lyrics.text`; the result carries `plain`/`synced`); the download card
printed yt-dlp's own progress text into the markup unescaped, so a filename with
`<` broke the card; a download at 0% drew a bar that read as a stall; headings
were mixed-case (`Nᴏᴡ Sᴛʀᴇᴀᴍɪɴɢ`) beside every all-small-caps card; the picker
numbered its winner *and* repeated it as row 1; `queue_card` reported "page 0/0";
the settings card had no poster switch, no volume and printed the language code
instead of its name; the player panel printed a `<table>` into the classic lane,
which Telegram cannot parse; `/playforce` and `/forceplay` came back although
they were deliberately removed, and `/playlist` answered with hand-built markup
instead of a card.

988 tests, plain and shuffled (`--randomly-seed=1,2,3`).

### 1.10.25 — 2026-10-25

**A test that could only run in one module layout.** `tests/test_vplay.py`
imported its sibling as `tests.test_commands`, which works only while the
repository wins the name `tests` against any installed package that ships one.
The CI job on Python 3.11 lost that race and failed on an *import* — red for a
week of green local runs, and for a reason that had nothing to do with the
code under test. The helper is now loaded from its file, so the test asserts
what it meant to assert in any environment.

970 backend tests, plain and shuffled.

### 1.10.24 — 2026-10-25

**Nineteen languages, named in their own scripts.** The catalog shipped four
(English, हिन्दी, മലയാളം, ਪੰਜਾਬੀ) and sixteen keys; it now ships eighteen
translations on top of English — বাংলা, தமிழ், తెలుగు, ಕನ್ನಡ, मराठी, ગુજરાતી, اردو,
العربية, Español, Français, Deutsch, Português, Русский, Bahasa Indonesia and
Türkçe — every one of them complete: the tests refuse a catalog that is missing
a key or that drops a `{placeholder}` from its English sentence, because a
half translation renders `{count}` at the listener and nobody notices until it
is in a group.

**The picker pages.** Nineteen buttons in one card is not a picker, it is a
wall — so it shows four languages and two arrows, which is exactly six
buttons, and it opens on the page the current language is on so the ✅ is in
the first card you see. The body says `page 2/5 · 19 languages` and the footer
reminds you that `/setlang <code>` skips the tapping. `/language` also accepts
a page and `/setlang` still validates against real catalogs.

**`np.live` never existed.** The now-playing caption asked the catalog for
`np.live`, which was in no catalog at all — so every chat, in every language,
printed the literal string `np.live` where the LIVE badge belongs. It is a real
key now, translated everywhere, and a test asserts no catalog renders a key
instead of a word.

**The Mini App can change it.** `/api/state` carries the chat's language and
the full list (with `rtl` flags), and a new `language` action writes the same
per-chat setting the command writes — owner-only in a group, anyone in a DM.
The profile page shows the languages as a grid of native names, right-to-left
scripts set their own direction, and the choice takes effect on the next poll.

**Every translation is a file.** The three in-code catalogs became
`vyron/locales/*.json`, so adding a language is one file and no Python: the
documented path and the real path are now the same one.

970 backend tests and 126 frontend tests (`tsc` clean).

### 1.10.23 — 2026-10-25

**A queue stops having gaps.** Between two tracks there used to be a silence the
length of a network round-trip: the first element finished, the app resolved the
next track, and only then did sound come back. The Mini App now prepares the
next track on a *second* element thirty seconds before the current one ends —
real bytes in a real buffer, not the one-byte warm-up it used to do — and swaps
the two at the boundary. With blending off that hand-off is one `play()` on an
element that is already loaded, so the gap is gone entirely. Set a blend of 3,
6 or 12 seconds instead and the next track begins that many seconds *before*
the current one ends — the outgoing one ramps to zero under it — so the two
overlap rather than meet. The incoming side is not faded in: a fade-in that is
waiting on an animation frame is a fade-in that never happens with the screen
locked, and silence is not a crossfade.

Everything that reports state is now element-aware, because there are two
elements: `timeupdate`, `play`, `pause` and `ended` only count when they come
from the one that is audible, otherwise the track fading out would drag the
progress bar backwards. Both elements share the one audio graph (the analyser
and the loudness compressor are attached once, at creation — a media element
source can only ever be built once), so normalising and the visualiser keep
working across a hand-off. A deliberate skip, a jump or a retry cancels any fade
in progress and clears the buffer, because it is a decision that replaces the
one being prepared.

**The songs you keep are actually there when the network is not.** Keeping a
track offline was impossible before: the service worker deliberately never
caches `/api/*`, and the stream URL carries a short-lived token in its query, so
a cached copy would rot within the hour. "Keep on this device" in a track's
sheet now downloads the whole file once, stores it under the *path* (no token),
and the worker serves it — network first, stored copy only when the request
fails — with the `Range` header sliced out of the stored body, because a lone
200 would let the audio element play but never seek. The profile page reports
how many tracks are on the device and can clear them. Anything that carries
state still never touches a cache.

126 frontend tests (`tsc` clean) and 944 backend tests.

### 1.10.22 — 2026-10-25

**The Mini App stops looking like a web page.** The design was already
hand-written, but two things were quietly undoing it: `color-mix()` — which the
whole palette is tinted with — needs Safari 16.2 / Chrome 111, and on anything
older *every* rule that used it was dropped whole, leaving bare text with no
panel fills, chips or glow; and `100dvh`, without which the phone shell
collapses. Both now have plain fallbacks written first, with the modern
syntax layered on top for the browsers that understand it. That single change
is the difference between "designed" and "default HTML" on an older webview —
and Telegram ships a lot of older webviews.

**The room takes the colour of the song.** Every cover is already drawn from a
hash of the track id, so the same hash now tints the interface: the page's
light, the dock's glow, the player's ambience and its backdrop all follow the
artwork, at a third of the strength on a light client. One hash and three CSS
variables per track; nothing re-renders. The player's own duplicate hue
calculation is gone, so the sheet, the dock and the cover cannot disagree.

**The cover flies.** Tapping the dock's artwork now animates *that* picture up
into the full player (View Transitions, with `flushSync` so React commits
inside the snapshot). Browsers without the API, and anyone with reduced motion
enabled, get the old instant swap.

Smaller fixes found while checking the app against itself:

* the rail and boot screens asked for `/brand/avatar.jpg` — an absolute path
  that 404s on a deployment mounted at `/app/`, which is every deployment.
  Both now resolve through `import.meta.env.BASE_URL`;
* the grain overlay is desktop-only: a full-viewport `mix-blend-mode` layer is
  cheap with a spare GPU and expensive on a phone;
* the locked gate gets the real hero artwork instead of an empty panel;
* the service worker's cache name is bumped so a client cannot keep the old
  shell around the new palette.

108 frontend tests (`tsc` clean) and 944 backend tests.

### 1.10.21 — 2026-10-25

**`/vplay` is back, because auto-detection could never replace it.** Every
music video on YouTube carries an audio stream as well, and VYRON decides
"audio or video?" by asking whether there is anything to *listen* to — so a
video request could only ever be answered with the song. `/vplay` forces the
picture for a link, a search result and a replied file, and `/vsong` sends the
video file instead of the MP3. Both are the same handlers as `/play` and
`/song` with one flag flipped, so nothing about them can drift. The *force*
variants (`/playforce`, `/vplayforce`, `/cplayforce`, `/cvplayforce`) stay
removed: cutting into a queue is a settings question, not a command.

**A video request that fell back to disk crashed.** `_is_video_stream(info)`
was checked inside the "resolve gave us a URL" branch, but `info` is only
bound on that branch. When the resolver failed and the disk fallback worked —
exactly what a `/vplay` on a walled host does — the code read an unbound
variable and the whole play raised `UnboundLocalError` instead of starting.
The check now happens after both routes, so a video played from cache or from
a downloaded mp4 keeps its picture, and a catalogue substitution (audio only)
still downgrades to audio instead of asking ntgcalls for a picture that is not
there.

**`/play` no longer goes silent when the voice engine is not up.** A
deployment without a working `STRING_SESSION` used to accept `/play` and do
literally nothing. It now says what is missing and points at `/song`, which
works without the assistant.

**`/song` could leave its card spinning.** A search that raised anything other
than `MediaError` escaped the handler, and the "searching" card stayed on
screen for ever. It now becomes the same honest "nothing for that" card as
every other search failure.

### 1.10.20 — 2026-10-25

**Moderation that takes the message with it.** `/dban`, `/dkick` and `/dwarn`
are the delete-and-act variants every other music bot ships: the message that
earned the action goes first, so a ban is visible instead of leaving the spam
standing above the card that announces it. They are the *same handlers* as
`/ban`, `/kick` and `/warn` — one implementation, so the two names can never
disagree about who gets banned — and a delete that fails (too old, no rights)
never cancels the ban itself.

**`/cpplay` plays a saved playlist where the channel can hear it.** `/pplay`
queues a list in the chat you typed it in; `/cpplay` puts the same list in the
linked channel's voice chat, starting the stream with the first track and
queueing the rest. Without a linked or bound channel it says so and plays
nothing, instead of quietly playing to the wrong room.

Both are in the help card, the bot menu and the comparison table. 934 tests.

### 1.10.19 — 2026-10-25

**A search stops when it has a page, not when it has the sixth result.** The
Render log had `POST /api/search` taking 4.8–6.3 s: four sources were asked
one after another and every one of them had to answer before anything was
shown. Now a search returns as soon as it has half a page (never fewer than
two, never more than asked for) and the rest is left running in the background
for the next keystroke. Same results, a fraction of the wait.

**Every name the other bots use now works here.** Shizu, Videl and Fallen
taught their users `/end`, `/q`, `/next`, `/cleanup`, `/config`, `/rmplaylist`,
`/asspfp`, `/setlang` and thirty more. All 38 of them are **aliases on the
handler that already exists** — `/end` *is* `/stop`, not a second `/stop` that
can drift — so a group that switches bots keeps typing what it knows and gets
the same behaviour, the same card and the same permissions.

**`/setlang <code>` sets it in one message.** The picker is four taps and a
round trip; typing `/setlang es` (or `/language es`) now validates the code
against the shipped catalogues, refuses one that does not exist with the list
of the ones that do, and keeps the admin-only rule intact.

**A working card can no longer outlive its handler.** The card that says
`🔎 SEARCHING … nearly there` is kept alive by a ticker, and the ticker used to
stop after its last stage. If the handler died — one unhandled exception was
enough — the card sat there forever: the bot looked like it was about to play
something and never did. The ticker now ends the card itself, and a search that
raises becomes a real "nothing for that" card instead of a promise.

**A walled server no longer asks YouTube to search.** Every query was spending
six seconds on socket timeouts against an endpoint that was already answering
"you are a bot", then falling back to catalogues that had the answer in one
second. While the wall is known, YouTube's own search endpoints are skipped
entirely, so a search is as fast as the catalogues that can actually play.

**The stream budget counts tracks, not re-requests.** A seek, a pause toggle, a
retry after a 429 — each one counted as a new stream, so one listener on two
songs reached the 30-a-minute limit, got a 429, retried, and was refused again.
The same track is the same stream for fifteen minutes; only a genuinely new
track counts.

**If only the assistant is kicked, the queue is cleared and the group is
told.** The assistant is the account that joins the voice chat. A group that
removed just that account used to keep a queue that could never play again:
every track timed out, ten seconds at a time, and nothing ever said why.
That removal is now recognised for what it is — playback stops, the queue is
dropped and one card explains what an admin has to add back.

### 1.10.18 — 2026-10-25

**A walled deployment stops re-proving the wall on every track.** The Render log
showed the same shape four times over: the IP is refused, so each track walked
two yt-dlp clients (~15 s of socket timeouts), gave up, and *then* asked a mirror
that answered in one second. While the wall is known, the two lanes that can
actually succeed — somebody else's resolver (same video, signed URL) and a
catalogue copy (same song, its own audio) — are now asked **together**, and the
first real answer wins. The yt-dlp ladder still runs if both fail, but it is no
longer the default path on a blocked host. A tap that took 15 s resolves in one
or two.

**A search stops when it has a page, not when it has the sixth result.** The
catalogue lane only stopped at `limit`, so a query the engines could partly
answer waited out the whole four-second budget for results that were never
coming — the `slow request POST /api/search (4-6 s)` lines in the log. Half a
page plus one is now enough to hand back; the lanes still running are cheaper to
cancel than to await.

**A stale button tap is not a crash.** `QUERY_ID_INVALID` means the tap was older
than Telegram's answer window — normal in a busy group, and it was filling the
journal with tracebacks plus a second answer attempt that also failed. Every
`cq.answer` now goes through one helper that treats it as a debug line, and the
callback router no longer reports it as an exception.

### 1.10.17 — 2026-10-25

**A cookie jar that keeps itself fresh.** `COOKIES_FILE` is a snapshot: the
session behind it expires and YouTube's "confirm you're not a bot" wall comes
back, usually in the middle of a queue where it looks like the bot broke. With
`COOKIES_URL` set, the jar is re-read every six hours, **and immediately when the
wall is detected**, and the retry uses the new one.

Only a real Netscape jar is ever installed. A placeholder
(`paste your cookies here`), an HTML error page, a JSON export or an oversized
body is refused and the previous file is kept — a mistyped URL can never
downgrade a working deployment, and the failure is logged instead of surfacing as
"cookies are invalid". `COOKIES_FILE` still wins over everything and is never
rewritten. `/doctor` reports which jar is in use, where it came from and how old
it is; `/clearcache`-style housekeeping now includes the refresh.

### 1.10.16 — 2026-10-25

**The comparison, written down.** [`docs/COMPARISON.md`](docs/COMPARISON.md)
audits VYRON against ShizuMusic (49 files / 51 commands), Videl (45 / 78) and
FallenMusic (39 / 44): every file and every command name, with a verdict and a
one-line reason — including the ones deliberately not copied (the force-play
family, `/speedtest`, and the dozen pure aliases).

Two findings from the audit are already shipped: the missing chat cleanup
(1.10.15) and the download-side browser impersonation (1.10.13).

### 1.10.15 — 2026-10-25

**A group that removes the bot gets its resources back.** Until now, being
kicked mid-song left three things behind: the queue in memory, a snapshot of it
on disk, and a per-chat settings record (volume 40, loop, 24/7, mood) that
outlived the group. Telegram itself usually ends the call, but nothing told the
player. A `my_chat_member` handler now catches its own removal, stops playback,
leaves what is left of the call, drops the chat from the player and deletes its
stored settings — so the next time that chat id appears, it starts from the
defaults instead of inheriting a stranger's volume.

**And a group that adds the bot gets an answer.** The same handler sends the
group setup card on join: rights, streaming state, what is missing. Shizu and
Videl both greet on join; VYRON stayed silent until somebody typed `/start`.

Both backends learned `delete_chat_settings` (JSON/embedded and MongoDB) to make
the cleanup real rather than cosmetic.

### 1.10.14 — 2026-10-25

**Revoked API keys delete themselves after seven days.** A revoked key used to
live in the store forever — a hash of a dead secret, growing a list nobody
prunes. It is now kept for `REVOKED_GRACE_DAYS` (7) so `/apikeys` can still
answer "did I rotate that one, or did it just stop working?", and then deleted
outright: at boot, on every housekeeping sweep, and on demand from
`/dbcleanup`. A revocation with no timestamp is never guessed at — it is left
alone until something writes one.

Both storage backends learned `delete_api_key` (JSON/embedded and MongoDB), the
`/apikeys` card says how long a revoked key is kept, and `/dbstats` reports how
many the last sweep removed.

### 1.10.13 — 2026-10-25

**Everything faster: the download, the fallback, and the search behind them.**

*Six connections instead of one.* The Python tier of the download accelerator
was a single-connection `aiohttp` stream — fine for a cover, wrong for a song.
It now asks the server how big the file is, splits it into ranges and pulls them
at once over the shared keep-alive session (`accelerator.ranged_fetch`), falling
back to one connection only when a signed URL refuses ranges. On a CDN that
throttles per connection that is the whole difference between twenty seconds and
three, and it needs no `aria2c` binary — which is why it is the default tier on
Render. `aria2` still wins when it is installed.

*yt-dlp was asked to fetch in the slowest possible way.* Four concurrent
fragments for DASH audio, 8 MB HTTP chunks for progressive m4a, a 1 MB buffer —
and, the big one, **no re-encode**: an AAC-in-m4a download is copied, not
transcoded to a 320 kbps MP3. Encoding a four-minute song after the download had
already finished was eight to twelve seconds of pure CPU on every single `/song`
and every first play of a YouTube track.

*A slow extraction no longer holds the fallbacks hostage.* yt-dlp keeps a six
second head start (`HEAD_START`); if it is still working, the mirror and the
catalogue race it and the first real file wins. A walled or throttled extraction
used to spend its entire deadline — two clients times the socket timeout —
before the mirror was even asked. The raced extraction writes to a private path,
so a loser finishing late can never move its file over the winner's, and a raced
copy keeps its real container instead of being renamed `.mp3`.

*One more mirror tier that needs no JSON.* When every Invidious/Piped/Cobalt API
is rate-limited, `/latest_version?id=…&itag=140` still answers with a media URL.
It is probed with a single ranged byte over the first three healthy hosts at
once — a `302` to a CDN is proof, a `404` is not — so it costs one round trip
and is never handed to a player unproven.

*A direct m4a is moved, not re-encoded.* The same rule as the YouTube path: an
AAC-in-m4a catalogue stream is served as it arrives, and only the containers
Telegram's player is picky about (webm/opus, ogg) go through ffmpeg.

*`/sources` now names the download tier* (files or ranges), so "which one is
actually doing the work" is answerable from inside the bot.

*The rest of the network went through the same session.* Lyrics, Deezer/Spotify/
Apple metadata, Deezer short-link redirects and the Telegram-avatar proxy all
opened their own `ClientSession` — one TLS handshake each, per call. They use the
shared session now (and `net.session()` rebuilds itself if the event loop
changed, instead of failing with "Event loop is closed"). Autoplay's second and
third lane searches run together rather than one after the other.

### 1.10.12 — 2026-10-25

**Search and download got their seconds back.** Three separate things were each
costing the listener a timeout, and they added up to the seven-second picker and
the "this song will not download" card.

*Every catalogue call opened its own HTTP session.* JioSaavn, Audius, the public
mirrors and the artwork proxy each built a `ClientSession`, which on a cold
container is a fresh TCP handshake and a fresh TLS handshake — per lane, per
keystroke, per retry. They all go through one keep-alive session now
(`utils/net.py`): connections are reused, the DNS answer is cached for five
minutes, and the connect timeout is 3.5 s rather than "however long the kernel
feels".

*The substitution tier waited for its slowest lane.* `search_all` gathered every
engine and returned when the last one finished, so a SoundCloud lane extracting
a page per result set the price of every substitution at the full timeout. Lanes
are gathered **as they complete** now, deduped, and the stragglers are cancelled
the moment the page is full; the per-engine timeout is 4 s instead of 7. When no
engine answers at all, `find` no longer asks a second identical query — it says
so and stops, and a *miss* is remembered for two minutes instead of an hour, so
one throttled minute cannot mark a song unplayable for the rest of the session.

*Downloads never impersonated the browser the search did.* `IMPERSONATE` was
applied to the resolver's yt-dlp options and not to the downloader's, so a
datacenter IP was allowed to *name* a video as Chrome and then refused when it
asked for the bytes. The options builder is shared now
(`search.impersonate_target`), so both halves of a play carry the same TLS/JA3
fingerprint and header order — the one no-cookie fix that actually helps a
walled host.

*The wall made YouTube the most expensive thing in a search.* Its streams are
refused from a walled IP, but its *names* are still worth having — so a walled
YouTube now gets a 0.6 s glance (`WALLED_GLANCE`) instead of the six-second
deadline, and the catalogue page is returned immediately. The picker answers in
about a second while the wall is up, and still merges in whatever YouTube named
in time.

### 1.10.11 — 2026-10-25

**A group `/start` now answers the question a group actually has.** The private
card explains what the bot is; pasted into a group it was the wrong card — four
features and a setup guide for something already installed. `/start` in a group
now greets the chat by name, credits whoever ran it, and reads the bot's *real*
rights there: manage voice chats, delete messages, invite users, pin messages,
each one ✓ or ○ with the reason it matters, and a single line naming what is
still missing so an admin knows exactly what to tick. If the probe cannot run,
the card says so instead of claiming four failures.

Same photo, same buttons (three in a group), same one builder: the **Home**
button in a group now rebuilds the group card too, so a tapped button and a
typed command can never disagree. In a group the `/start` message itself is
deleted — the card is the message — while in a private chat it still replies to
the command. A `FloodWait` on the photo is waited out and retried instead of
leaving the chat silent, and the owner journal gets one line the first time a
group or a listener says hello, not a page per `/start`.

### 1.10.10 — 2026-10-25

**The first `/play` in a group streamed with no now-playing card at all.** When
the assistant had to be invited before it could stream, the retry path returned
from `_start_stream()` *before* the bookkeeping — so `state.current` was never
set. Audio started, and the chat got no poster, no elapsed clock and no play
counted, because as far as the rest of the bot was concerned nothing was
playing. The retry now falls through to the same success path as every other
play, which also means the first play in a new group is counted, saved and
mirrored like the rest. A test pins it: with the old code the state was empty
after a successful invite.

**Joining is spelled the way every client accepts.** An exported invite link of
the `t.me/+Hash` form is rewritten to `t.me/joinchat/Hash` before the assistant
tries it, and a `USER_BANNED` failure is reported as a ban in the owner journal
instead of the generic "could not join" that sent people hunting for a network
fault.

### 1.10.9 — 2026-10-25

**Autoplay stopped drifting out of the lane, and stopped being slow.** Two
separate bugs, one cause: the pool it chose from was too narrow and the order
it chose in was not the order it had just computed.

* **related videos are a source now, not the winner.** A prefetched *related*
  track used to sit in front of the queue and start at the end of a song, so a
  Malayalam room got whatever YouTube's graph liked — the exact drift
  `autoplay.py` exists to prevent. The pool is now related **plus** the lane's
  searches, merged and de-duplicated, and the pick happens once over all of it.
  The prefetch warms that lane pick instead of a raw related one.
* **the lane rank survives the shuffle.** Picking used to shuffle the top three
  candidates, which could put a non-matching track ahead of a perfect match.
  Ties are still shuffled — that is what keeps a queue from walking the same
  chain — but only *inside* a rank, never across one.
* **mood and language are matched on the candidate itself**, from its title and
  channel, as a preference rather than a filter. A hard filter looks tidier and
  is worse in practice: on a query that returns nothing in the lane it empties
  the pool, and an empty pool is an autoplay that stops.

The first two lookups (related + the lane's first query) run together and
further queries are only spent while the pool is thin, so the common case is
still one round trip.

### 1.10.8 — 2026-10-25

**A filter you switch on is a filter you hear.** ntgcalls takes the `-af` chain
when a stream *starts*, so turning bass or nightcore on mid-song used to do
nothing until the next track — which reads as a button that does not work. The
stream now re-opens at the second it is sitting on (same track, same card, the
play counter untouched). The `-af` chain, the chat's stored setting and the
live re-open all go through one helper, so the `/effects` card, the button
board and the Mini App cannot disagree.

**The Mini App's DM card follows the song, not every tap.** Mirroring skipped a
song that is already on the card, so pressing play twice or skipping onto the
track that just started no longer deletes the card and posts it again, and
`stop` removes it instead of leaving "now playing" in a chat where nothing is.

### 1.10.7 — 2026-10-25

Taking the two things people actually complained about, plus what ShizuMusic
does that VYRON did not.

**"The thumbnail is not there when it plays."** The poster was being sent — and
then `/play` edited its working card into a text "started" card underneath it,
so the chat got a picture *and* a text twin of it, and on the next track the
poster was edited in place while the text card stayed. A text message cannot
become a photo in Telegram, so the rule is now explicit: the picture is the
now-playing message.

* the working card is deleted the moment the poster is on screen (`_settle`),
  including from the search picker, so one play is one message;
* an existing text now-playing card is *replaced* by the picture instead of
  being edited into another text card;
* the previous poster is deleted when a new one lands, and so is a session's
  poster when the session ends;
* the Mini App's DM mirror keeps one card per listener instead of leaving a
  poster per song in their private chat;
* a picture that cannot be uploaded now says why in the owner journal
  (`art`) instead of only at debug level.

**A song with no cover art gets a sleeve instead of a bullseye.** Catalogue
results sometimes arrive without artwork and a CDN fetch can fail on a
datacenter IP; the tile now draws the song's initials in the brand font over an
accent wash — "LET THE WORLD BURN" becomes `LTW`, not an empty ring.

**"When the queue finishes the assistant should leave."** It did call leave —
but radio mode defaulted to *on*, so autoplay always found something and the
bot never let go of the call. Radio is now an opt-in (`/autoplay on`, env
`AUTOPLAY`), a stored `"autoplay": true` written by the old default is treated
as a default rather than a decision (a stored `false` still wins), and the end
of a session posts a designed card — tracks played, the last song, whether the
assistant left — with three buttons: **Play again**, **Radio**, **Close**.

**From ShizuMusic:**

* the command message is deleted once it has been answered (groups only, never
  fatal), done *after* its card exists so nothing is ever sent as a reply to a
  deleted message;
* `BLOCKED_WORDS` filters a request before it runs — empty by default, and
  matched as whole words, because "Sex on Fire" is a song and "essex" is not
  "sex";
* the locked-content and resolver-probe notices are proper cards now, in the
  same rhythm as the rest of the bot.

### 1.10.6 — 2026-10-25

A boot log from Render, read line by line. Every fault below happened on a real
deployment, and most of them were invisible to the person using the bot:

* **`/song` lost the whole file whenever the cover downloaded.** The artwork was
  passed to the upload as raw bytes; the client's upload path accepts a path or
  a *binary file object*, and nothing else. The rejection happened inside
  `send_audio`, so the audio went down with the picture. One conversion
  (`vyron.utils.net.as_file`) is now the only way bytes reach Telegram.
* **`Peer id invalid: 0`.** A token minted without a chat context resolves to
  peer 0, which is not a peer at all — groups and channels are negative. Cards
  are no longer addressed to it (nothing can arrive, so nothing is attempted),
  and the chat-title lookup neither asks for it nor re-pays a 3-second timeout
  on every poll.
* **`/api/state` can no longer answer 500.** The whole Mini App is built from
  that one document; an outer guard now returns a degraded payload (with the
  reason in the owner journal) instead of a blank screen.
* **A client hanging up is not a crash.** aiohttp's `ClientConnectionResetError`
  is not a `ConnectionResetError` subclass, so every existing `except` missed
  it: each seek and each locked phone wrote a red line into `/logs` and buried
  the entries that mattered. The stream copy loop, the log SSE route and the
  middleware now treat a dead reader as the normal end of a request.
* **`/api/audio/{id}` took 29.7 s.** A lookup that failed was repeated for
  every hit — a storage round trip plus an 8-second catalogue call each time.
  Answers are cached per user (misses for a minute), the storage half of a
  lookup is cut off at 4 s, and a track in the registry always beats a cached
  miss.
* **The download ignored `YOUTUBE_PROXY`.** Only `PROXY` was read, so a
  deployment that proxied its *metadata* still downloaded from the blocked
  datacenter IP. Downloads honour `YOUTUBE_PROXY` / `YT_DLP_PROXY` / the proxy
  list now, in the same order the resolver does.
* **A walled IP says so.** "no mirror had a downloadable URL" explained
  nothing; when the resolver knows YouTube is refusing this server, the failure
  names that and points at `YOUTUBE_PROXY`.
* **The boot log summarises the last run instead of reprinting it.** Restoring
  60 rows verbatim pushed this run's own lines off a phone-sized `/logs`; it is
  now one line per distinct message with a `×N`, capped at a dozen.
* **yt-dlp has a modern floor.** YouTube rotates its player response every few
  weeks and an old extractor answers "Failed to extract any player response"
  for *every* video, which reads like a network fault.

### 1.10.5 — 2026-10-25

"What I typed did work yesterday." Three separate faults in one report:

* **A misspelt name is not a failed search.** `.play wrong cheris grey` (Chris
  Grey) and `.play let the world burn` both answered "No results" although the
  right row was in the results: relevance was exact word overlap, so "cheris"
  never matched "chris" and the filter threw the song away before it was ever
  offered. Words now match within one typo (same first letter, ≥78% similar) in
  the confidence score, the relevance gate and the ranking — "love" still does
  not become "live".
* **One refused lane no longer discards the others.** A refused `ytsearch`
  raised out of the YouTube half and took YouTube Music's results with it. Each
  lane fails on its own now, and there is a fourth one: Invidious/Piped keyword
  search, which answers even on an IP whose *streams* YouTube refuses — no new
  dependency, the same instances VYRON already uses for streams.
* **A file on disk beats a URL that can expire.** A cached or prefetched file
  is streamed instead of the resolved URL, and the prefetch behind the current
  song now fetches the *next track's file* inside its existing budget, so the
  hand-off after a song or a skip is instant and cannot 403 halfway through.

**The poster is automatic, and it is the picture people wanted.** The card
showed a repost account as the artist ("Alone_BoYtm - Chris Grey – LET THE
WORLD BURN"), linked the name to an Audius stream URL, wrapped `2:43` in a code
box, and the artwork — when it appeared at all — had four empty boxes where the
listener's name goes.

* one naming rule (`vyron/utils/naming.py`): the artist already in the title
  wins, a repost handle is never the artist, "(Official Video)" is not part of
  a name, and "Artist - Topic" becomes the artist;
* the card links the name only when there is a *page* behind it — a YouTube
  video — never a CDN stream URL, and it no longer invents `tg://user?id=0`;
* the poster asks the CDN for the biggest cover (`maxresdefault`, `1000x1000`)
  instead of the 480 px one it used to blur to 1280 wide;
* display names are flattened before they are drawn: mathematical bold, small
  caps and Greek homoglyphs become Latin, scripts we ship no font for are
  dropped rather than printed as tofu, and the "requested by" chip shrinks its
  type instead of clipping to "BEAST GOH…";
* the backdrop keeps the artwork's own colour, so a warm sleeve gives a warm
  poster instead of a purple wash;
* **`/thumbnail` is gone** — with its settings-panel button and its command
  menu entry. Nobody chose a per-group backdrop; the poster is the song's own
  art now. `/cthumbnail` for a channel is unchanged.

**A player panel, drawn the way only a rich message can be drawn.** The bots
this one is measured against put a fact table and coloured controls *inside*
the message; VYRON's `/np` sent a caption-shaped card. When there is no picture
to caption — `/np`, the **Now playing** button, a chat with the poster off —
the bot now sends a real panel: `<h2>` masthead, a two-column fact table
(title · artist · length · asked by · source), the live bar, a collapsible
**up next** section and four rows of coloured controls (primary = move,
success = forward, danger = stop). The classic lane gets the same five facts as
the aligned field block, the buttons stripped, and the reply keyboard it always
had.

Also fixed for both lanes:

* a table flattened by `to_html` no longer ends every line in a stray "·";
* `<img>` is dropped on the rich-lane retry. A remote cover URL is the single
  likeliest thing for Telegram to refuse, and losing the picture beats losing
  the heading, the table and the buttons with it;
* `/np` and the Now playing button show the song the way it is actually named
  (`Chris Grey - LET THE WORLD BURN`, not a repost handle).

**Six buttons, not twelve.** The now-playing message arrived under four rows of
keyboard — pause, skip, stop, −15s, volume, +15s, loop, shuffle, queue, save,
lyrics, close — which on a phone is a keyboard with a card attached to it. It
is now the shape Videl and Shizu ship: `[Pause][Skip][Stop]` /
`[Loop off][Queue][Close]`. Everything that moved is still a command — `/seek`,
`/volume`, `/shuffle`, `/fav`, `/lyrics` — and the rich panel carries the same
six coloured buttons inside the message.

The progress bar was drawn with `█` and `▬`, which iOS renders as a solid
highlight and a hairline: one bright square, a dot, then a long grey rule. It
is now `━` / `─` / `●`, which reads as a bar on every client. And when the
poster cannot be drawn (no Pillow, no font, a render bug), the chat gets the
song's **cover art** as the picture instead of dropping to a text card.

Also in this build: mastheads are real headings in the rich lane and a quoted
line (not a wall of `━`) in the classic one, a refused rich card is retried
without its optional tags instead of falling back to plain HTML, `/doctor` says
whether rich cards are working, the download card shows live progress, and the
mirror and the catalogue copy download in parallel instead of one after the
other.

### 1.10.4 — 2026-10-25

The bug that made the bot look broken: **`.play Wrong` searched for the literal
string ".play Wrong"**.

* **Arguments are parsed for every prefix, not just `/`.** The filter accepted
  `.play`, `!play`, `?play` and the rest — that is a feature the bot advertises —
  but the argument parser only stripped `/command`. So in any chat that typed a
  dot, the query reached the search engine with the command still attached:
  five results whose titles happened to contain "play", a header reading
  "results · .play", and nothing that was actually asked for. `command_args()`
  now strips whichever configured prefix was typed, with or without
  `@botname`, in any case, and only when the word after it is a real command —
  so a query that legitimately starts with punctuation (`#1 hit`) is left
  alone. `".play .play"` still plays the song called ".play".
* **The `commands` moderation lock covers every prefix.** It tested
  `text.startswith("/")`, so a locked group could still be driven with `.play`.
* **Off-topic catalogue pages no longer win the search race.** A catalogue
  answers *something* for any string — the five "play" songs above are the
  proof — so "the page is full" now means "full of results that share a word
  with the query". The rest are still offered, ranked last, but they no longer
  stop YouTube from being asked.
* Version 1.10.4.

### 1.10.3 — 2026-10-25

Three complaints, three causes, all in the parts that decide what plays and
when.

* **Playback came back.** Two separate bugs kept the voice chat silent after
  YouTube started refusing this host:
  * the downloader treated "YouTube is walled" as "yt-dlp is useless" and
    skipped the ladder for *every* track — including the SoundCloud substitute
    it had just found, which yt-dlp downloads perfectly. The wall now only
    skips YouTube tracks.
  * a substitute's `url` is a *page* for SoundCloud and Bandcamp, not audio.
    It was being fetched as bytes and written into a `.mp3`, so the failure
    arrived later, on the listener's side, looking like the bot refusing to
    play. Direct catalogues stream, pages are extracted.
* **A standby no longer stays a standby for ever.** Render overlaps a redeploy
  for a few seconds, so the incoming instance saw a fresh lease belonging to
  the process that was shutting down, stood down for its own voice chat, and —
  because `claim` only ran once at boot — never asked again. A deployment could
  answer every command and play nothing until the *next* deploy. The lease is
  now renewed on the same 30-second beat: a lapsed lease is taken over, 24/7
  playback resumes on promotion, and the journal says so.
* **Searches answer in about a second.** The catalogue lane (JioSaavn, Audius,
  SoundCloud — the ones that hand out real audio) now starts at the same moment
  as YouTube instead of after it, and wins whenever it can fill the page:
  it gets 1.3 s of exclusivity, YouTube gets the rest of a 6 s budget, and a
  thin catalogue is merged rather than preferred. Results are cached for five
  minutes per query, so the picker, a retry and "other results" are free.
* **A track plays as soon as it is asked for.** Direct catalogue tracks stream
  from their URL instead of being downloaded first; a walled YouTube track asks
  the resolver (one cached step) instead of re-walking the download ladder; and
  if every resolver fails, a file on disk is tried before the chat is told it
  failed.
* **The working card looks like the app.** `/play` used to answer with
  "⏱️ Searching YouTube…" over an italic "give it a moment — VYRON is on it" —
  two lines of orange text in a product where every other reply is a shaped
  card, and it named the wrong engine. It is now the same masthead, marked
  fields and footer as everything else, showing what is being looked for and
  what is happening to it, with live stage updates at 1.5 s and 3.5 s that stop
  the instant the answer is written.
* **Failures say what a listener can do.** "Could not stream that" plus the
  engine chain is developer text. The three real cases — no voice chat, another
  instance holding it, nothing playable — each get a sentence that ends in an
  action.

### 1.10.2 — 2026-10-25

Sized for the phone it actually runs in, and two failures from the log.

* **A new splash, and one that fits.** The boot picture is redrawn for a phone
  (glow in the top third, deliberately empty below it) and every measurement on
  that screen now scales with the viewport instead of assuming a desktop —
  `clamp()` for the logo, the name and the gaps, safe-area padding at the foot,
  and a short-screen rule that drops the stage list before anything is cut off.
  The old oversized drift transform is gone, so the artwork keeps its own
  proportions instead of being cropped by 8%. In a light client the splash no
  longer writes dark ink on a dark picture.
* **Home is denser.** At 390 px the hero used its first screen on a 29 px
  headline and three full-size buttons, so "Trending now" — the reason to open
  the app — started below the fold. Phone sizes now: 21–27 px headline, tighter
  padding and gaps, smaller CTAs and stats, 132 px tiles; a second step at
  370 px keeps the CTA row and the three stats on one line on an SE.
* **`/api/state` cannot 500 the whole app any more.** The payload is a fan-out —
  chat title, favourites, history, playlists, counters — and one raising call
  used to answer 500 to every poll, which made the Mini App unopenable (the log
  was full of `GET /api/state crashed`). Each part now degrades on its own and
  says so in the journal, malformed rows are skipped, and the response is
  written with `default=str`, so a bson ObjectId or a datetime in a stored
  document is a stringified field instead of a dead endpoint.
* **The log line names the failure.** `GET /api/state crashed: TypeError: …`,
  because Render's stream shows messages only and a bare "crashed" forced a trip
  to `/api/logs` before anyone knew what had happened.
* **A clean install builds again.** The three font packages were in
  `package-lock.json` but not in `package.json`, so `npm ci` (CI, and the
  Docker image) installed nothing to import and every build failed. Declared
  properly now.
* **The journal stops restoring its own summaries.** "restored 21 warning(s)"
  was mirrored, restored by the next boot, mirrored again — the tail grew a row
  per restart and the count climbed 3 → 10 → 29 across deploys. Summaries are
  bookkeeping now: not mirrored, ignored on restore, and de-duplicated.

### 1.10.1 — 2026-10-25

The last four items from the review, and a floor under the whole app.

* **A crashed screen no longer means a blank one.** React unmounts the entire
  tree when a render throws, which inside Telegram is a white rectangle with no
  message and no way out. An error boundary now catches it, says in plain words
  that the bot and the queue are unaffected, and offers a reload — and posts the
  message and stack to the owner journal through `POST /api/client-error`, so
  the next report is a diagnosis instead of a guess.
* **No third-party font requests.** Bricolage Grotesque, Inter Tight and
  JetBrains Mono are self-hosted as variable woff2 (`@fontsource-variable`),
  latin subsets only — three fewer connections before first paint, no Google
  request on every launch, and type that still renders when a webview blocks
  the stylesheet. The display picture is preloaded with it.
* **Search has a floor and a "show more".** The window starts at twelve rows
  and widens to 48 in place, so a vague query no longer means retyping it more
  cleverly.
* **The track sheet grew the actions people actually reach for**: share through
  Telegram's own sheet, copy the link, and jump to everything else by the same
  artist.

### 1.10.0 — 2026-10-25

The Mini App now behaves like a client of Telegram rather than a page inside
one, and it stops hammering the server for data that has not changed.

* **Back goes back.** The Android back gesture used to leave the Mini App — and
  leaving it stops the song. It now walks the stack (keyboard overlay → player →
  sheet → home) and steps out only at the top. `Escape` runs the same function,
  so the two cannot drift.
* **Swiping away asks first, while it would cost something.** Closing
  confirmation is on only while audio plays; the player also takes over the
  vertical gesture, so "drag down to close the player" no longer closes the app.
* **The client's own colours.** "Telegram" as a theme used to mean four
  variables; it now maps the whole palette (`bg`, `secondary_bg`, `text`,
  `hint`, `link`, `button`, `accent`, `destructive`, `section`) from the
  `--tg-theme-*` variables the client injects, flips the surface overlays for a
  light client, and re-syncs on `themeChanged` without a reload. The header and
  bottom bar are painted through `setHeaderColor` / `setBottomBarColor`.
* **The keyboard stops covering the app.** `viewportChanged` (and
  `visualViewport` in a browser) now publish the visible height as CSS
  variables; when the keyboard opens the dock and tabs step aside instead of
  sitting on top of the search field.
* **Deep links.** `t.me/<bot>?startapp=playlist_<id>`, `mix_<key>`,
  `search_<words>` and a plain view name are honoured once, after the first
  state arrives — the only way a bot message can open the app on something
  without printing a URL.
* **Covers come from our own origin.** Every `<img>` pointed at
  `i.ytimg.com`: a third party saw every listener's IP, the first paint waited
  on an outside TLS handshake, and a deleted video became a grey tile. New
  `GET /api/art/<id>?s=96|300|600` serves the picture from the app's own host —
  resized to WebP with Pillow, cached in memory, `immutable` for 30 days, `304`
  on a repeat, and a `srcset` in the UI so a phone downloads 96 px, not 600.
  Collection sleeves (a playlist, an artist card) go through the same route by
  URL, restricted to a fixed list of picture CDNs — never an open proxy.
* **The poll got cheap.** `/api/state` rebuilt favourites, history, playlists
  and counters every five seconds — 700+ documents an hour per open app for
  data that changes on a tap. `/api/now` answers with the live half only and a
  `304` when even that has not moved; the app merges it into what it already
  has instead of replacing the screen.
* **Dialogs trap focus.** `Sheet` and `Player` move focus in, keep Tab inside,
  and put focus back on the trigger when they close.
* **Screen readers hear the track change.** The dock is a picture and two
  truncated lines; a polite live region now announces "Now playing: title by
  artist".
* **Contrast.** `--dim` (every 11–13 px meta line) was 4.24:1 on the page and
  3.86:1 on a panel; it is 5.3:1 / 4.9:1 now.
* **Pinch-zoom is back.** `maximum-scale=1` was taking it away from anyone who
  needs it; `touch-action: manipulation` keeps the fast taps it was added for.
* **Less blur when asked.** `prefers-reduced-transparency` flattens the dock,
  topbar and sheets.
* Version 1.10.0.

### 1.9.6 — 2026-10-25

* **The Mini App shows your Telegram profile picture.** It used to draw a
  generic logo (or your initials) because a browser cannot request a picture
  with `X-Init-Data` on an `<img>`. The server resolves it now: `/api/avatar`
  takes the signed `photo_url` Telegram puts in `initData`, falls back to the
  bot's own `get_chat`, and returns the bytes — cached for six hours, with a
  ten-minute negative cache so a user who hides their picture is not asked
  again on every screen.
* **One avatar everywhere.** A new `Avatar` component draws the picture over
  the person's initials (deterministic colour per name), fades it in when it
  arrives, and keeps the initials if the image fails — there is never an empty
  circle waiting on a network. It sits in the topbar (the way to *You* on a
  phone) and on the profile card, where the picture is now a ringed squircle
  with a live status dot.
* **Instant on reopen.** The last picture is kept on the device, so a Mini App
  that Telegram killed (which is every time you leave the chat) paints your face
  before the first request finishes — and still shows it with no network.
* **Fixed: a stale version literal.** `runtime.version` defaulted to `1.3.0`,
  so the app footer and `/health` reported a version from months ago whenever
  the process did not come through `__main__` (the preview server, tooling).
  It now reads the package version, and the footer says 1.9.6.
* Version 1.9.6.

### 1.9.5 — 2026-10-25

* **The now-playing message is the mock, line for line.** Exactly four facts,
  one per paragraph, in plain title case — no decoration above them, no number
  in front::

      ✨ Now playing

      Chris Grey - LET THE WORLD BURN (Official Lyric Video)

      ⏱ Duration: 2:44

      👥 Requested by: user

  The live block (bar, `📡 streaming · 1:03 · 39% · 2:44`, `🔊 100%`) follows
  underneath it, and `up next` after that when something is queued.
* **`Requested by:` always has a value.** An uncredited track says `user`
  instead of dropping the line, so the card does not change height between
  songs.
* **Autoplay is no longer printed on the card.** It is on by default, so the
  badge was a line that never changed anything; `/autoplay` still reports it.
* **Fixed: the now-playing helpers were defined twice.** 1.9.4 shipped two
  copies of the heading/header/flags helpers; the second silently won.
* Version 1.9.5.

### 1.9.4 — 2026-10-25

* **The now-playing card is the card people already know.** One look at the
  message the user pasted, and the shape became::

      1
      ✨ Now playing
      Chris Grey - LET THE WORLD BURN (Official Lyric Video)
      ⏱ Duration: 2:44
      👥 Requested by: Rinu

  Then the live block — bar, `📡 streaming · 1:03 · 39% · 2:44`, `🔊 100%` —
  then loop/autoplay and what plays next. No rule masthead above it: the ✨ line
  is the heading, so the card is six short lines instead of a decorated page.
* **Artist - Title, in that order.** The title alone told you the song but not
  who sang it; the line is now "Chris Grey - LET THE WORLD BURN", still linked
  so a tap opens the video, with no URL on screen.
* **Duration and requester are fields, not a sentence.** `⏱ Duration:` and
  `👥 Requested by:` are labels you scan, and the requester appears once
  instead of twice (it used to be in the header *and* under the bar).
* **The poster caption is the same card.** It is built from the same lines, so
  the picture message and the text fallback can never drift apart; the only
  difference is that the caption translates "streaming"/"paused" through the
  chat's catalog.
* Version 1.9.4.

### 1.9.3 — 2026-10-25

* **Search → play is one step when the answer is obvious.** Play bots split
  into "plays the first hit and is often wrong" and "always shows five choices
  and costs a tap every time". VYRON now measures how well the top result
  matches the query (`match_confidence`): a full match starts immediately, a
  partial one or a variant (slowed, nightcore, cover, 10-hour loop) opens the
  picker. The started card carries **other results**, so a wrong guess is one
  tap from the list.
* **Every result is three choices.** The picker's buttons are titled, numbered
  the way the list is, and offer **play**, **next** (jump the queue) and
  **queue** (leave the current song alone) — `/play` no longer has to interrupt
  what is playing to add something.
* **`/play` with no arguments explains itself** with a card and real buttons
  instead of a blockquote of examples.
* **The live card is a player, not a sentence.** The progress line was one
  run-on row of clock, percent and volume; it is now the block people already
  know from a music bot — the bar alone on its line, then
  `📡 streaming · 1:03 · 39% · 2:44`, then `👤 requester`, then `🔊 100%`.
  The bar itself is solid blocks with a ring playhead (`██████◉▬▬▬▬`), which
  survives being a few millimetres tall on a phone where a thin rule did not.
  The poster caption uses the same shape so the two never disagree.

### 1.9.2 — 2026-10-24

* **Every reply is a card.** A one-line `B.note` answer was the last thing that
  did not look like VYRON. Welcome, playlists, favourites, queue moves, volume,
  loop, shuffle, autoplay, effects, playlist export/import, channel linking,
  moderation, owner tools and the transient "working…" placeholders now share
  one shape: `━ masthead ━`, `◈ fields`, context, buttons, footer. The order is
  the order a person reads on a phone — greeting, status, what it does, how to
  start, then the buttons.
* **The welcome card is rewritten** around that order, with a real uptime
  clock (`3d 9h 0m 34s`), reach, version, a feature list and a collapsed
  three-step setup guide.
* **One vocabulary for settings.** `/volume`, `/loop`, `/shuffle`, `/autoplay`
  and `/effects` show the value, what it means, and the buttons that change it,
  instead of a bold line that disappears up the chat.
* **Small caps are display only.** `to_plain_text` folds them back to ASCII,
  so toasts, logs and the plain lane read normally; labels inside cards align
  under `◈` instead of guessing table column widths.
* **Fixed: reactions never fired.** Kurigram has no `ReactionTypeEmoji`; the
  `ImportError` was swallowed by a bare `except`, so 👍/❤️ were silently lost on
  every command. `send_reaction` is called directly now.
* **Fixed: `/sudoers` never showed names.** `client.get_users` is awaitable,
  not an async iterator, so the loop body never ran.
* **Fixed: `/pview` read an undefined variable** when a track was removed, and
  its empty state rendered a headerless table.
* **The progress bar reads like music, not a download.** `1:03 ━━━━♡────────
  2:44`: played is a heavy rule, what is left is light, and the heart is the
  playhead. The caption is now three short lines (position, state + volume,
  queue/requester) with "up next" last.
* **A walled server still plays — and still makes the video.** A video request
  used to skip the substitution tier entirely, so a blocked YouTube meant
  silence; the resolver now asks the catalogues for audio even when video was
  requested, and the player drops the video flag when the bytes are audio
  (rather than failing the whole play) and says so in the card. `/song` and the
  app's video download gained a third engine: the same song from a catalogue,
  the poster as the picture, muxed to a 720p MP4.
* **MP3 downloads are 320 kbps** (the AAC inside a generated video is 256).
* **No more minute-long stalls on a walled host.** The downloader asks the
  resolver whether YouTube is refusing this server; when it is, the four-client
  yt-dlp ladder (49 s in production, all four refused) is skipped and the
  download goes straight to a mirror. Two *identical* refusals now end the
  ladder early instead of walking the rest of it.
* **"Connection pool is full" is gone.** ytmusicapi built a default session
  whose urllib3 pool holds ten connections, and search/charts/autoplay talk to
  music.youtube.com at once. It now gets a 64-connection pool with retries and
  a 5/20 s timeout.
* **`/play` video.** The started card carries a "Play as video" button for
  YouTube tracks: it re-streams the same track from where it is (not from 0:00)
  with its picture. If the server has no video for it, the answer is a toast,
  not a broken stream.
* **Downloads keep the container they actually are.** A JioSaavn/Audius stream
  is written with its real extension and transcoded to MP3 at 320 kbps when
  ffmpeg is present — the old code renamed every AAC stream to `.mp3`, which
  strict players refused.
### 1.9.1 — 2026-10-24

* **A walled server still plays music.** `Failed to extract any player response`
  on every client means YouTube has blocked this host's IP, which no extractor
  option fixes. When that happens VYRON now plays the *same song* from a
  catalogue that serves its own audio — JioSaavn, then Audius, then SoundCloud —
  matching on title, artist and length, and refusing anything that looks like a
  different cut. `ALTERNATE_SOURCES=off` turns it off.
* **It stops retrying a known wall.** Two identical refusals arm a circuit
  breaker (`YOUTUBE_WALL_WINDOW`, 15 min by default) so playback and search go
  straight to the catalogues instead of spending ~20 s per tap re-proving it. A
  successful YouTube resolve clears it immediately.
* **Search works while walled.** Results come from the direct sources (with real
  audio URLs) instead of timing out, and Home shelves are built from them.
* **Shared links still work.** When yt-dlp cannot read a video id, the title is
  read from an Invidious/Piped mirror, which is enough for the substitution
  tier to find that song somewhere that plays.
* **`/song` downloads substitute too**, and `/api/audio` reports `served_by` so
  the app can say which engine is actually streaming.
* **Small caps fixed.** `q` rendered as a literal `Q`, so every card read `ᴘQʀ`.
* **Search tolerates how people type.** When a query returns nothing, one
  relaxed retry runs: accents stripped, bracketed credits dropped, a held final
  letter squeezed (`Kesariyaa` → `Kesariya`). Real words are never mangled.
* **Lint and types.** `pyright` is part of the release sweep; the real bugs it
  found are fixed (an unbound `artist` that broke duplicate detection in the
  ranker, and a missing `rich.blockquote`).
* **Repo hygiene.** Unreferenced `assets/raw/` originals removed (2.3 MB).

### 1.9.0 — 2026-10-24

* **Queue warming.** The next two tracks are prepared ahead of time, inside a
  wall-clock budget, and only while something is actually playing.
* **Better matches.** Official audio, "– Topic" and lyric versions are preferred;
  covers, karaoke and reaction videos are demoted; duplicates are removed after
  ranking, not before.
* **Autoplay that does not loop.** The next track avoids the seed artist and the
  last two artists played.
* **Catalogue links play the right recording.** Spotify/Deezer/Apple links are
  matched through song.link to an exact YouTube id instead of a title search.
* **One streamer per voice chat.** A second instance runs as a standby, says so
  in `/doctor`, and refuses to start a stream instead of fighting the first one.
* **MongoDB is a real backend.** Three attempts with backoff on boot, tuned pool,
  a live ping and size report in `/dbstats`, and a one-time import of an existing
  `vyron.json` so switching never empties the bot.
* **Installable Mini App.** Web app manifest with real icons, an offline shell
  that keeps the app openable without a network, an offline banner, and a reload
  chip when a new build is waiting.
* **Cheaper first paint.** three.js loads once, after the shell is idle, and is
  skipped entirely on Save-Data or 2G. The lock screen shows a real scrubber.

### 1.8.0

* Short-lived browser tokens (`POST /v1/token`), idempotent downloads
  (`Idempotency-Key`), a real readiness probe, and a documented `API_TOKEN_SECRET`.

### 1.7.0

* Persisted source health with Prometheus gauges, `/v1/sources?probe=1`, mid-song
  recovery, and a single-source registry behind every fallback.

### 1.6.0

* Audius as a self-hosting audio source, plus the Spotify/Deezer/Apple/SoundCloud
  catalogue readers and YouTube Music links.

### 1.5.0

* JioSaavn, one registry that backs every source, and `/v1` key management that
  can edit a key instead of revoking it.

### 1.4.0

* `/play`, `/cplay` and `/song` collapsed into one surface with automatic media
  detection — the media kind is detected, never commanded.

## API

### 2.3

* `GET /v1/ready` — 503 with `Retry-After` until the voice engine and downloader
  are up; `/v1/health` stays 200 throughout.
* Per-key daily/monthly quotas on requests **and** bytes; exceeding one answers
  `429 quota_exceeded` naming the cap.
* `POST /v1/token` — short-lived, scoped browser tokens.
* `Idempotency-Key` on `POST /v1/downloads`.

### 2.2

* Measured source probing (`?probe=1`), health that survives a restart, and
  Prometheus gauges for it.

### 2.1

* `/v1/sources` and `/v1/sources/{name}`, richer `/v1/me`, key detail and
  non-destructive `PATCH`.

### 2.0

* Hashed keys, scopes, expiry, rotation, admin endpoints, metrics, canonical REST
  routes, OpenAPI 3.1, a single error envelope and request ids.

### 1.0

* The original download, search, metadata, lyrics, keys and docs.

## Documentation

* `/v1/docs` is generated from the running deployment: endpoint table, scopes,
  error table, rate limits, metrics, a troubleshooting page and this changelog —
  always the version that is actually serving.
* `README.md` — setup, deploy targets, commands, troubleshooting.
* `TROUBLESHOOTING.md` — the long form, with the commands that answer each symptom.
