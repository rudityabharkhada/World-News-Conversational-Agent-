from __future__ import annotations

import re
from html import unescape
from typing import Optional

import requests
from bs4 import BeautifulSoup

from app.utils.logger import logger

_URL_RE = re.compile(r"https?://[^\s)]+", re.IGNORECASE)


def extract_url(text: str) -> Optional[str]:
    match = _URL_RE.search(text or "")
    return match.group(0).rstrip(").,!?]}") if match else None


def _meta(soup: BeautifulSoup, key: str) -> str:
    for attrs in ({"property": key}, {"name": key}):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            return unescape(str(tag.get("content", "")).strip())
    return ""


def _clean_lines(lines: list[str]) -> list[str]:
    bad = [
        "cookie", "privacy policy", "terms of use", "advertisement", "subscribe",
        "enable javascript", "sign in", "log in", "all rights reserved", "newsletter",
    ]
    result: list[str] = []
    seen = set()
    for line in lines:
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) < 35:
            continue
        lowered = line.lower()
        if any(b in lowered for b in bad):
            continue
        key = lowered[:140]
        if key in seen:
            continue
        seen.add(key)
        result.append(line)
    return result


def fetch_article_text(url: str, max_chars: int = 9000) -> str:
    """Best-effort article extraction. Returns metadata if full text is blocked."""
    if not url:
        return ""

    try:
        response = requests.get(
            url,
            timeout=12,
            allow_redirects=True,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            },
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        logger.warning(f"Could not fetch article URL {url}: {exc}")
        return ""

    soup = BeautifulSoup(response.text, "html.parser")

    title = _meta(soup, "og:title") or _meta(soup, "twitter:title") or (soup.title.get_text(" ", strip=True) if soup.title else "")
    description = _meta(soup, "og:description") or _meta(soup, "twitter:description") or _meta(soup, "description")

    for tag in soup(["script", "style", "nav", "header", "footer", "form", "aside", "noscript", "svg"]):
        tag.decompose()

    article = soup.find("article")
    container = article or soup.find("main") or soup.body or soup
    paragraphs = [p.get_text(" ", strip=True) for p in container.find_all(["p", "li"])]
    clean = _clean_lines(paragraphs)

    if not clean:
        clean = _clean_lines([container.get_text(" ", strip=True)])

    parts = []
    if title:
        parts.append(f"Title: {title}")
    if description:
        parts.append(f"Description: {description}")
    if clean:
        parts.append("Article text:\n" + "\n\n".join(clean))

    return "\n\n".join(parts).strip()[:max_chars]
