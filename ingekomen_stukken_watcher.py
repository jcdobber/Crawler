#!/usr/bin/env python3
import argparse
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterable, List, Optional
import xml.etree.ElementTree as ET


DEFAULT_URL = "https://raadvanalmere.nl/page/ingekomen-stukken"
DEFAULT_STATE_FILE = ".ingekomen_state.json"
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; IngekomenStukkenWatcher/1.0)"


@dataclass(frozen=True)
class LinkItem:
    url: str
    title: str


class LinkExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._links: List[LinkItem] = []
        self._current_href: Optional[str] = None
        self._current_text: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[tuple]) -> None:
        if tag != "a":
            return
        attrs_dict = dict(attrs)
        href = attrs_dict.get("href")
        if href:
            self._current_href = href
            self._current_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag != "a":
            return
        if self._current_href:
            text = " ".join(self._current_text).strip()
            self._links.append(LinkItem(url=self._current_href, title=text))
        self._current_href = None
        self._current_text = []

    def handle_data(self, data: str) -> None:
        if self._current_href:
            stripped = data.strip()
            if stripped:
                self._current_text.append(stripped)

    @property
    def links(self) -> List[LinkItem]:
        return self._links


class TextExtractor(HTMLParser):
    def __init__(self, allowed_tags: Iterable[str]) -> None:
        super().__init__()
        self._allowed = set(allowed_tags)
        self._capture = False
        self._chunks: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[tuple]) -> None:
        if tag in self._allowed:
            self._capture = True

    def handle_endtag(self, tag: str) -> None:
        if tag in self._allowed:
            self._capture = False

    def handle_data(self, data: str) -> None:
        if not self._capture:
            return
        text = data.strip()
        if text:
            self._chunks.append(text)

    def text(self) -> str:
        return " ".join(self._chunks)


def fetch_url(url: str, user_agent: str, timeout: int) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def parse_rss(content: str) -> List[LinkItem]:
    root = ET.fromstring(content)
    items = []
    for item in root.findall(".//item"):
        link = (item.findtext("link") or "").strip()
        title = (item.findtext("title") or "").strip()
        if link:
            items.append(LinkItem(url=link, title=title))
    return items


def normalize_links(base_url: str, links: Iterable[LinkItem]) -> List[LinkItem]:
    normalized = []
    for link in links:
        absolute = urllib.parse.urljoin(base_url, link.url)
        normalized.append(LinkItem(url=absolute, title=link.title))
    return normalized


def filter_links(
    base_url: str,
    links: Iterable[LinkItem],
    link_regex: Optional[str],
) -> List[LinkItem]:
    base = urllib.parse.urlparse(base_url)
    pattern = re.compile(link_regex) if link_regex else None
    filtered = []
    for link in links:
        parsed = urllib.parse.urlparse(link.url)
        if parsed.netloc and parsed.netloc != base.netloc:
            continue
        if pattern and not pattern.search(link.url):
            continue
        if link.url.rstrip("/") == base_url.rstrip("/"):
            continue
        filtered.append(link)
    return filtered


def summarize_text(text: str, max_sentences: int, max_chars: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    summary = " ".join(sentences[:max_sentences]).strip()
    if len(summary) > max_chars:
        summary = summary[:max_chars].rsplit(" ", 1)[0] + "…"
    return summary


def extract_summary(
    html: str,
    max_sentences: int,
    max_chars: int,
    allowed_tags: Iterable[str],
) -> str:
    extractor = TextExtractor(allowed_tags)
    extractor.feed(html)
    return summarize_text(extractor.text(), max_sentences, max_chars)


def load_state(path: str) -> set:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
            return set(data.get("seen", []))
    except FileNotFoundError:
        return set()
    except json.JSONDecodeError:
        return set()


def save_state(path: str, seen: set) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"seen": sorted(seen)}, handle, indent=2, ensure_ascii=False)


def discover_links(
    url: str,
    user_agent: str,
    timeout: int,
    rss_url: Optional[str],
) -> List[LinkItem]:
    content = fetch_url(rss_url or url, user_agent, timeout)
    if rss_url:
        return parse_rss(content)
    parser = LinkExtractor()
    parser.feed(content)
    return parser.links


def run_once(args: argparse.Namespace) -> int:
    seen = load_state(args.state_file)
    try:
        links = discover_links(args.url, args.user_agent, args.timeout, args.rss_url)
    except (urllib.error.URLError, ET.ParseError) as exc:
        print(f"Kon de pagina niet ophalen: {exc}")
        return 1

    normalized = normalize_links(args.url, links)
    filtered = filter_links(args.url, normalized, args.link_regex)

    new_items = [item for item in filtered if item.url not in seen]
    if args.max_items:
        new_items = new_items[: args.max_items]

    if not new_items:
        print("Geen nieuwe stukken gevonden.")
    else:
        for item in new_items:
            title = item.title or "Nieuw stuk"
            summary = ""
            try:
                detail_html = fetch_url(item.url, args.user_agent, args.timeout)
                summary = extract_summary(
                    detail_html,
                    args.max_sentences,
                    args.max_chars,
                    args.allowed_tags,
                )
            except urllib.error.URLError:
                summary = ""

            print("\n" + "=" * 72)
            print(title)
            print(item.url)
            if summary:
                print("Samenvatting:")
                print(summary)
            else:
                print("Samenvatting: (geen tekst gevonden)")
            print("=" * 72)

    seen.update(item.url for item in new_items)
    save_state(args.state_file, seen)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Houd nieuwe ingekomen stukken in de gaten en geef samenvattingen.",
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="Pagina met ingekomen stukken.")
    parser.add_argument(
        "--rss-url",
        default=None,
        help="Optionele RSS-feed URL als die beschikbaar is.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=600,
        help="Interval in seconden tussen controles.",
    )
    parser.add_argument(
        "--state-file",
        default=DEFAULT_STATE_FILE,
        help="Bestand om reeds geziene stukken op te slaan.",
    )
    parser.add_argument(
        "--link-regex",
        default=None,
        help="Reguliere expressie om relevante links te filteren.",
    )
    parser.add_argument(
        "--max-sentences",
        type=int,
        default=2,
        help="Maximaal aantal zinnen in de samenvatting.",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=400,
        help="Maximaal aantal tekens in de samenvatting.",
    )
    parser.add_argument(
        "--allowed-tags",
        nargs="+",
        default=["p", "li"],
        help="HTML-tags die meetellen voor de samenvatting.",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=None,
        help="Maximaal aantal nieuwe stukken per run.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Voer slechts één check uit en stop.",
    )
    parser.add_argument(
        "--user-agent",
        default=DEFAULT_USER_AGENT,
        help="User-Agent string voor HTTP requests.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=15,
        help="Timeout in seconden voor HTTP requests.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.once:
        return run_once(args)

    while True:
        exit_code = run_once(args)
        if exit_code != 0:
            print(f"Wachten {args.interval} seconden voor de volgende poging...")
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
