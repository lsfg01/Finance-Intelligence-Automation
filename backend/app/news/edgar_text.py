"""Extract short, attributable evidence from a Form 8-K and its press exhibit."""

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit


ARCHIVES = "https://www.sec.gov/Archives/edgar/data/"
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,179}\.html?", re.I)
ITEM = re.compile(r"(?im)^\s*(?:item\s+)?([1-9]\.\d{2})\b")
BLOCKS = {"div", "p", "br", "tr", "li", "h1", "h2", "h3", "h4", "section"}
HEADINGS = {"h1", "h2", "h3", "h4"}
HIDDEN = {"head", "style", "script", "ix:header", "ix:hidden"}
PERSON = r"[A-Z][\w’'-]+(?:\s+(?:[A-Z][\w’'-]+|[A-Z]\.)){1,4}"
ROLE = re.compile(r"\b(?:chief\s+\w+(?:\s+\w+){0,3}\s+officer|CEO|CFO|COO|CTO|president|director|chair|treasurer)\b", re.I)
DATE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2}), (\d{4})\b")
MONTHS = "January February March April May June July August September October November December".split()
APPOINTMENT = r"reinstated|reappointed|appointed|elected|named"
DEPARTURE = r"resigned|retired"
ROLE_END = r"(?=\s*,?\s+(?:effective|beginning|succeeding|following)\b|[.;!?]|$)"
ACTIVE = re.compile(
    rf"(?:^|[,;] )(?P<actor>[^,;.!?]{{1,100}}?) (?P<cite>(?P<verb>(?i:{APPOINTMENT})) "
    rf"(?P<person>{PERSON}) (?:as|to serve as) (?P<role>[^;!?]{{1,160}}?)){ROLE_END}",
)
PASSIVE_OR_DEPARTURE = re.compile(
    rf"(?:^|[,;] )(?P<cite>(?P<person>{PERSON}) "
    rf"(?:(?:was|has been) (?P<passive>(?i:{APPOINTMENT}))|(?P<departed>(?i:{DEPARTURE}))) "
    rf"(?:as|from (?:the position of |his position as |her position as )?)\s*(?P<role>[^;!?]{{1,160}}?)){ROLE_END}",
)
HEADLINE_ACTION = re.compile(
    r"\b(?:reinstates?|appoints?|elects?|names?|resigns?|retires?|acquires?|completes?|"
    r"announces?|reports?|enters?|declares?|launches?|raises?|lowers?|files?|agrees?)\b", re.I,
)
BOILERPLATE = re.compile(r"^(?:form 8-k\b|press release\b|exhibit\b|ex-\d|for immediate release\b|item\b)", re.I)
ASSERTS_GOVERNANCE = re.compile(r"\b(?:board(?: of directors)?|company|corporation|committee)\b", re.I)
NONFACT = re.compile(
    r"\b(?:if|would|could|might|(?-i:may)|plans?|planned|propos\w+|expect\w+|intend\w+|not|subject to|pending|upon)\b",
    re.I,
)
VAGUE_HEADLINE = re.compile(r"\b(?:leadership (?:changes?|updates?)|management updates?|corporate updates?)$", re.I)


def archive_folder(cik: str, accession: str) -> str:
    return f"{ARCHIVES}{int(cik)}/{accession.replace('-', '')}/"


def archive_document(folder: str, href: str) -> str | None:
    # A direct file in the same official accession, including SEC's relative exhibit links.
    try:
        parsed = urlsplit(urljoin(folder, href.strip()))
    except (ValueError, UnicodeError):
        return None
    if parsed.query or parsed.fragment or parsed.scheme != "https" or parsed.netloc != "www.sec.gov":
        return None
    target = parsed.geturl()
    if target.startswith(folder) and FILE.fullmatch(target.removeprefix(folder)):
        return target
    return None


class FilingHTML(HTMLParser):
    def __init__(self, body: bytes):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.digest = sha256(body).hexdigest()
        self.headings: list[str] = []
        self.heading: tuple[str, int] | None = None
        self.hidden: list[str] = []
        self.links: list[tuple[str, str, str]] = []
        self.link: tuple[str, list[str]] | None = None
        self.row: list[str] | None = None
        self.row_links: list[tuple[str, str]] = []
        try:
            self.feed(body.decode("utf-8-sig"))
        except UnicodeDecodeError:
            self.feed(body.decode("cp1252", errors="replace"))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in HIDDEN:
            self.hidden.append(tag)
        if self.hidden:
            return
        values = dict(attrs)
        if tag == "tr":
            self.row, self.row_links = [], []
        if tag in BLOCKS:
            self.parts.append("\n")
        if tag in HEADINGS:
            self.heading = (tag, len(self.parts))
        if tag == "a" and values.get("href"):
            self.link = (values["href"], [])

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in BLOCKS:
            self.parts.append("\n")
        if self.heading and tag == self.heading[0]:
            self.headings.append(collapse("".join(self.parts[self.heading[1]:])))
            self.heading = None
        if tag == "a" and self.link:
            href, parts = self.link
            item = (href, collapse("".join(parts)))
            if self.row is not None:
                self.row_links.append(item)
            else:
                self.links.append((*item, ""))
            self.link = None
        if tag == "tr" and self.row is not None:
            context = collapse("".join(self.row))
            self.links.extend((*item, context) for item in self.row_links)
            self.row = None
        if tag in {"td", "th"} and self.row is not None:
            self.row.append(" ")

    def handle_data(self, data):
        if self.hidden:
            return
        data = re.sub(r"\s+", " ", data)
        self.parts.append(data)
        if self.link:
            self.link[1].append(data)
        if self.row is not None:
            self.row.append(data)

    @property
    def lines(self) -> tuple[str, ...]:
        return tuple(line for text in "".join(self.parts).splitlines() if (line := collapse(text)))


def collapse(text: str) -> str:
    return " ".join(text.split())


def explicit_date(text: str) -> date | None:
    match = DATE.search(text)
    if match:
        month, day, year = match.groups()
        try:
            return date(int(year), MONTHS.index(month) + 1, int(day))
        except ValueError:
            pass
    return None


@dataclass(frozen=True)
class Event:
    person: str
    action: str
    role: str
    excerpt: str
    on: date | None


def personnel_events(filing: FilingHTML) -> tuple[Event, ...]:
    text = "\n".join(filing.lines)
    headings = list(ITEM.finditer(text))
    events = []
    for index, heading in enumerate(headings):
        if heading[1] != "5.02":
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        section = text[heading.end():end]
        # Sentence breaks at punctuation before a capitalized word preserve the rendered excerpt.
        for sentence in re.split(r"(?<=[!?])\s+|(?<=\.)\s+(?=[A-Z][a-z]|\n)", section):
            sentence = collapse(sentence)
            match = ACTIVE.search(sentence)
            if match and (not ASSERTS_GOVERNANCE.search(match["actor"]) or NONFACT.search(match["actor"])):
                match = None
            if match is None:
                match = PASSIVE_OR_DEPARTURE.search(sentence)
            if not match or NONFACT.search(sentence[:match.start("cite")]) or not ROLE.search(match["role"]):
                continue
            if len(match["cite"].split()) > 25 or NONFACT.search(match["role"]):
                continue
            action = next(match.groupdict()[key] for key in ("verb", "passive", "departed")
                          if match.groupdict().get(key))
            lead = sentence[:match.start("cite")]
            on = explicit_date(lead) if lead.startswith("On ") else None
            events.append(Event(match["person"], action.lower(), match["role"].strip(), match["cite"], on))
    return tuple(dict.fromkeys(events))


def press_document(filing: FilingHTML, folder: str) -> tuple[str, str] | None:
    candidates = set()
    for href, label, row in filing.links:
        exhibit = re.search(r"(?<![\d.])99\.\d+\b", row or label)
        if exhibit and re.search(r"\bpress release\b", label, re.I):
            if url := archive_document(folder, href):
                candidates.add((url, f"Exhibit {exhibit[0]}"))
    return next(iter(candidates)) if len(candidates) == 1 else None


def issuer_headline(filing: FilingHTML, *, press: bool = False) -> str | None:
    lines = filing.headings + (list(filing.lines[:8]) if press else [])
    for line in lines:
        if (5 <= len(line.split()) <= 25 and len(line) <= 180
                and not BOILERPLATE.match(line) and HEADLINE_ACTION.search(line)
                and not line.endswith((".", ";", ":")) and not NONFACT.search(line) and not DATE.search(line)
                and not VAGUE_HEADLINE.search(line)):
            return line
    return None


@dataclass(frozen=True)
class FilingText:
    title: str
    excerpt: str
    kind: str
    url: str
    section: str
    digest: str
    event_on: date | None


def extract_filing(filing: FilingHTML, url: str, issuer: str, exhibit: tuple[str, bytes, str] | None) -> FilingText | None:
    events = personnel_events(filing)
    if exhibit:
        exhibit_url, exhibit_body, section = exhibit
        try:
            press = FilingHTML(exhibit_body)
        except (ValueError, AssertionError):
            press = None
        if press and (title := issuer_headline(press, press=True)):
            return FilingText(title, title, "original", exhibit_url, section, press.digest,
                              headline_event_on(title, events))
    if title := issuer_headline(filing):
        return FilingText(title, title, "original", url, "Encabezado del documento principal", filing.digest,
                          headline_event_on(title, events))
    if len(events) != 1:
        return None
    event = events[0]
    verb = event.action if event.action in {"resigned", "retired"} else f"was {event.action}"
    title = f"{issuer} · {event.person} {verb} as {event.role}"
    return FilingText(title, event.excerpt, "constructed", url, "Item 5.02", filing.digest, event.on)


def headline_event_on(title: str, events: tuple[Event, ...]) -> date | None:
    dates = {
        event.on for event in events
        if re.search(rf"\b{re.escape(event.person.split()[-1])}\b", title, re.I)
        and re.search(rf"\b{re.escape(event.action.removesuffix('ed'))}\w*\b", title, re.I)
    }
    return next(iter(dates)) if len(dates) == 1 else None
