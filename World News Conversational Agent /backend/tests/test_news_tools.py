def test_clamp_limit_min_and_max():
    from app.services.news_tools_service import _clamp_limit
    assert _clamp_limit(1) == 5
    assert _clamp_limit(5) == 5
    assert _clamp_limit(10) == 10
    assert _clamp_limit(99) == 10


def test_news_tools_are_registered():
    from app.services.news_tools_service import ALL_NEWS_TOOLS
    tool_names = [tool.name.lower() for tool in ALL_NEWS_TOOLS]
    assert len(tool_names) >= 5
    assert any("country" in name for name in tool_names)
    assert any("category" in name for name in tool_names)
