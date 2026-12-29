from desktop.web_search import augmented_question


def test_visual_hint_only_for_research_search_with_no_text_only_preference():
    result = {
        "retrieved_at": "2026-12-29",
        "results": [
            {"title": "Synthetic example", "snippet": "Trial A 10%, trial B 20%.",
             "url": "https://example.org/test"},
        ],
    }
    for question, expected in (
        ("Что говорят исследования?", True),
        ("Scientific studies", True),
        ("Research, no charts", False),
        ("Исследования без графиков", False),
        ("Исследования, только текст", False),
        ("研究，不要图表", False),
        ("Привет", False),
    ):
        rendered = augmented_question(question, result)
        assert ("Source/Источники" in rendered) is expected
        assert question in rendered
        assert "https://example.org/test" in rendered
