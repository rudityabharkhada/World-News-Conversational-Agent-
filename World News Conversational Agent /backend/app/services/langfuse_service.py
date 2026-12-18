"""
Langfuse integration for observability and prompt management.

This version supports:
1. Langfuse chat prompts
2. Langfuse text prompts
3. Prompts that use {input}
4. Local fallback prompts if Langfuse is unavailable
5. Safe handling of accidental raw braces in text prompts
"""

from typing import List, Optional, Tuple

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from app.core.settings import LANGFUSE_ENABLED
from app.utils.logger import logger
from langfuse import Langfuse

_client = None
_client_init_attempted = False


_ALLOWED_VARIABLES = {
    "input",
    "message",
    "history",
    "preferences",
    "topics",
    "summary_style",
    "country",
    "country_code",
    "limit",
    "language",
    "article_text",
    "content",
    "topic",
    "style",
    "articles_json",
    "digest_json",
    "news_items",
}


def get_langfuse_client():
    global _client, _client_init_attempted

    if not LANGFUSE_ENABLED:
        return None

    if _client is not None:
        return _client

    if _client_init_attempted:
        return None

    _client_init_attempted = True

    try:
        from langfuse import get_client

        _client = get_client()
        return _client

    except Exception as exc:  # pragma: no cover
        logger.warning(f"Langfuse client could not be initialized: {exc}")
        return None


def get_callback_handler():
    if get_langfuse_client() is None:
        return None

    try:
        from langfuse.langchain import CallbackHandler

        return CallbackHandler()

    except Exception as exc:  # pragma: no cover
        logger.warning(f"Langfuse CallbackHandler could not be created: {exc}")
        return None


def get_trace_config(
    session_id: str,
    user_id: str,
    run_name: str,
    tags: Optional[List[str]] = None,
) -> dict:
    handler = get_callback_handler()

    config: dict = {
        "run_name": run_name,
        "metadata": {
            "langfuse_session_id": session_id,
            "langfuse_user_id": user_id,
        },
        "tags": tags or [],
    }

    if handler is not None:
        config["callbacks"] = [handler]

    return config


def _escape_unrecognized_braces(prompt_text: str) -> str:
    """
    LangChain treats {abc} as template variables.
    This keeps our allowed variables untouched and escapes every other brace.

    Example:
    - keeps {input}
    - keeps {topics}
    - escapes JSON-like { "key": "value" }
    """
    text = str(prompt_text)

    token_map = {}

    for variable in sorted(_ALLOWED_VARIABLES, key=len, reverse=True):
        placeholder = "{" + variable + "}"
        token = f"___WNA_VAR_{variable.upper()}___"

        if placeholder in text:
            text = text.replace(placeholder, token)
            token_map[token] = placeholder

    text = text.replace("{", "{{").replace("}", "}}")

    for token, placeholder in token_map.items():
        text = text.replace(token, placeholder)

    return text


def _text_prompt_to_chat_template(text_prompt: str) -> ChatPromptTemplate:
    safe_text = _escape_unrecognized_braces(text_prompt)

    return ChatPromptTemplate.from_messages(
        [
            ("system", safe_text),
        ]
    )


def get_chat_prompt(
    name: str,
    fallback_messages: List[Tuple[str, str]],
) -> ChatPromptTemplate:
    client = get_langfuse_client()

    if client is not None:
        try:
            prompt_client = client.get_prompt(
                name,
                type="chat",
                fallback=[
                    {
                        "role": role,
                        "content": content,
                    }
                    for role, content in fallback_messages
                ],
                cache_ttl_seconds=60,
            )

            langchain_messages = prompt_client.get_langchain_prompt()
            template = ChatPromptTemplate.from_messages(langchain_messages)

            return template.with_config(
                metadata={
                    "langfuse_prompt": prompt_client,
                    "langfuse_prompt_name": name,
                }
            )

        except Exception as chat_exc:  # pragma: no cover
            logger.warning(
                f"Chat prompt unavailable for '{name}', trying text prompt: {chat_exc}"
            )

        try:
            fallback_text = "\n\n".join(content for _, content in fallback_messages)

            prompt_client = client.get_prompt(
                name,
                type="text",
                fallback=fallback_text,
                cache_ttl_seconds=60,
            )

            text_prompt = getattr(prompt_client, "prompt", None)

            if text_prompt is None:
                text_prompt = prompt_client.get_langchain_prompt()

            template = _text_prompt_to_chat_template(str(text_prompt))

            return template.with_config(
                metadata={
                    "langfuse_prompt": prompt_client,
                    "langfuse_prompt_name": name,
                }
            )

        except Exception as text_exc:  # pragma: no cover
            logger.warning(f"Falling back to local prompt for '{name}': {text_exc}")

    safe_fallback_messages = [
        (role, _escape_unrecognized_braces(content))
        for role, content in fallback_messages
    ]

    return ChatPromptTemplate.from_messages(safe_fallback_messages)

def get_chat_prompt_v2(
    name: str,
    fallback_messages: List[Tuple[str, str]],
) -> ChatPromptTemplate:
    """
    Similar to get_chat_prompt, but returns a ChatPromptTemplate with a
    different config structure for Langfuse integration.
    """
    # Initialize Langfuse client
    langfuse = Langfuse()
    langfuse_prompt = langfuse.get_prompt(name, type="chat")
    compiled_messages = langfuse_prompt.compile(language="English", tone="helpful")
    
    prompt_template = ChatPromptTemplate.from_messages([
    ("system", compiled_messages[0]['content']), # System message from Langfuse
    MessagesPlaceholder(variable_name="history"), # Dynamic history placeholder
    ("human", "{message}") # User input placeholder
    ])

    return prompt_template.with_config(
        metadata={
            "langfuse_prompt": langfuse_prompt,
            "langfuse_prompt_name": name,
        }
    )