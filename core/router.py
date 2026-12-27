import re
from tools.registry import step
from tools.local import APPS, SITES


def parse(text):
    q = re.sub(
        r"^(?:jarvis[ ,]+|can you |could you |please )+", "", text.strip(), flags=re.I
    ).rstrip(".?!")
    q = re.sub(r"\byou\s+tube\b", "YouTube", " ".join(q.split()), flags=re.I)
    low = " ".join(q.lower().split())
    if low in {
        "play the first one",
        "play first result",
        "play the first result",
        "play the first video",
    }:
        return [step("play_result", index=1)]
    if low in {
        "pause",
        "resume",
        "mute",
        "unmute",
        "pause the video",
        "resume the video",
    }:
        return [step("media", action=low.split()[0])]
    m = re.fullmatch(r"(?:skip|seek|go) (forward|back) (\d{1,3}) seconds?", low)
    if m:
        return [step("seek", seconds=int(m[2]) * (-1 if m[1] == "back" else 1))]
    m = re.fullmatch(r"(?:set )?(?:video )?volume (?:to )?(\d{1,3})%?", low)
    if m:
        return [step("volume", percent=int(m[1]))]
    if low in {
        "go back",
        "go forward",
        "refresh",
        "page title",
        "scroll down",
        "scroll up",
        "close tab",
        "new tab",
    }:
        return [step("navigation", action=low)]
    browser = re.match(r"open (brave|edge|chrome)(?:,? (?:and |then )?|,\s*)", q, re.I)
    prefix = []
    if browser:
        prefix.append(step("browser", name=browser[1].lower()))
        q = q[browser.end() :]
    play = re.search(
        r",? (?:and |then )+(?:play|open) (?:the )?first(?: one| result| video)?$",
        q,
        re.I,
    )
    if play:
        q = q[: play.start()]
    patterns = [
        r"(?:open|go to|launch) youtube,? (?:and |then )*(?:search|look up|find)(?: for)? (.+)",
        r"(?:search|find|look up)(?: on)? youtube(?: for)? (.+)",
        r"(?:open|search|find|look up|show me)(?: for)? (.+?) (?:in|on) youtube",
        r"(?:find|show me|search for) (.+? videos?)",
        r"(?:i want to watch|play|watch) (.+?)(?: on youtube)?",
    ]
    for pattern in patterns:
        m = re.fullmatch(pattern, q, re.I)
        if m:
            query = m[1].strip(" \"'")
            plan = prefix + [step("youtube_open"), step("youtube_search", query=query)]
            if play or q.lower().startswith("play "):
                plan.append(step("play_result", index=1))
            return plan
    m = re.fullmatch(r"(?:search(?: google)?(?: for)?|google|look up) (.+)", q, re.I)
    if m and not play:
        return prefix + [step("web_search", query=m[1])]
    if low.startswith(("open ", "launch ", "start ")):
        name = low.split(" ", 1)[1]
        if name.startswith("the ") and name[4:] in APPS:
            name = name[4:]
        if name in APPS:
            return [step("open_application", application=name)]
        if name in SITES:
            return [step("open_website", site=name)]
    return None
