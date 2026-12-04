from clipfactory.textlayout import fit_text, get_font, wrap


def test_wrap_fits_width_and_keeps_words():
    f = get_font(80)
    text = "Как начать учить Python в 2026 году и не бросить через неделю"
    lines = wrap(text, f, 900)
    assert len(lines) > 1
    assert all(f.getlength(ln) <= 900 for ln in lines)
    assert " ".join(lines) == text


def test_hanging_prepositions_not_at_line_end():
    f = get_font(80)
    lines = wrap("Сила привычки в повседневной жизни и в работе", f, 900)
    for ln in lines[:-1]:
        assert ln.split()[-1].lower() not in {"в", "и", "к", "с", "о", "у", "а", "на", "не"}


def test_long_word_is_split():
    f = get_font(80)
    lines = wrap("Сверхдлинноесловобезпробеловкотороеточноневлезет", f, 500)
    assert len(lines) > 1
    assert all(f.getlength(ln) <= 500 for ln in lines)


def test_cyrillic_glyphs_render():
    f = get_font(60)
    assert f.getlength("Ж") > 10 and f.getbbox("Щ")[2] > 0


def test_fit_text_shrinks():
    f, lines, lh = fit_text("очень " * 40, 800, 400, 120)
    assert len(lines) * lh <= 400 or f.size <= 28
