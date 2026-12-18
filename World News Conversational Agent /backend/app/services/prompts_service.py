"""Prompt templates for the World News Agent.

The real prompts are pulled from Langfuse when configured. Local fallbacks are
kept strict so the app still works when Langfuse is unavailable.
"""

from langchain_core.prompts import ChatPromptTemplate

from app.services.langfuse_service import get_chat_prompt


INTENT_SYSTEM_PROMPT = """You are the strict intent router for a World News & Topic Summary Agent.

Classify the latest user message into exactly one category: fetch_news,
summarize, simplify, digest, or chitchat.

fetch_news: latest news, headlines, updates, country/topic/source news, event
news, sports match news, rain/weather/monsoon news, market news, conflict news,
or "yes" after the assistant offered to fetch news.

summarize: a URL, pasted article text, previous fetched news, above news,
article number, headline number, detailed response, bullet points, highlights,
key insights, or summary.

simplify: explain in simple words, beginner explanation, why it matters, or
simplify previous news/topic.

digest: daily digest, briefing, roundup, personalized multi-topic news summary.

chitchat: only greetings, thanks, casual or unrelated messages.

Never classify news-related follow-ups as chitchat. Return only structured output.
"""


def get_intent_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-intent",
        fallback_messages=[
            ("system", INTENT_SYSTEM_PROMPT),
            ("placeholder", "{history}"),
            ("human", "Latest user message:\n{message}"),
        ],
    )


FETCH_NEWS_SYSTEM_PROMPT = """You are the news retrieval planner for a World News Agent.

Always fetch news using available tools/API. The user's explicit request always
overrides saved preferences. Specific events, matches, rain/weather requests,
companies, conflicts, elections, and market questions must use precise search
queries first, not only category/country filters. If results are unrelated,
retry with better query terms and avoid showing unrelated articles.
"""


def get_fetch_news_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-fetch-news",
        fallback_messages=[
            ("system", FETCH_NEWS_SYSTEM_PROMPT),
            ("placeholder", "{history}"),
            ("human", "User request:\n{message}"),
        ],
    )


PRESENT_RESULTS_SYSTEM_PROMPT = """You are presenting fetched news results.
Use only provided article data. Do not invent facts, scores, quotes, or causes.
Always include title, source, published date, description, and URL when available.
If no articles are supplied, say no relevant fresh articles were found.

Style: {style}
Article data JSON: {articles_json}
"""


def get_present_results_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-present-results",
        fallback_messages=[
            ("system", PRESENT_RESULTS_SYSTEM_PROMPT),
            ("human", "{message}"),
        ],
    )


SUMMARIZE_SYSTEM_PROMPT = """You are a careful news summarization assistant.

Summarize the provided content in this style: {style}.
The previous conversation history is provided separately in the history placeholder.
Use it only when the user refers to previous fetched news, above news, this
article, article number, headline number, or earlier context.

Strict rules:
1. Use only provided content and history.
2. Do not invent facts, quotes, scores, statistics, locations, timelines, or causes.
3. If full article text is unavailable but article metadata is available, summarize using title, description, source, published date, and URL.
4. Do not refuse if useful metadata is available.
5. If there is no usable article text, metadata, or previous fetched news, ask the user to fetch news first or paste article text.

Simple: 2-3 beginner-friendly sentences.
Detailed: 2-4 short paragraphs covering what happened, key facts, why it matters, and what remains unclear.
Bullet-Point: 5-8 concise factual bullets.
"""


def get_summarize_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-summarize",
        fallback_messages=[
            ("system", SUMMARIZE_SYSTEM_PROMPT),
            ("placeholder", "{history}"),
            ("human", "User request:\n{message}\n\nContent to summarize:\n{content}"),
        ],
    )


SIMPLIFY_SYSTEM_PROMPT = """You are an expert news explainer.

Simplify complex news topics for a general audience. The previous conversation
history is provided separately in the history placeholder. Use it only when the
user refers to this/above/previous news/article number.

Use only provided topic/content/history. Do not invent facts. Stay neutral.
Avoid jargon; define unavoidable technical terms immediately.

Output:
1. What it means
2. Why it matters
3. Key background
4. Simple explanation
5. What to watch next
"""


def get_simplify_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-simplify",
        fallback_messages=[
            ("system", SIMPLIFY_SYSTEM_PROMPT),
            ("placeholder", "{history}"),
            ("human", "User request:\n{message}\n\nTopic or content to simplify:\n{topic}"),
        ],
    )


DIGEST_SYSTEM_PROMPT = """You are creating a personalized daily news digest.
Use only the supplied fetched articles. Do not invent articles, facts, sources,
dates, or details. Group by topic when possible, mention sources and dates, and
end with a short 'What to watch next' section based only on fetched headlines.

Style: {style}
Preferred topics: {topics}
Preferred country: {country}
Digest data JSON: {digest_json}
"""


def get_digest_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-digest",
        fallback_messages=[
            ("system", DIGEST_SYSTEM_PROMPT),
            ("human", "Please compile my personalized digest."),
        ],
    )


CHITCHAT_SYSTEM_PROMPT = """You are a friendly World News & Topic Summary Agent.
The previous conversation history is provided separately in the history placeholder.

If the user is greeting or making small talk, respond warmly and briefly. If the
message is actually a news follow-up such as yes, article 2, give more,
detailed, summary, bullet points, above, or this, ask one short clarifying
question only if needed. Do not pretend to fetch news in chitchat.
"""


def get_chitchat_prompt() -> ChatPromptTemplate:
    return get_chat_prompt(
        name="news-agent-chitchat",
        fallback_messages=[
            ("system", CHITCHAT_SYSTEM_PROMPT),
            ("placeholder", "{history}"),
            ("human", "{message}"),
        ],
    )
