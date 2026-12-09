"""The live channel: `/ws/room` is what makes the Mini App a player.

The app used to describe a voice chat from five-second polls of one document.
These tests drive the real socket against a real player state and check the
three things that matter to a listener: the clock is authoritative, a control
is a *request* whose answer everyone sees, and somebody who is not allowed to
drive the room is told so instead of silently ignored.
"""
from __future__ import annotations

import asyncio
import random
import time

import pytest
from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from vyron.core.queue import ChatState, Track
from vyron.web import live


class FakeSearch:
    """`runtime.youtube.resolve`, as far as a request is concerned."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def resolve(self, query, requester=None):
        self.asked.append(query)
        if "nothing" in query:
            return None
        return Track(id="yt7", title=f"{query} (result)", duration=200,
                     requested_name=requester[1] if requester else "")


class FakeCalls:
    """tgcalls, as far as the room is concerned: how many people are in the call."""

    def __init__(self, people: int = 3) -> None:
        self.people = people
        self.asked: list[int] = []

    async def get_participants(self, chat_id: int):
        self.asked.append(chat_id)
        return [object() for _ in range(self.people)]


def make_player(*, playing: bool = True, paused: bool = False):
    """A player with one real queue state and the methods the socket calls."""
    track = Track(id="yt1", title="Kesariya", duration=268, uploader="Arijit Singh",
                  requested_name="Asha", requested_by=42)
    state = ChatState(chat_id=-100, current=track, playing=playing)
    state.paused = paused
    state.queue = [Track(id="yt2", title="Tum Hi Ho", duration=260)]
    state.elapsed = lambda: 42.0

    def _remove(_chat, position):
        if position < 1 or position > len(state.queue):
            return None
        return state.queue.pop(position - 1)

    class Queues:
        get = staticmethod(lambda _chat: state)

        @staticmethod
        def move(_chat, source, target):
            if not (1 <= source <= len(state.queue) and 1 <= target <= len(state.queue)):
                return False
            track = state.queue.pop(source - 1)
            state.queue.insert(target - 1, track)
            return True

        @staticmethod
        def shuffle(_chat):
            random.shuffle(state.queue)
            return len(state.queue)
        remove = staticmethod(_remove)

    class Player:
        def __init__(self) -> None:
            self.queues = Queues()
            self.enqueued: list[tuple[int, str]] = []
            self.calls: list[tuple[str, object]] = []

        async def enqueue(self, chat_id, track, **_kwargs):
            self.enqueued.append((chat_id, track.id))
            if any(existing.id == track.id for existing in state.queue):
                return -1
            state.queue.append(track)
            return len(state.queue)

        async def pause(self, chat_id):
            state.paused, state.playing = True, False
            self.calls.append(("pause", chat_id))
            return True

        async def resume(self, chat_id):
            state.paused, state.playing = False, True
            self.calls.append(("resume", chat_id))
            return True

        async def toggle(self, chat_id):
            return True

        async def skip(self, chat_id):
            state.queue.clear()
            state.current = Track(id="yt3", title="Channa Mereya", duration=280)
            self.calls.append(("skip", chat_id))
            return state.current

        async def stop(self, chat_id, **_kwargs):
            state.current, state.playing = None, False
            self.calls.append(("stop", chat_id))

        async def jump(self, chat_id, position):
            if position < 1 or position > len(state.queue):
                return None
            track = state.queue.pop(position - 1)
            state.current = track
            self.calls.append(("jump", position))
            return track

        async def seek(self, chat_id, seconds):
            self.calls.append(("seek", seconds))
            return True

        async def set_volume(self, chat_id, volume):
            state.volume = volume
            self.calls.append(("volume", volume))
            return volume

        async def persist(self, chat_id):
            return None

    return Player(), state


#: The fixture's player and state, for tests that need to poke them.
HARNESS: dict[str, object] = {}


@pytest.fixture()
def app(monkeypatch):
    from aiohttp import web

    from vyron.runtime import runtime

    player, state = make_player()
    monkeypatch.setattr(runtime, "player", player, raising=False)
    monkeypatch.setattr(runtime, "calls", FakeCalls(), raising=False)
    monkeypatch.setattr(runtime, "bot", None, raising=False)
    search = FakeSearch()
    monkeypatch.setattr(runtime, "youtube", search, raising=False)
    HARNESS["search"] = search
    monkeypatch.setattr(runtime, "version", "test", raising=False)
    live.HUB.rooms.clear()

    application = web.Application()
    live.register(application)
    HARNESS["player"] = player
    HARNESS["state"] = state
    return application


def _as_owner(monkeypatch):
    """A caller the socket accepts: the configured owner, signed in."""
    from vyron.config import settings
    from vyron.web import auth

    user = auth.WebUser(
        user_id=settings.owner_id, chat_id=-100, owner=True, name="Owner", source="test"
    )

    async def identify(_request, **_kwargs):
        return user

    monkeypatch.setattr(auth, "identify", identify)
    async def _may(client, _user, _chat):
        return True

    monkeypatch.setattr(live, "_may_control", _may)
    return user


async def _read(ws, *, want: str | None = None, timeout: float = 3.0) -> dict:
    """Read messages until one of type *want* arrives."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        message = await asyncio.wait_for(ws.receive(), timeout=timeout)
        if message.type is not WSMsgType.TEXT:
            raise AssertionError(f"unexpected frame {message.type}")
        payload = message.json()
        if want is None or payload.get("t") == want:
            return payload
    raise AssertionError(f"no {want!r} message within {timeout}s")


def test_a_listener_gets_the_room_the_moment_it_connects(app, monkeypatch):
    _as_owner(monkeypatch)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                hello = await _read(ws, want="hello")
                assert hello["chat_id"] == -100
                assert hello["track"]["title"] == "Kesariya"
                assert hello["track"]["stream"] == "/api/stream/yt1"
                assert hello["position"] == pytest.approx(42.0, abs=0.5)
                assert hello["queue"][0]["title"] == "Tum Hi Ho"
                assert hello["you"]["can_control"] is True
                # participants minus the assistant itself
                assert hello["listen"] == 2

    asyncio.run(scenario())


def test_the_clock_is_pushed_between_states(app, monkeypatch):
    """`sync` is the message that lets the app interpolate instead of snap."""
    _as_owner(monkeypatch)
    monkeypatch.setattr(live, "TICK", 0.05)
    monkeypatch.setattr(live, "IDLE_TICK", 0.05)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                sync = await _read(ws, want="sync", timeout=3.0)
                assert "position" in sync and "server_time" in sync
                assert "track" not in sync, "the clock must stay cheap"
                assert sync["playing"] is True

    asyncio.run(scenario())


def test_a_control_is_a_request_and_the_answer_comes_back_with_the_state(app, monkeypatch):
    _as_owner(monkeypatch)
    monkeypatch.setattr(live, "TICK", 0.05)
    player = HARNESS["player"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "control", "action": "pause"})
                ack = await _read(ws, want="ack")
                assert ack["action"] == "pause" and ack["ok"] is True
                assert player.calls[0] == ("pause", -100)
                # …and every listener is told what the room is doing now
                state = await _read(ws, want="state")
                assert state["paused"] is True

    asyncio.run(scenario())


def test_someone_who_cannot_drive_the_room_is_told_so(app, monkeypatch):
    _as_owner(monkeypatch)

    async def _nope(_client, _user, _chat):
        return False

    monkeypatch.setattr(live, "_may_control", _nope)
    player = HARNESS["player"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "control", "action": "skip"})
                denied = await _read(ws, want="denied")
                assert denied["reason"] == "admins only"
                assert player.calls == [], "a refused tap must not move the room"

    asyncio.run(scenario())


def test_a_ping_is_answered_so_the_client_can_measure_latency(app, monkeypatch):
    _as_owner(monkeypatch)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                sent = time.time()
                await ws.send_json({"t": "ping", "id": 7})
                pong = await _read(ws, want="pong")
                assert pong["id"] == 7
                # the server's clock, not the browser's — an offset needs both
                assert abs(pong["server_time"] - sent) < 5

    asyncio.run(scenario())


def test_a_track_change_is_announced_as_an_event(app, monkeypatch):
    """The activity lane reads these; they are derived from the state diff, so
    every control path — bot command, button, app — produces the same events."""
    _as_owner(monkeypatch)
    monkeypatch.setattr(live, "TICK", 0.05)
    state = HARNESS["state"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await asyncio.sleep(0.1)
                state.current = Track(id="yt9", title="Gerua", duration=300)
                event = await _read(ws, want="event")
                assert event["kind"] == "skip"
                assert event["track_id"] == "yt9"

    asyncio.run(scenario())


def test_a_room_without_a_socket_is_torn_down(app, monkeypatch):
    """One ticker per room, and it stops when nobody is watching."""
    _as_owner(monkeypatch)
    monkeypatch.setattr(live, "TICK", 0.05)
    monkeypatch.setattr(live, "EMPTY_GRACE", 0.05)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                room = live.HUB.rooms[-100]
                ticker = room.task
                assert ticker is not None and not ticker.done()
            await asyncio.sleep(0.4)
            assert live.HUB.rooms == {}, "the ticker outlived its last listener"
            assert ticker.done(), "the clock kept ticking for nobody"

    asyncio.run(scenario())


def test_a_queue_row_can_be_played_next(app, monkeypatch):
    """Tapping a row in the deck is a jump, not a skip: it starts *that* track."""
    _as_owner(monkeypatch)
    player, state = HARNESS["player"], HARNESS["state"]
    state.queue[:] = [
        Track(id="yt2", title="Tum Hi Ho", duration=260),
        Track(id="yt5", title="Gerua", duration=300),
    ]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "control", "action": "jump", "value": 2})
                ack = await _read(ws, want="ack")
                assert ack["ok"] is True
                assert "Gerua" in ack["toast"]
                assert player.calls[-1] == ("jump", 2)
                assert state.current.id == "yt5"

    asyncio.run(scenario())


def test_a_queue_row_can_be_removed(app, monkeypatch):
    _as_owner(monkeypatch)
    state = HARNESS["state"]
    state.queue[:] = [
        Track(id="yt2", title="Tum Hi Ho", duration=260),
        Track(id="yt5", title="Gerua", duration=300),
    ]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "control", "action": "remove", "value": 1})
                ack = await _read(ws, want="ack")
                assert ack["ok"] is True and "Tum Hi Ho" in ack["toast"]
                assert [track.id for track in state.queue] == ["yt5"]

                # …and a row that has already moved is refused, not guessed at.
                await ws.send_json({"t": "control", "action": "remove", "value": 9})
                late = await _read(ws, want="ack")
                assert late["ok"] is False

    asyncio.run(scenario())


def test_anyone_in_the_room_can_ask_for_a_song(app, monkeypatch):
    """A request is not destructive — it is the `/play` everyone in the group
    already has, so it does not need admin rights, only an identity."""
    _as_owner(monkeypatch)

    async def _nobody_may_drive(_client, _user, _chat):
        return False

    monkeypatch.setattr(live, "_may_control", _nobody_may_drive)
    player, state = HARNESS["player"], HARNESS["state"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "request", "query": "kesariya"})
                ack = await _read(ws, want="ack")
                assert ack["action"] == "request" and ack["ok"] is True
                assert "kesariya" in ack["toast"]
                assert player.enqueued == [(-100, "yt7")]
                assert state.queue[-1].id == "yt7"

    asyncio.run(scenario())


def test_a_request_that_finds_nothing_says_so(app, monkeypatch):
    _as_owner(monkeypatch)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "request", "query": "nothing at all"})
                ack = await _read(ws, want="ack")
                assert ack["ok"] is False
                assert "find" in ack["toast"]

    asyncio.run(scenario())


def test_an_empty_request_never_reaches_the_search(app, monkeypatch):
    _as_owner(monkeypatch)
    search = HARNESS["search"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "request", "query": "   "})
                ack = await _read(ws, want="ack")
                assert ack["ok"] is False
                assert search.asked == []

    asyncio.run(scenario())


def test_requests_are_rate_limited_per_socket(app, monkeypatch):
    """A request is a yt-dlp search; a stranger must not be able to loop it."""
    _as_owner(monkeypatch)
    search = HARNESS["search"]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "request", "query": "one"})
                first = await _read(ws, want="ack")
                assert first["ok"] is True
                await ws.send_json({"t": "request", "query": "two"})
                second = await _read(ws, want="ack")
                assert second["ok"] is False
                assert "moment" in second["toast"].lower()
                assert len(search.asked) == 1, "the second request was searched anyway"

    asyncio.run(scenario())


def test_a_song_nobody_asked_for_is_not_added_twice(app, monkeypatch):
    _as_owner(monkeypatch)
    state = HARNESS["state"]
    state.queue[:] = [Track(id="yt7", title="already here", duration=200)]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json({"t": "request", "query": "kesariya"})
                ack = await _read(ws, want="ack")
                assert ack["ok"] is False and "already" in ack["toast"].lower()
                assert [t.id for t in state.queue] == ["yt7"]

    asyncio.run(scenario())


def test_a_dragged_row_is_moved_on_the_server(app, monkeypatch):
    """Ordering the queue is a `move`, not a remove-and-re-add: the same row
    (and its requester) must survive the trip."""
    _as_owner(monkeypatch)
    state = HARNESS["state"]
    state.queue[:] = [
        Track(id="a", title="One", duration=10),
        Track(id="b", title="Two", duration=10, requested_name="Asha"),
        Track(id="c", title="Three", duration=10),
    ]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                await ws.send_json(
                    {"t": "control", "action": "move", "value": {"from": 3, "to": 1}}
                )
                ack = await _read(ws, want="ack")
                assert ack["ok"] is True
                assert [track.id for track in state.queue] == ["c", "a", "b"]
                assert state.queue[2].requested_name == "Asha"

    asyncio.run(scenario())


def test_a_malformed_drag_is_refused_rather_than_half_applied(app, monkeypatch):
    _as_owner(monkeypatch)
    state = HARNESS["state"]
    state.queue[:] = [Track(id="a", title="One", duration=10), Track(id="b", title="Two", duration=10)]

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room?chat_id=-100") as ws:
                await _read(ws, want="hello")
                for bad in ({"from": 1}, {"from": "x", "to": 2}, {"to": 2}):
                    await ws.send_json({"t": "control", "action": "move", "value": bad})
                    ack = await _read(ws, want="ack")
                    assert ack["ok"] is False
                assert [track.id for track in state.queue] == ["a", "b"]
                # …and a position that no longer exists is refused, not clamped.
                await ws.send_json({"t": "control", "action": "move", "value": {"from": 9, "to": 1}})
                assert (await _read(ws, want="ack"))["ok"] is False
                assert [track.id for track in state.queue] == ["a", "b"]

    asyncio.run(scenario())


def test_the_socket_can_be_asked_for_its_own_chat(app, monkeypatch):
    """No `?chat_id` — a group Mini App link carries exactly one."""
    _as_owner(monkeypatch)

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            async with client.ws_connect("/ws/room") as ws:
                hello = await _read(ws, want="hello")
                assert hello["chat_id"] == -100

    asyncio.run(scenario())
