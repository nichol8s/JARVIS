"""One Playwright owner thread per assistant. No personal browser profile."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
import os
import subprocess
from urllib.parse import urlencode, urlsplit, parse_qs

from tools.local import APPS
from tools.registry import Refused


class BrowserUnavailable(Refused):
    pass


def youtube_url(query):
    return "https://www.youtube.com/results?" + urlencode({"search_query": query})


def fallback_search(browser, query):
    url = youtube_url(query)
    try:
        if browser == "default":
            os.startfile(url)
        else:
            subprocess.Popen([executable(browser), url], shell=False)
    except (OSError, Refused) as exc:
        raise Refused("Couldn't open the YouTube search link.") from exc
    return f"Sent the YouTube search for {query} to your browser. Results unverified."


def executable(name):
    for key in ["brave", "edge", "chrome"] if name == "default" else [name]:
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            path = Path(os.environ.get(base, "")) / APPS[key][1]
            if path.is_absolute() and path.is_file():
                return str(path)
    raise Refused("I couldn't locate the selected browser.")


class BrowserManager:
    def __init__(self, name):
        self.name = name
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.driver = self.browser = self.page = None
        self.results = None
        self.pending = None

    def run(self, name, args, stop):
        future = self.pool.submit(self.perform, name, args, stop)
        for _ in range(300):
            if stop.is_set():
                future.cancel()
                raise InterruptedError()
            try:
                return future.result(0.1)
            except Refused as exc:
                raise BrowserUnavailable(str(exc)) from exc
            except TimeoutError:
                continue
        future.cancel()
        raise BrowserUnavailable("Browser timed out. Please check the active tab.")

    def close(self):
        def cleanup():
            if self.driver:
                self.driver.stop()

        self.pool.submit(cleanup)
        self.pool.shutdown(wait=False)

    def perform(self, name, args, stop):
        from playwright.sync_api import sync_playwright, Error

        if stop.is_set():
            raise InterruptedError()
        if not self.driver:
            self.driver = sync_playwright().start()
        try:
            if name == "browser":
                self.name = args["name"]
            if not self.browser or not self.browser.is_connected() or name == "browser":
                if self.browser and self.browser.is_connected():
                    if getattr(self, "active_name", "") == self.name:
                        self.page = self.context.new_page()
                        self.results = None
                        return f"Opened a new {self.name} tab."
                    # Leave the previous managed window open until session end.
                self.active_name = self.name
                self.browser = self.driver.chromium.launch(
                    executable_path=executable(self.name), headless=False, timeout=12000
                )
                self.context = self.browser.new_context()
                self.page = self.context.new_page()
                self.results = None
            if self.page.is_closed() and (name in ("play_result", "media", "volume", "seek") or (name == "navigation" and args["action"] != "new tab")):
                raise Refused("The managed tab was closed. Open the intended page again.")
            if self.page.is_closed():
                self.results = None
                self.pending = None
                self.page = (
                    next(iter(self.context.pages), None) or self.context.new_page()
                )
            p = self.page
            p.set_default_timeout(9000)
            if stop.is_set():
                raise InterruptedError()
            if name == "browser":
                return f"Opened {self.name}."
            if name == "navigation":
                return self.navigate(args["action"])
            if name in ("web_search", "resume_search"):
                if name == "web_search":
                    self.pending = args["query"]
                    self.goto(
                        "https://www.google.com/search?"
                        + urlencode({"q": self.pending})
                    )
                try:
                    p.locator("#search a h3").first.wait_for(timeout=5500)
                except Error:
                    raise Refused(
                        "Google needs your attention. Check the managed tab, then say Continue."
                    )
                url = urlsplit(p.url)
                if url.hostname != "www.google.com" or parse_qs(url.query).get("q") != [
                    self.pending
                ]:
                    raise Refused("The Google results don't match the original query.")
                result = "Google results for " + self.pending + "."
                self.pending = None
                return result
            if name == "youtube_open":
                self.goto("https://www.youtube.com/")
                if urlsplit(p.url).hostname != "www.youtube.com":
                    raise Refused("Please complete the browser prompt first.")
                return "Opened YouTube."
            if name == "youtube_search":
                self.results = None
                query = args["query"]
                self.goto(youtube_url(query))
                if not self.is_results(query):
                    raise Refused("YouTube redirected the search. Check the browser.")
                from playwright.sync_api import TimeoutError as PlaywrightTimeout
                for attempt in range(30):
                    if stop.is_set():
                        raise InterruptedError()
                    try:
                        self.videos().first.wait_for(state="visible", timeout=500)
                        break
                    except PlaywrightTimeout:
                        if not self.is_results(query) or attempt == 29:
                            raise Refused("Cannot verify YouTube results. Check the tab for a consent prompt.") from None
                if stop.is_set():
                    raise InterruptedError()
                if not self.is_results(query):
                    raise Refused("YouTube redirected before results loaded.")
                self.results = query
                return f"Here are the YouTube results for {query}."
            if urlsplit(p.url).hostname != "www.youtube.com":
                raise Refused("Open a YouTube video in the assistant browser first.")
            if name == "play_result":
                if not self.results or not self.is_results(self.results):
                    raise Refused(
                        "Search YouTube first so I know which results you mean."
                    )
                link = self.videos().nth(args["index"] - 1)
                title = link.inner_text().strip()
                if stop.is_set():
                    raise InterruptedError()
                link.click()
                p.wait_for_url("**/watch?*")
                p.wait_for_function(
                    "() => {const v=document.querySelector('video');return v && !v.paused && v.currentTime>0}"
                )
                return "Playback started on " + title[:110] + "."
            video = p.locator("video").first
            action = args.get("action", name)
            script = {
                "pause": "v=>{v.pause();return v.paused}",
                "resume": "async v=>{await v.play();return !v.paused}",
                "mute": "v=>{v.muted=true;return v.muted}",
                "unmute": "v=>{v.muted=false;return !v.muted}",
                "seek": "(v,a)=>{let t=Math.max(0,v.currentTime+a.seconds);v.currentTime=t;return Math.abs(v.currentTime-t)<1}",
                "volume": "(v,a)=>{v.volume=a.percent/100;return Math.round(v.volume*100)==a.percent}",
            }[action]
            if not video.evaluate(script, args):
                raise Refused("Playback change couldn't be verified.")
            return "Video updated · " + action
        except Error as exc:
            raise Refused(
                "I couldn't verify the browser action. Check connectivity or a consent prompt."
            ) from exc

    def goto(self, url):
        response = self.page.goto(url, wait_until="domcontentloaded", timeout=12000)
        if not response or not response.ok:
            raise Refused("The site did not return a successful response.")

    def videos(self):
        return self.page.locator('ytd-video-renderer a[href^="/watch?"][title]')

    def is_results(self, query):
        url = urlsplit(self.page.url)
        return (
            url.hostname == "www.youtube.com"
            and url.path == "/results"
            and parse_qs(url.query).get("search_query") == [query]
        )

    def navigate(self, action):
        p = self.page
        if action == "new tab":
            self.page = p.context.new_page()
            return "Opened a new tab."
        if action == "close tab":
            p.close()
            if not p.is_closed():
                raise Refused("The tab is still open.")
            self.results = self.pending = None
            if self.context.pages:
                self.page = self.context.pages[-1]
            return "Closed the managed tab."
        if action.startswith("scroll"):
            p.mouse.wheel(0, 600 if action.endswith("down") else -600)
        if action in ("go back", "go forward", "refresh"):
            {"go back": p.go_back, "go forward": p.go_forward, "refresh": p.reload}[
                action
            ](wait_until="domcontentloaded")
        return p.title() or "No page title."
