from app.names import resolve, similarity

PARTNERS = ["Harbor Foods", "Ember Roasters", "Giftwell", "Northwind Traders"]


def test_sounds_alike_scores_high_and_unrelated_low():
    assert similarity("harbour foods", "Harbor Foods") > 0.95
    assert 0.78 <= similarity("hardware frauds", "Harbor Foods") < 0.90
    assert similarity("overdue invoices", "Harbor Foods") < 0.7
    assert similarity("gift well", "Giftwell") == 1.0  # spaces don't matter


def test_misheard_name_is_corrected_but_needs_confirmation():
    result = resolve("Show me the overdue invoices for hardware frauds and send them a reminder.", PARTNERS)
    assert result.text == "Show me the overdue invoices for Harbor Foods and send them a reminder."
    assert [(m.heard, m.name, m.sure) for m in result.matches] == [("hardware frauds", "Harbor Foods", False)]
    assert result.unsure == result.matches


def test_close_name_is_corrected_without_asking():
    result = resolve("any disputes with amber roasters or harbour foods?", PARTNERS)
    assert result.text == "any disputes with Ember Roasters or Harbor Foods?"
    assert all(m.sure for m in result.matches)


def test_business_words_are_left_alone():
    text = "Send a payment reminder for the overdue invoices and draft a purchase order."
    assert resolve(text, PARTNERS).text == text
    assert resolve(text, PARTNERS).matches == ()
    assert resolve("hello", []).text == "hello"


def test_two_similar_partners_means_asking():
    result = resolve("orders for harbor foods", ["Harbor Foods", "Harbor Food"])
    assert result.matches and not result.matches[0].sure
