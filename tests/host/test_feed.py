import asyncio

import pytest
from padbridge.capture.feed import MAX_LIVE_BACKLOG, VideoFeed
from padbridge.capture.pipeline import EncodedUnit
from padbridge.protocol.framing import Channel
from padbridge.protocol.video import Reassembler


def unit(n, key=False):
    return EncodedUnit(bytes([n]) * 10, n * 1000, key)


def drain(feed):
    out = []
    while feed.backlog:
        out.append(feed._queue.popleft())
    return [u.data[0] for u in out]


def test_unsubscribed_feed_only_caches_the_gop():
    feed = VideoFeed()
    for n, key in [(1, False), (2, True), (3, False), (4, False)]:
        feed.push(unit(n, key))
    assert [u.data[0] for u in feed.gop] == [2, 3, 4]  # units before the first key are useless
    assert feed.backlog == 0
    feed.push(unit(5, key=True))
    assert [u.data[0] for u in feed.gop] == [5]


def test_subscribe_replays_gop_then_live_units():
    feed = VideoFeed()
    for n, key in [(1, True), (2, False)]:
        feed.push(unit(n, key))
    feed.subscribe()
    feed.push(unit(3))
    assert drain(feed) == [1, 2, 3]


def test_slow_client_drops_backlog_and_waits_for_a_fresh_keyframe():
    """Regression: overflow used to resend the cached GOP, replaying old frames on the tablet."""
    forced = []
    feed = VideoFeed(force_keyframe=lambda: forced.append(1))
    feed.push(unit(1, True))
    feed.subscribe()
    drain(feed)  # client has shown the keyframe
    for n in range(2, 2 + MAX_LIVE_BACKLOG + 1):  # client reads nothing
        feed.push(unit(n))
    assert forced == [1] and feed.backlog == 0 and feed.stats.overflows == 1
    feed.push(unit(20))  # deltas after the overflow are not sent
    assert feed.backlog == 0 and feed.waiting == MAX_LIVE_BACKLOG  # still behind
    feed.push(unit(21, key=True))  # the fresh keyframe resumes the stream
    feed.push(unit(22))
    assert drain(feed) == [21, 22]


def test_backlog_stays_bounded_and_never_starts_with_old_frames():
    feed = VideoFeed()
    feed.subscribe()
    for n in range(1, 200):
        feed.push(unit(n, key=n % 30 == 1))
        assert feed.backlog <= MAX_LIVE_BACKLOG
    queued = drain(feed)
    assert queued == sorted(queued)  # only ever moves forward in time


def test_rate_limited_keyframe_request_is_retried_while_waiting():
    """Regression: a second request within 1 s left an idle screen frozen for up to 30 s."""
    now, forced = [10.0], []
    feed = VideoFeed(force_keyframe=lambda: forced.append(now[0]), clock=lambda: now[0])
    feed.subscribe()
    feed.request_fresh_keyframe()
    feed.push(unit(1, True))
    now[0] = 10.2
    feed.request_fresh_keyframe()  # inside the rate limit
    feed.push(unit(2))
    assert forced == [10.0]
    now[0] = 11.1
    feed.push(unit(3))
    assert forced == [10.0, 11.1]


def test_replay_and_new_stream():
    feed = VideoFeed()
    feed.push(unit(1, True))
    feed.push(unit(2))
    feed.subscribe()
    drain(feed)
    feed.replay()  # new subscriber view
    assert drain(feed) == [1, 2]
    epoch = feed.new_stream()
    assert epoch == 2 and feed.gop == [] and feed.backlog == 0
    feed.push(unit(3))  # delta without key in the new stream: nothing to send
    assert feed.backlog == 0


async def test_next_waits_for_units_and_submit_is_thread_safe():
    feed = VideoFeed(asyncio.get_running_loop())
    feed.subscribe()
    waiter = asyncio.create_task(feed.next())
    await asyncio.sleep(0.01)
    assert not waiter.done()
    await asyncio.to_thread(feed.submit, unit(9, True))
    au = await asyncio.wait_for(waiter, 1)
    assert au.data[0] == 9 and au.keyframe and au.stream_epoch == 1


@pytest.mark.parametrize("n", [1])
def test_access_units_round_trip_through_chunking(n):
    from padbridge.protocol.video import chunk_access_unit

    feed = VideoFeed()
    feed.push(EncodedUnit(b"x" * 150_000, 5, True))
    au = feed.gop[0]
    r = Reassembler()
    out = [r.push(f) for f in chunk_access_unit(au)]
    assert out[-1] == au and all(f.channel is Channel.VIDEO for f in chunk_access_unit(au))
