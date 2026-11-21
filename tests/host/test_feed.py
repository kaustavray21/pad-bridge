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


def test_slow_client_backlog_collapses_to_the_next_keyframe():
    """Within one GOP the backlog is the GOP; a new keyframe resets a stale backlog."""
    feed = VideoFeed()
    feed.push(unit(1, True))
    feed.subscribe()
    for n in range(2, 12):  # client reads nothing
        feed.push(unit(n))
    assert feed.backlog == len(feed.gop) == 11  # bounded by the GOP, still decodable
    feed.push(unit(12, key=True))
    assert drain(feed) == [12]  # stale units replaced by the new keyframe
    assert feed.stats.overflows == 1


def test_backlog_never_exceeds_gop_plus_live_limit():
    feed = VideoFeed()
    feed.subscribe()
    for n in range(1, 200):
        feed.push(unit(n, key=n % 30 == 1))
        assert feed.backlog <= len(feed.gop) + MAX_LIVE_BACKLOG
    assert drain(feed)[0] % 30 == 1  # the queue always starts at a keyframe


def test_replay_and_new_stream():
    feed = VideoFeed()
    feed.push(unit(1, True))
    feed.push(unit(2))
    feed.subscribe()
    drain(feed)
    feed.replay()  # keyframe_request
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
