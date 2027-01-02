import pytest
from padbridge.nearby import Nearby
from padbridge.search import FINISHED, IDLE, SEARCH_SECONDS, SEARCHING, Search

TAB = Nearby("0b7d52e19c3fa684", "Tab")


class Browser:
    """Like NearbyBrowser: stopping forgets what was found."""

    def __init__(self):
        self.found, self.error, self.running, self.starts, self.fails = [], "", False, 0, ""

    def start(self):
        self.running, self.error = not self.fails, self.fails
        self.starts += 1

    def stop(self):
        self.running, self.found = False, []


class Timer:
    def __init__(self):
        self.waiting = []

    def __call__(self, seconds, call):
        entry = (seconds, call)
        self.waiting.append(entry)
        return lambda: self.waiting.remove(entry)

    def fire(self):
        self.waiting.pop()[1]()


@pytest.fixture
def parts():
    browser, timer, changes = Browser(), Timer(), []
    search = Search(browser, timer, lambda: changes.append(search.state))
    return search, browser, timer, changes


def test_nothing_is_searched_until_asked(parts):
    search, browser, timer, changes = parts
    assert search.state == IDLE and browser.starts == 0 and not timer.waiting and not changes


def test_a_search_ends_by_itself_and_keeps_its_results(parts):
    search, browser, timer, changes = parts
    search.start()
    assert browser.running and [s for s, _ in timer.waiting] == [SEARCH_SECONDS] == [30.0]
    browser.found = [TAB]
    search.changed()
    timer.waiting[0][1]()
    assert not browser.running and search.state == FINISHED and search.found == [TAB]
    assert changes == [SEARCHING, SEARCHING, FINISHED] and not timer.waiting
    browser.found = []
    search.changed()  # a late answer
    assert search.found == [TAB]


def test_clicking_again_does_not_make_it_longer(parts):
    search, browser, timer, _ = parts
    search.start()
    search.start()
    assert browser.starts == 1 and len(timer.waiting) == 1
    search.finish()
    search.start()
    assert browser.starts == 2 and browser.running and search.found == []


def test_leaving_the_page_stops_it_and_forgets(parts):
    search, browser, timer, changes = parts
    search.start()
    browser.found = [TAB]
    search.changed()
    del changes[:]
    search.clear()
    assert not browser.running and not timer.waiting and not changes
    assert search.state == IDLE and search.found == []


def test_a_search_that_cannot_work_ends_at_once(parts):
    search, browser, timer, _ = parts
    browser.fails = "no Avahi"
    search.start()
    assert search.state == FINISHED and search.error == "no Avahi" and not timer.waiting
    browser.fails = ""
    search.start()
    assert search.state == SEARCHING and search.error == ""
