from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from html import unescape
from typing import Any, AsyncGenerator, Optional

from langchain_core.runnables import Runnable, RunnableConfig, RunnableLambda

from app.core.settings import (
    COUNTRY_CODE_TO_NAME,
    COUNTRY_NAME_TO_CODE,
    DEFAULT_ARTICLES_LIMIT,
    TOPIC_TO_CATEGORY,
)
from app.services import news_service
from app.services.llm_service import astream_words
from app.services.news_tools_service import _clamp_limit
from app.services.observability_logger import log_event, short_text


NEWS_CATEGORIES = [
    "business", "crime", "domestic", "education", "entertainment", "environment",
    "food", "health", "lifestyle", "politics", "science", "sports", "technology",
    "top", "tourism", "world",
]

CATEGORY_ALIASES = {
    "tech": "technology",
    "ai": "technology",
    "artificial intelligence": "technology",
    "coding": "technology",
    "startup": "business",
    "business": "business",
    "finance": "business",
    "financial": "business",
    "stock": "business",
    "stocks": "business",
    "market": "business",
    "shares": "business",
    "cricket": "sports",
    "football": "sports",
    "soccer": "sports",
    "match": "sports",
    "t20": "sports",
    "t20i": "sports",
    "odi": "sports",
    "test match": "sports",
    "ipl": "sports",
    "rain": "environment",
    "rains": "environment",
    "rainfall": "environment",
    "monsoon": "environment",
    "weather": "environment",
    "flood": "environment",
    "climate": "environment",
    "tour": "tourism",
    "travel": "tourism",
    "pilgrimage": "tourism",
    "palkhi": "tourism",
    "wari": "tourism",
}

STOP_QUERY_WORDS = {
    "give", "me", "show", "fetch", "get", "latest", "top", "recent", "news",
    "headline", "headlines", "article", "articles", "updates", "update", "about",
    "on", "for", "please", "can", "you", "based", "the", "a", "an", "of",
    "related", "this", "same", "more", "no", "nope", "want", "need", "kindly",
    "trending", "general", "summary", "scene", "tell", "provide", "find",
}

WEATHER_TERMS = {
    "rain", "rains", "rainfall", "weather", "monsoon", "imd", "flood", "floods",
    "storm", "alert", "cyclone", "cloudburst", "downpour", "precipitation",
    "rainy", "orange alert", "red alert", "yellow alert",
}
CRICKET_TERMS = {
    "cricket", "t20", "t20i", "odi", "test", "ipl", "world cup", "match", "score",
    "fixture", "squad", "wicket", "batting", "bowling", "bcci", "icc", "ind", "eng",
    "india", "england", "kohli", "virat", "rohit", "dhoni", "stokes", "shreyas",
    "samson", "gambhir", "surya", "suryavanshi",
}
SPORTS_TERMS = CRICKET_TERMS | {
    "sports", "sport", "football", "soccer", "hockey", "badminton", "tennis", "wimbledon",
    "olympics", "athlete", "athletics", "kabaddi", "chess", "fifa", "goal", "league",
    "tournament", "final", "semi-final", "semifinal", "player", "team", "win", "loss",
}
PALKHI_TERMS = {
    "palkhi", "pandharpur", "wari", "vitthal", "vithoba", "ashadhi", "maharashtra",
    "pilgrimage", "devotees", "warkari", "wari", "dindi",
}
INDIA_TERMS = {"india", "indian", "bharat", "delhi", "mumbai", "pune", "maharashtra", "hyderabad", "bengaluru", "chennai", "gujarat", "rajasthan", "telangana", "odisha", "kerala", "karnataka", "jammu", "kashmir"}

CATEGORY_KEYWORDS = {
    "sports": SPORTS_TERMS,
    "environment": WEATHER_TERMS | {"climate", "pollution", "forest", "wildlife", "heatwave", "temperature"},
    "technology": {"technology", "tech", "ai", "artificial intelligence", "software", "chip", "semiconductor", "cyber", "data", "app", "google", "apple", "microsoft", "openai", "nvidia", "coding", "robotics"},
    "business": {"business", "company", "market", "stock", "stocks", "shares", "finance", "economy", "economic", "revenue", "profit", "bank", "trade", "deal", "investment", "ipo", "fund"},
    "politics": {"politics", "government", "minister", "election", "party", "parliament", "court", "law", "policy", "president", "prime minister", "mla", "mp"},
    "health": {"health", "hospital", "medicine", "medical", "doctor", "disease", "drug", "vaccine", "healthcare"},
    "tourism": {"tourism", "travel", "tourist", "pilgrimage", "palkhi", "wari", "pandharpur", "hotel", "trip", "destination"},
    "entertainment": {"entertainment", "film", "movie", "actor", "actress", "bollywood", "music", "series", "emmy"},
    "crime": {"crime", "police", "murder", "arrest", "fraud", "scam", "court", "accused", "investigation", "theft"},
    "science": {"science", "research", "scientist", "study", "space", "nasa", "discovery", "physics"},
    "education": {"education", "school", "college", "university", "student", "exam", "teacher"},
    "food": {"food", "restaurant", "cuisine", "meal", "recipe", "chef"},
    "lifestyle": {"lifestyle", "fashion", "home", "relationship", "fitness", "wellness"},
}

NEGATIVE_BY_CATEGORY = {
    "sports": {"duckduckgo", "browser", "youtube ads", "emmy", "hbo", "netflix", "phone hacking", "daily mail", "politics", "gstr", "tax", "data centre", "whatsapp username", "stock market", "horoscope"},
    "environment": {"stock market", "horoscope", "shopping", "emmy", "football"},
    "tourism": {"stock market", "tax", "gstr", "whatsapp", "semiconductor"},
}

KNOWN_ENTITY_EXPANSIONS = {
    ("virat", "kohli"): [
        "Virat Kohli cricket latest news",
        "Virat Kohli India cricket news",
        "Virat Kohli IPL India latest update",
    ],
    ("vaibhav", "suryavanshi"): [
        "Vaibhav Suryavanshi cricket latest news",
        "Vaibhav Suryavanshi India cricket news",
        "Vaibhav Suryavanshi IPL U19 cricket news",
    ],
}


@dataclass
class FetchPlan:
    message: str
    limit: int
    country_code: str | None
    country_name: str | None
    category: str | None
    query: str | None
    query_candidates: list[str]
    explicit_query: bool
    used_context: bool
    wants_summary_style: str | None = None
    correction_retry: bool = False
    strict_mode: bool = True
    debug_notes: list[str] = field(default_factory=list)


def _clean_html(value: str | None) -> str:
    if not value:
        return ""
    text = unescape(str(value))
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("<![CDATA[", "").replace("]]>", "")
    return text


def _article_to_dict(article: Any) -> dict:
    if hasattr(article, "model_dump"):
        data = article.model_dump()
    elif isinstance(article, dict):
        data = dict(article)
    else:
        data = {
            "title": getattr(article, "title", None),
            "description": getattr(article, "description", None),
            "source_name": getattr(article, "source_name", None),
            "link": getattr(article, "link", None),
            "pubDate": getattr(article, "pubDate", None),
            "image_url": getattr(article, "image_url", None),
        }
    if "url" in data and not data.get("link"):
        data["link"] = data.get("url")
    if "source" in data and not data.get("source_name"):
        data["source_name"] = data.get("source")
    if "published_date" in data and not data.get("pubDate"):
        data["pubDate"] = data.get("published_date")
    return {
        "title": _clean_html(data.get("title")) or "Untitled headline",
        "description": _clean_html(data.get("description")) or "",
        "source_name": _clean_html(data.get("source_name")) or "Unknown source",
        "link": str(data.get("link") or "").strip(),
        "pubDate": str(data.get("pubDate") or "").strip(),
        "image_url": str(data.get("image_url") or "").strip(),
    }


def _articles_from_result(result: dict) -> list[dict]:
    if not isinstance(result, dict):
        return []
    return [_article_to_dict(article) for article in (result.get("results") or [])]


def _context_messages(payload: dict) -> list[dict]:
    return payload.get("context_messages") or []


def _msg_metadata(msg: dict) -> dict:
    return msg.get("metadata") or msg.get("message_metadata") or {}


def _latest_query_from_context(payload: dict) -> str:
    for msg in reversed(_context_messages(payload)):
        if msg.get("role") == "assistant" and msg.get("intent") == "fetch_news":
            metadata = _msg_metadata(msg)
            query = metadata.get("last_user_query") or metadata.get("query") or metadata.get("winning_query")
            if query:
                return str(query)
    return ""


def _latest_user_topic_from_context(payload: dict) -> str:
    query = _latest_query_from_context(payload)
    if query:
        return query
    for msg in reversed(_context_messages(payload)):
        if msg.get("role") == "user":
            content = (msg.get("content") or "").strip()
            if content and content.lower() not in {"yes", "ok", "okay", "hmm", "give me more news article", "give me more news articles"}:
                return content
    return ""


def _extract_limit(message: str, preferences: dict) -> int:
    text = (message or "").lower()
    for pattern in [
        r"top\s+(\d+)",
        r"fetch\s+(\d+)",
        r"show\s+(?:me\s+)?(\d+)",
        r"get\s+(?:me\s+)?(\d+)",
        r"give\s+(?:me\s+)?(\d+)",
        r"(\d+)\s+(?:latest\s+)?(?:news|headlines|articles|updates)",
        r"(\d+)\s+latest",
    ]:
        match = re.search(pattern, text)
        if match:
            return _clamp_limit(int(match.group(1)))
    return _clamp_limit(preferences.get("limit") or DEFAULT_ARTICLES_LIMIT)


def _message_requests_world(message: str) -> bool:
    text = (message or "").lower()
    return any(phrase in text for phrase in ["world news", "global news", "international news", "world headlines", "global headlines", "top world", "top global"])


def _country_from_message(message: str) -> str | None:
    text = (message or "").lower()
    for name, code in COUNTRY_NAME_TO_CODE.items():
        if name and re.search(rf"\b{re.escape(name)}\b", text):
            return code or None
    if re.search(r"\busa\b|\bu\.s\.\b|\bus\b|america|united states", text):
        return "us"
    if re.search(r"\buk\b|britain|united kingdom", text):
        return "gb"
    if re.search(r"\buae\b|emirates", text):
        return "ae"
    return None


def _country_name(code: str | None) -> str | None:
    if not code:
        return None
    return COUNTRY_CODE_TO_NAME.get(code, code)


def _country_from_message_or_preferences(message: str, preferences: dict) -> tuple[str | None, str | None]:
    if _message_requests_world(message):
        return None, None
    country = _country_from_message(message)
    if country:
        return country, _country_name(country)
    pref_code = preferences.get("country_code") or None
    return pref_code, _country_name(pref_code)


def _explicit_category(message: str) -> str | None:
    text = (message or "").lower()
    for alias, category in CATEGORY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", text):
            return category
    for category in NEWS_CATEGORIES:
        if re.search(rf"\b{re.escape(category)}\b", text):
            return category
    for topic, category in TOPIC_TO_CATEGORY.items():
        if re.search(rf"\b{re.escape(topic.lower())}\b", text):
            return category
    return None


def _category_from_message_or_preferences(message: str, preferences: dict, explicit_query: bool) -> str | None:
    explicit = _explicit_category(message)
    if explicit:
        return explicit
    # Apply selected preference as a hard default only for vague/latest/top/news requests.
    # Do not override named event/person queries unless the preference is already clearly related.
    topics = preferences.get("topics") or []
    pref_category = None
    if topics:
        first = str(topics[0]).strip()
        pref_category = TOPIC_TO_CATEGORY.get(first) or (first.lower() if first.lower() in NEWS_CATEGORIES else None)
    if explicit_query:
        text = (message or "").lower()
        if pref_category == "sports" and any(t in text for t in ["cricket", "t20", "odi", "match", "kohli", "suryavanshi", "sports"]):
            return "sports"
        if pref_category == "environment" and any(t in text for t in WEATHER_TERMS):
            return "environment"
        if pref_category == "tourism" and any(t in text for t in ["palkhi", "wari", "pilgrimage", "travel", "tourism"]):
            return "tourism"
        return None
    return pref_category


def _clean_query(message: str) -> str:
    text = (message or "").strip()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[?!.]+$", "", text)
    text = re.sub(r"\b(no\s+no|nope|nah|wrong|incorrect|not what i had given|not what i asked)\b", " ", text, flags=re.I)
    text = re.sub(r"\b(can you|could you|please|kindly|i want to know|i need|tell me|show me|give me|fetch|get|provide me|find me)\b", " ", text, flags=re.I)
    text = re.sub(r"\b(top|latest|recent|breaking|trending)\b", " ", text, flags=re.I)
    text = re.sub(r"\b(\d+)\b", " ", text)
    text = re.sub(r"\b(news|headlines|headline|articles|article|updates|update)\b", " ", text, flags=re.I)
    text = re.sub(r"\b(related\s+to|based\s+on|same as|more on|more about|about|regarding)\b", " ", text, flags=re.I)
    text = re.sub(r"\b(this|same|more|scene|general|summary|summaries)\b", " ", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" -:;,.	\n")
    return text


def _meaningful_tokens(query: str) -> list[str]:
    return [w for w in re.findall(r"[A-Za-z0-9]+", query or "") if len(w) >= 2 and w.lower() not in STOP_QUERY_WORDS]


def _has_named_entity(original: str, cleaned: str) -> bool:
    lower = (cleaned or original or "").lower()
    known = ["virat kohli", "vaibhav suryavanshi", "palkhi", "pandharpur", "ashadhi wari", "u.s. iran", "us iran", "india england", "india vs england"]
    if any(k in lower for k in known):
        return True
    # Two or more capitalized words usually means a person/company/event.
    caps = re.findall(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b", original or "")
    return bool(caps)


def _is_specific_query(message: str) -> bool:
    text = (message or "").lower()
    cleaned = _clean_query(message)
    tokens = _meaningful_tokens(cleaned)
    if any(term in text for term in [" vs ", " v ", "t20", "t20i", "odi", "cricket", "match", "rain", "rainfall", "weather", "monsoon", "imd", "conflict", "war", "election", "earthquake", "flood", "stock", "market", "share", "company", "palkhi", "wari", "kohli", "suryavanshi"]):
        return True
    if _has_named_entity(message, cleaned):
        return True
    return len(tokens) >= 3


def _is_correction_request(text: str) -> bool:
    lowered = (text or "").lower()
    return any(phrase in lowered for phrase in [
        "not what i", "not what i had given", "not what i asked", "wrong result", "wrong results",
        "irrelevant", "unrelated", "this is not", "no no", "again properly",
    ])


def _query_from_message(payload: dict) -> tuple[str | None, bool, bool]:
    message = payload.get("message") or ""
    text = message.lower().strip()

    if _is_correction_request(text):
        prior = _latest_user_topic_from_context(payload)
        cleaned = _clean_query(prior)
        return (cleaned or prior or None), bool(cleaned or prior), True

    if text in {"yes", "yes please", "ok", "okay", "sure", "do it"}:
        prior = _latest_user_topic_from_context(payload)
        cleaned = _clean_query(prior)
        return (cleaned or prior or None), bool(cleaned or prior), False

    if any(phrase in text for phrase in [
        "based on the match", "about the match", "match news", "same match",
        "related to this", "based on this", "more news", "more articles",
        "more news articles", "give me more", "related to same", "more updates",
    ]):
        prior = _latest_user_topic_from_context(payload)
        cleaned_prior = _clean_query(prior)
        if cleaned_prior:
            return cleaned_prior, True, False

    cleaned = _clean_query(message)

    if not cleaned or cleaned.lower() in {"world", "global", "today", "latest"}:
        return None, False, False

    if _is_specific_query(message):
        return cleaned, True, False

    if any(prefix in text for prefix in ["about ", "on "]):
        return cleaned, True, False

    return None, False, False


def _add_unique(candidates: list[str], query: str) -> None:
    q = re.sub(r"\s+", " ", (query or "")).strip()
    if q and q.lower() not in [c.lower() for c in candidates]:
        candidates.append(q)


def _expand_query(query: str | None, message: str, country_code: str | None, category: str | None) -> list[str]:
    text = f"{message} {query or ''}".lower()
    candidates: list[str] = []
    country = COUNTRY_CODE_TO_NAME.get(country_code or "", "")

    if query:
        _add_unique(candidates, query)

    for key_terms, expansions in KNOWN_ENTITY_EXPANSIONS.items():
        if all(term in text for term in key_terms):
            for item in expansions:
                _add_unique(candidates, item)

    if "india" in text and "england" in text and any(t in text for t in ["t20", "cricket", "match", "series"]):
        for q in [
            "India England T20 cricket match latest news",
            "IND vs ENG T20 cricket latest update",
            "India vs England T20I series latest cricket news",
            "India England cricket T20 score squad injury update",
        ]:
            _add_unique(candidates, q)

    if WEATHER_TERMS & set(re.findall(r"[a-z]+", text)):
        country_name = country or ("India" if "india" in text else "")
        for q in [
            f"{country_name} rainfall monsoon IMD weather rain alert" if country_name else f"{query or 'rain'} rainfall monsoon weather",
            f"{query or ''} rainfall monsoon weather IMD flood",
            f"{country_name} rain conditions monsoon latest news" if country_name else "rain conditions monsoon latest news",
        ]:
            _add_unique(candidates, q)

    if "palkhi" in text or "wari" in text or "pandharpur" in text:
        for q in [
            "Palkhi pilgrimage Maharashtra Pandharpur Wari latest news",
            "Ashadhi Wari Palkhi Maharashtra latest updates",
            "Pandharpur Wari pilgrimage Maharashtra news",
            "Maharashtra Warkari Palkhi procession news",
        ]:
            _add_unique(candidates, q)

    if category == "sports":
        base_country = country or ("India" if "india" in text else "")
        if not query or query.lower() in {"sports", "sports in india", "indian sports"}:
            for q in [
                f"{base_country} sports latest news" if base_country else "sports latest news",
                f"{base_country} cricket football sports headlines" if base_country else "cricket football sports headlines",
                f"{base_country} sports tournament match score update" if base_country else "sports tournament match score update",
            ]:
                _add_unique(candidates, q)
        elif not any(t in text for t in ["cricket", "t20", "odi", "football", "tennis", "sports"]):
            _add_unique(candidates, f"{query} sports")

    if category == "technology" and query:
        _add_unique(candidates, f"{query} technology tech AI")
    if category == "business" and query:
        _add_unique(candidates, f"{query} business market finance")
    if category == "tourism" and query:
        _add_unique(candidates, f"{query} travel tourism pilgrimage")

    if not candidates and category:
        base = f"{country} {category} news" if country else f"{category} news"
        _add_unique(candidates, base)

    if not candidates and country:
        _add_unique(candidates, f"{country} latest news")
        _add_unique(candidates, f"{country} headlines today")

    return candidates[:7]


def _keywords_for_relevance(query: str | None, category: str | None, country_code: str | None = None) -> set[str]:
    words: set[str] = set()
    if query:
        words.update(w.lower() for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) >= 3 and w.lower() not in STOP_QUERY_WORDS)
    if category and category != "top":
        words.add(category.lower())
        words.update(CATEGORY_KEYWORDS.get(category, set()))
    if words & WEATHER_TERMS:
        words.update(WEATHER_TERMS)
    if {"cricket", "t20", "t20i", "india", "england", "match", "kohli", "virat", "suryavanshi"} & words:
        words.update(CRICKET_TERMS)
    if "palkhi" in words or "wari" in words or "pandharpur" in words:
        words.update(PALKHI_TERMS)
    # For explicit country news searches, country words help but are not the only criteria.
    if country_code == "in" and (query or category):
        words.update(INDIA_TERMS if category is None else set())
    return words


def _article_text(article: dict) -> str:
    return " ".join(str(article.get(key) or "") for key in ["title", "description", "source_name"]).lower()


def _keyword_hits(text: str, keywords: set[str]) -> int:
    hits = 0
    for word in keywords:
        if not word:
            continue
        if " " in word:
            if word in text:
                hits += 2
        elif re.search(rf"\b{re.escape(word)}\b", text):
            hits += 1
    return hits


def _score_article(article: dict, keywords: set[str], query: str | None, category: str | None, country_code: str | None) -> float:
    text = _article_text(article)
    title = (article.get("title") or "").lower()
    score = float(_keyword_hits(text, keywords))
    if query:
        q_tokens = _meaningful_tokens(query)
        if q_tokens:
            q_hits = sum(1 for token in q_tokens if re.search(rf"\b{re.escape(token.lower())}\b", text))
            score += q_hits * 1.2
            # Require all words for known person/event names where possible.
            if len(q_tokens) <= 3 and q_hits == len(q_tokens):
                score += 3.0
        if query.lower() in text:
            score += 4.0

    if category == "sports" and _keyword_hits(text, SPORTS_TERMS) > 0:
        score += 3.0
    if category == "environment" and _keyword_hits(text, WEATHER_TERMS) > 0:
        score += 3.0
    if category == "tourism" and _keyword_hits(text, CATEGORY_KEYWORDS["tourism"]) > 0:
        score += 2.0

    for bad in NEGATIVE_BY_CATEGORY.get(category or "", set()):
        if bad in text:
            score -= 4.0

    if query and any(bad in text for bad in ["horoscope", "shopping deal", "amazon prime day", "casino", "sweepstakes"]):
        score -= 3.0

    # Query-specific hard penalties.
    q_lower = (query or "").lower()
    if "virat" in q_lower or "kohli" in q_lower:
        if not ("virat" in text or "kohli" in text):
            score -= 8.0
    if "suryavanshi" in q_lower:
        if "suryavanshi" not in text and "vaibhav" not in text:
            score -= 8.0
    if "palkhi" in q_lower or "wari" in q_lower or "pandharpur" in q_lower:
        if _keyword_hits(text, PALKHI_TERMS) == 0:
            score -= 8.0
    if ("t20" in q_lower or "england" in q_lower) and "india" in q_lower:
        if _keyword_hits(text, {"india", "ind", "england", "eng", "t20", "t20i", "cricket"}) < 2:
            score -= 6.0
    return score


def _dedupe_articles(articles: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for article in articles:
        key = (article.get("link") or article.get("title") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(article)
    return unique


def _required_threshold(query: str | None, category: str | None, strict: bool) -> float:
    if not strict:
        return 0.0
    q = (query or "").lower()
    if "virat" in q or "kohli" in q or "suryavanshi" in q or "palkhi" in q or "pandharpur" in q or "wari" in q:
        return 3.0
    if category == "sports" or any(t in q for t in ["cricket", "t20", "match"]):
        return 2.0
    if category in {"environment", "tourism"}:
        return 2.0
    return 1.5 if query else 1.0


def _rerank_and_filter(articles: list[dict], query: str | None, category: str | None, country_code: str | None, limit: int, strict: bool) -> list[dict]:
    unique = _dedupe_articles(articles)
    keywords = _keywords_for_relevance(query, category, country_code)
    if not keywords and not strict:
        return unique[:limit]
    scored = [(article, _score_article(article, keywords, query, category, country_code)) for article in unique]
    scored.sort(key=lambda item: item[1], reverse=True)
    threshold = _required_threshold(query, category, strict)
    filtered = [article for article, score in scored if score >= threshold]
    log_event(
        "news_articles_reranked",
        query=query,
        category=category,
        country_code=country_code,
        candidate_count=len(unique),
        kept_count=len(filtered),
        threshold=threshold,
        top_scores=[round(score, 2) for _, score in scored[:5]],
    )
    return filtered[:limit]


async def _safe_news_call(name: str, *args, **kwargs) -> dict:
    func = getattr(news_service, name, None)
    if func is None:
        return {"status": "error", "totalResults": 0, "results": [], "error": f"news_service.{name} not implemented"}
    # Keep NewsData sizes legal but fetch as much as possible for filtering.
    if "limit" in kwargs:
        kwargs["limit"] = _clamp_limit(kwargs["limit"])
    return await asyncio.to_thread(func, *args, **kwargs)


def _style_request(message: str, preferences: dict) -> str | None:
    text = (message or "").lower()
    if "bullet" in text or "points" in text:
        return "Bullet-Point"
    if "detailed" in text or "detail" in text:
        return "Detailed"
    if "simple" in text or "short" in text:
        return "Simple"
    return preferences.get("summary_style")


def _build_plan(payload: dict) -> FetchPlan:
    message = payload.get("message") or ""
    preferences = payload.get("preferences") or {}
    limit = _extract_limit(message, preferences)
    query, explicit_query, correction_retry = _query_from_message(payload)
    country_code, country_name = _country_from_message_or_preferences(message, preferences)
    category = _category_from_message_or_preferences(message, preferences, explicit_query)
    query_candidates = _expand_query(query, message, country_code, category)
    if not query and query_candidates:
        # category/country driven query for relevance-aware fetches
        query = query_candidates[0]
    used_context = bool(query and query != _clean_query(message))
    return FetchPlan(
        message=message,
        limit=limit,
        country_code=country_code,
        country_name=country_name,
        category=category,
        query=query,
        query_candidates=query_candidates,
        explicit_query=explicit_query,
        used_context=used_context,
        wants_summary_style=_style_request(message, preferences),
        correction_retry=correction_retry,
        strict_mode=True,
    )


async def _fetch_attempts(plan: FetchPlan) -> tuple[list[dict], str, str | None]:
    raw_articles: list[dict] = []
    # Fetch the maximum allowed candidate count, then trim after relevance filtering.
    # This gives the agent a better chance to satisfy requested counts like 6, 7, 8, 9, 10.
    fetch_limit = max(plan.limit, 10)

    # 1) Relevance-aware query attempts first. This protects specific searches.
    for candidate in plan.query_candidates:
        # with country, no category first: NewsData category+q is often too restrictive or odd.
        if plan.country_code:
            result = await _safe_news_call(
                "filter_news",
                query=candidate,
                country=plan.country_code,
                category=None,
                language="en",
                limit=fetch_limit,
            )
            articles = _articles_from_result(result)
            raw_articles.extend(articles)
            filtered = _rerank_and_filter(articles, candidate, plan.category, plan.country_code, plan.limit, strict=True)
            if filtered:
                return filtered, "fetch_news_query_country_relevance_filtered", candidate

        result = await _safe_news_call("search_news", query=candidate, language="en", limit=fetch_limit)
        articles = _articles_from_result(result)
        raw_articles.extend(articles)
        filtered = _rerank_and_filter(articles, candidate, plan.category, plan.country_code, plan.limit, strict=True)
        if filtered:
            return filtered, "fetch_news_query_relevance_filtered", candidate

    # 2) Category/country feed. Still relevance-filter if category is selected.
    if plan.country_code and plan.category:
        result = await _safe_news_call(
            "get_news_by_country_category",
            plan.country_code,
            plan.category,
            language="en",
            limit=fetch_limit,
        )
        articles = _articles_from_result(result)
        raw_articles.extend(articles)
        filtered = _rerank_and_filter(articles, plan.query, plan.category, plan.country_code, plan.limit, strict=True)
        if filtered:
            return filtered, "fetch_news_by_country_category_relevance_filtered", plan.query

    if plan.category and plan.category != "world":
        result = await _safe_news_call("get_news_by_category", plan.category, language="en", limit=fetch_limit)
        articles = _articles_from_result(result)
        raw_articles.extend(articles)
        filtered = _rerank_and_filter(articles, plan.query, plan.category, plan.country_code, plan.limit, strict=True)
        if filtered:
            return filtered, "fetch_news_by_category_relevance_filtered", plan.query

    # 3) Country-only latest. Use only when the user did not ask for a hard topic/query.
    if plan.country_code and not plan.category and not plan.query:
        result = await _safe_news_call("get_news_by_country", plan.country_code, language="en", limit=fetch_limit)
        articles = _articles_from_result(result)
        if articles:
            return _dedupe_articles(articles)[: plan.limit], "fetch_news_by_country", None

    # 4) For explicit queries/categories, never fall back to unrelated latest. Try combined raw candidates.
    if plan.query or plan.category:
        filtered = _rerank_and_filter(_dedupe_articles(raw_articles), plan.query, plan.category, plan.country_code, plan.limit, strict=True)
        return filtered, "no_relevant_articles_after_retries", plan.query

    result = await _safe_news_call("get_latest_news", language="en", limit=fetch_limit)
    articles = _articles_from_result(result)
    return _dedupe_articles(articles)[: plan.limit], "fetch_latest_news", None


def _context_label(plan: FetchPlan, winning_query: str | None, article_count: int) -> str:
    bits = []
    if plan.country_name:
        bits.append(plan.country_name)
    if plan.category and plan.category not in {"top", "world"}:
        bits.append(plan.category)
    if winning_query or plan.query:
        bits.append(f"results for '{winning_query or plan.query}'")
    if not bits:
        bits.append("latest world")
    if article_count < plan.limit:
        return " ".join(bits) + f" (found {article_count} strongly relevant article{'s' if article_count != 1 else ''})"
    return " ".join(bits)


def _format_articles_reply(articles: list[dict], plan: FetchPlan, tool_name: str, winning_query: str | None = None) -> str:
    if not articles:
        target = winning_query or plan.query or plan.message
        return (
            f"I could not find clearly relevant fresh headlines for '{target}'.\n\n"
            "I avoided showing unrelated results. Try a broader query, another country, or fewer filters."
        )

    context = _context_label(plan, winning_query, len(articles))
    if len(articles) < plan.limit:
        lines = [
            f"I found {len(articles)} strongly relevant headline{'s' if len(articles) != 1 else ''} for {context}. "
            "I am showing only relevant results instead of filling the list with unrelated news."
        ]
    else:
        lines = [f"Here are the top {len(articles)} latest {context} headlines:"]

    wants_sources = "source" in (plan.message or "").lower()
    for index, article in enumerate(articles[: plan.limit], start=1):
        title = article.get("title") or "Untitled headline"
        source = article.get("source_name") or "Unknown source"
        published = article.get("pubDate") or "Not available"
        description = article.get("description") or "No description available."
        link = article.get("link") or "Not available"
        lines.append(
            f"{index}. {title}\n"
            f"Source: {source}\n"
            f"Published: {published}\n"
            f"Description: {description[:520]}\n"
            f"URL: {link}"
        )
    if wants_sources:
        sources = []
        seen = set()
        for article in articles[: plan.limit]:
            source = article.get("source_name") or "Unknown source"
            link = article.get("link") or ""
            key = (source, link)
            if key not in seen:
                seen.add(key)
                sources.append(f"- {source}: {link or 'No URL available'}")
        if sources:
            lines.append("Sources:\n" + "\n".join(sources))
    return "\n\n".join(lines)


async def _fetch(payload: dict, config: Optional[RunnableConfig] = None) -> dict:
    plan = _build_plan(payload)

    log_event(
        "news_fetch_plan_created_v3_strict",
        message=short_text(plan.message),
        country_code=plan.country_code,
        country_name=plan.country_name,
        category=plan.category,
        query=plan.query,
        candidates=plan.query_candidates,
        limit=plan.limit,
        correction_retry=plan.correction_retry,
    )

    articles, tool_name, winning_query = await _fetch_attempts(plan)

    log_event(
        "tool_selected_by_router",
        tool_name=tool_name,
        source="deterministic_strict_relevance_router_v3",
        country_code=plan.country_code,
        category=plan.category,
        query=winning_query or plan.query,
        article_count=len(articles),
        limit=plan.limit,
    )

    reply = _format_articles_reply(articles, plan, tool_name, winning_query)

    return {
        "intent": "fetch_news",
        "reply": reply,
        "articles": articles,
        "trending": None,
        "tool_name": tool_name,
        "query": winning_query or plan.query,
        "winning_query": winning_query or plan.query,
        "last_user_query": plan.message,
        "country_code": plan.country_code,
        "category": plan.category,
    }


def build_fetch_news_chain() -> Runnable:
    log_event(
        "lcel_chain_wrapped",
        chain="fetch_news_chain",
        lcel="RunnableLambda(deterministic_strict_relevance_news_router_v3)",
        internal_lcel="query extraction + hard preference filters + retry + relevance filtering + NewsData API",
    )
    return RunnableLambda(_fetch)


async def stream_fetch_news(payload: dict, config: Optional[RunnableConfig] = None) -> AsyncGenerator[dict, None]:
    result = await _fetch(payload, config=config)
    reply = result.get("reply", "")
    async for piece in astream_words(reply):
        yield {"type": "chunk", "text": piece}
    yield {"type": "done", **result}
