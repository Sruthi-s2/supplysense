from app.speech_text import clean, sentences


def test_markdown_is_removed_but_words_are_kept():
    text = "## Overdue\n**Harbor Foods** owes `INV-104`. See [the invoice](https://x.test/i/1).\n- one\n- two"
    assert clean(text) == "Overdue. Harbor Foods owes INV-104. See the invoice. one. two."


def test_tables_become_lists_and_links_are_not_read_out():
    text = "| Invoice | Amount |\n|---|---|\n| INV-1 | $40 |\nDetails: https://example.test/a"
    assert clean(text) == "Invoice, Amount. INV-1, $40. Details: the link on screen."


def test_sentences_split_and_long_ones_are_cut():
    assert sentences("First one. Second one! Third?") == ["First one.", "Second one!", "Third?"]
    long = "word, " * 60
    parts = sentences(long, max_chars=100)
    assert all(len(p) <= 100 for p in parts) and len(parts) > 2
    assert sentences("```only code```") == []
