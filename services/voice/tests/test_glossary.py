from app.asr import _repeats_glossary, glossary


def test_glossary_has_vocabulary_then_clean_unique_names():
    text = glossary("invoice, dispute", ["Harbor Foods", "  harbor   foods ", "Ember\nRoasters", "", "x" * 100], 10)
    assert text == f"Glossary: invoice, dispute, Harbor Foods, Ember Roasters, {'x' * 60}."


def test_glossary_keeps_only_the_first_names():
    assert glossary("invoice", [f"Partner {n}" for n in range(5)], 2) == "Glossary: invoice, Partner 0, Partner 1."


def test_repeated_glossary_is_not_speech():
    prompt = glossary("overdue invoices, payment reminder", [], 10)
    assert _repeats_glossary("Overdue invoices, payment reminder.", prompt)
    assert not _repeats_glossary("Send a payment reminder to Harbor Foods", prompt)
