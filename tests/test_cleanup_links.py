"""Split-URL link repair: Marker sometimes starts a PDF link annotation a few
characters into a printed URL, so the visible URL is split around the link."""

from __future__ import annotations

from pathlib import Path

from pagespeak.services._cleanup_links import repair_split_url_links


def test_leading_character_outside_the_link_is_pulled_in() -> None:
    line = "h[ttps://harbour.example/1371-tidy-the-actions](https://harbour.example/1371-tidy-the-actions)"
    assert repair_split_url_links(line) == (
        "[https://harbour.example/1371-tidy-the-actions]"
        "(https://harbour.example/1371-tidy-the-actions)"
    )


def test_url_split_on_both_sides_of_the_link_is_rejoined() -> None:
    line = (
        "https://[acme-notes.](https://acme-notes.example/dedicated-query-builders)"
        "example/dedicated-query-builders"
    )
    url = "https://acme-notes.example/dedicated-query-builders"
    assert repair_split_url_links(line) == f"[{url}]({url})"


def test_surrounding_text_that_is_not_part_of_the_url_stays() -> None:
    line = "See h[ttps://x.example/a](https://x.example/a). Then read on."
    assert (
        repair_split_url_links(line)
        == "See [https://x.example/a](https://x.example/a). Then read on."
    )


def test_every_split_link_on_a_line_is_repaired() -> None:
    line = (
        "h[ttps://x.example/a](https://x.example/a) and h[ttps://x.example/b](https://x.example/b)"
    )
    assert repair_split_url_links(line) == (
        "[https://x.example/a](https://x.example/a) and [https://x.example/b](https://x.example/b)"
    )


def test_link_whose_text_is_not_part_of_its_url_is_untouched() -> None:
    for line in (
        "[H](https://harbourlight.example/doc/current/workflow.html)arbour Light's workflow package",
        "Head over to [Mara's talk](https://video.example/watch?v=f4) [Online.](https://video.example/watch?v=f4)",
        "a handy package: [Acme Data](https://acme.example/docs/acme-data).",
    ):
        assert repair_split_url_links(line) == line, line


def test_text_inside_the_url_without_touching_text_that_completes_it_is_untouched() -> None:
    line = "the [docs](https://acme.example/docs) page and acme.example/[docs](https://acme.example/docs)"
    assert repair_split_url_links(line) == line


def test_image_ref_is_untouched() -> None:
    line = "h![ttps://x.example/a.png](https://x.example/a.png)"
    assert repair_split_url_links(line) == line


def test_inline_code_is_untouched() -> None:
    line = "Run `h[ttps://x.example/a](https://x.example/a)` or see h[ttps://x.example/b](https://x.example/b)"
    assert repair_split_url_links(line) == (
        "Run `h[ttps://x.example/a](https://x.example/a)` or see [https://x.example/b](https://x.example/b)"
    )


def test_cleanup_repairs_prose_and_leaves_a_code_fence_alone() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    text = (
        "h[ttps://x.example/a](https://x.example/a)\n\n"
        "```markdown\nh[ttps://x.example/b](https://x.example/b)\n```\n"
    )
    out = cleanup_markdown(text)
    assert "[https://x.example/a](https://x.example/a)" in out, out
    assert "h[ttps://x.example/b](https://x.example/b)" in out, out


def test_cleanup_repairs_a_url_whose_visible_underscores_marker_escaped() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    out = cleanup_markdown("h[ttps://x.example/a\\_b](https://x.example/a_b)\n")
    assert out == "[https://x.example/a_b](https://x.example/a_b)\n", out


def test_a_label_found_twice_in_its_target_is_rejoined_where_the_text_completes_it() -> None:
    url = "https://x.example/x"
    assert repair_split_url_links(f"https://x.example/[x]({url})") == f"[{url}]({url})"
    assert repair_split_url_links(f"https://[x]({url}).example/x") == f"[{url}]({url})"


def test_a_whole_url_whose_target_took_the_sentences_punctuation_is_untouched() -> None:
    for line in (
        "For patents, see [http://patents.example](http://patents.example.).",
        "Mission site: [https://space.example/a](https://space.example/a.).",
        "Read [https://x.example/a](https://x.example/a,), then go on.",
        "Is it [https://x.example/a](https://x.example/a?)?",
    ):
        assert repair_split_url_links(line) == line, line


def test_a_split_url_is_rejoined_whatever_follows_it() -> None:
    url = "https://x.example/a."
    assert repair_split_url_links(f"h[ttps://x.example/a]({url}).") == f"[{url}]({url})"
    assert repair_split_url_links(f"[https://x.example/]({url})a.") == f"[{url}]({url})"


def test_an_image_ref_whose_text_and_the_text_after_it_spell_its_target_is_untouched() -> None:
    line = "![https://x.example/a](https://x.example/a.png).png"
    assert repair_split_url_links(line) == line


def test_characters_one_rejoin_takes_are_not_taken_again_by_the_next_link() -> None:
    line = "h[ttps://a.example/](https://a.example/h)h[ttps://b.example](https://b.example)"
    assert repair_split_url_links(line) == (
        "[https://a.example/h](https://a.example/h)[ttps://b.example](https://b.example)"
    )


def test_a_link_that_would_start_right_after_a_bang_or_backslash_is_left_as_written() -> None:
    for line in (
        "Try it now!h[ttps://x.example/a](https://x.example/a)",
        "Wow!https://[x.example/](https://x.example/a)a and more",
        "C:\\h[ttps://x.example/a](https://x.example/a) is the URL",
    ):
        assert repair_split_url_links(line) == line, line
    line = "Wow! h[ttps://x.example/a](https://x.example/a)"
    assert repair_split_url_links(line) == "Wow! [https://x.example/a](https://x.example/a)"


def test_a_link_whose_bracket_has_a_backslash_before_it_is_left_as_written() -> None:
    for line in (
        "\\[https://x.example/](https://x.example/a)a here",
        "https://x.example/a\\[b](https://x.example/a\\b) here",
        "https://x.example/a\\\\[b](https://x.example/a\\\\b) here",
    ):
        assert repair_split_url_links(line) == line, line


def test_a_link_whose_taken_characters_end_in_a_bang_or_backslash_before_a_bracket_is_left() -> (
    None
):
    from pagespeak.services._cleanup import cleanup_markdown

    for line in (
        "h[ttps://a.example/x](https://a.example/x!)![fig](images/p.png)",
        "h[ttps://a.example/x](https://a.example/x\\)\\[not a link]",
        "h[ttps://a.example/x](https://a.example/x!)![fig](images/p.png) and h[ttps://b.example](https://b.example)",
    ):
        assert repair_split_url_links(line) == line.replace(
            " and h[ttps://b.example](https://b.example)",
            " and [https://b.example](https://b.example)",
        ), line
    image = "h[ttps://a.example/x](https://a.example/x!)![fig](images/p.png)\n"
    assert cleanup_markdown(image) == image
    line = "h[ttps://a.example/x](https://a.example/x!)! [fig](images/p.png)"
    assert (
        repair_split_url_links(line)
        == "[https://a.example/x!](https://a.example/x!) [fig](images/p.png)"
    )


def test_cleanup_leaves_a_link_whose_escaped_underscore_is_outside_the_brackets() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    out = cleanup_markdown("https://x.example/a\\_[b](https://x.example/a_b)\n")
    assert out == "https://x.example/a_[b](https://x.example/a_b)\n", out


_SPLIT_URL_PARAGRAPH = (
    "**Split-URL links (`basic`):** Marker sometimes starts a PDF link one or more characters "
    "into a printed URL, so the visible URL is split around the link: "
    "`h[ttps://example.com/x](https://example.com/x)`, "
    "`https://[example.](https://example.com/page)com/page`. A link whose visible text, "
    "together with the characters directly before its `[` and directly after its `)`, spells "
    "exactly its own target becomes `[<url>](<url>)`, taking those characters into the link; "
    "the text around them stays (`See h[ttps://x.com](https://x.com).` -> `See "
    "[https://x.com](https://x.com).`). A link whose visible text is already the whole URL, "
    "followed only by `.`, `,`, `;`, `:`, `!` or `?` that its target took in "
    "(`[https://x.com](https://x.com.).`), is not split and stays as written. Runs after step "
    "8, so a visible `a\\_b` inside the brackets matches a target's `a_b`. A link is also left "
    "as written when the character just before the text it would replace is `!` or `\\`, when a "
    "`\\` stands just before its `[`, when the characters it would take in after its `)` end in "
    "`!` or `\\` and a `[` comes straight after them, or when the characters it would take into "
    "the link include `[`, `]`, `*` or `_`. A line holding two or more backticks in a row, or a "
    "backtick with no closing partner, gets no rejoin; an escaped backtick (`` \\` ``) counts "
    "as a backtick here. Any other link (`[S](https://symfony.com)ymfony`), an image ref, a "
    "link with a title, and a link inside inline code or fenced code are left as they are. Not "
    "seen as code, so a link there may be rejoined: a fenced block inside a blockquote (`> "
    "````), a code block made by indenting four spaces, and the lines between the first and "
    "last line of an inline code span over three or more lines."
)

_CHANGELOG_REJOIN = (
    "- **Cleanup rejoins a printed URL that a PDF link split** (`basic`): "
    "`h[ttps://example.com/x](https://example.com/x)` and "
    "`https://[example.](https://example.com/page)com/page` become `[<url>](<url>)` when the "
    "link's visible text and the characters touching it spell exactly its own target. A whole "
    "URL whose target took the sentence's punctuation "
    "(`[https://example.com](https://example.com.).`), other links, image refs, inline code and "
    "fenced code are left as they are, and so is a link when the character just before the text "
    "it would replace is `!` or `\\`, when a `\\` stands just before its `[`, when the "
    "characters it would take in after its `)` end in `!` or `\\` and a `[` comes straight "
    "after them, or when the characters it would take into the link include `[`, `]`, `*` or "
    "`_`. A line holding two or more backticks in a row, or a backtick with no closing partner, "
    "gets no rejoin; an escaped backtick counts as a backtick. A fenced block inside a "
    "blockquote, a code block made by indenting four spaces, and the middle lines of an inline "
    "code span over three or more lines are not seen as code, so a link there may be rejoined. "
    "A conversion picks it up on `--from cleanup`. See `docs/cleanup.md`."
)


def test_cleanup_doc_states_when_a_link_is_left_as_written() -> None:
    root = Path(__file__).resolve().parents[1]
    assert (
        _SPLIT_URL_PARAGRAPH
        in (root / "docs" / "cleanup.md").read_text(encoding="utf-8").splitlines()
    )
    assert _CHANGELOG_REJOIN in (root / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()


def test_a_link_is_left_as_written_when_it_would_take_in_markup() -> None:
    for line in (
        "Ref [https://x.example/a](https://x.example/a])] here",
        "[https://a.example/](https://a.example/[b)[b](https://a.example/[b)",
        "_see [https://x.example/a](https://x.example/a_)_ now",
        "*https://[x.example/](https://x.example/a*b*c)a*b*c",
        "https://x.example/a_[b](https://x.example/a_b) here",
    ):
        assert repair_split_url_links(line) == line, line


def test_a_line_with_a_longer_code_span_or_an_unpaired_backtick_is_left_whole() -> None:
    for line in (
        "Type `` a`b h[ttps://x.example/a](https://x.example/a) `` literally",
        "Type ``` `h[ttps://x.example/a](https://x.example/a)` ``` literally",
        "`start of code h[ttps://x.example/a](https://x.example/a) end",
        "``a`` then h[ttps://x.example/a](https://x.example/a)",
    ):
        assert repair_split_url_links(line) == line, line


def test_text_after_the_link_that_does_not_complete_the_url_is_untouched() -> None:
    line = "Visit https://[example.](https://example.com/page) for more."
    assert repair_split_url_links(line) == line


def test_a_target_ending_in_a_slash_the_text_after_it_supplies_is_rejoined() -> None:
    line = "[https://x.example](https://x.example/)/ next"
    assert repair_split_url_links(line) == "[https://x.example/](https://x.example/) next"


def test_a_link_with_a_title_is_untouched() -> None:
    for line in (
        'h[ttps://x.example/a](https://x.example/a "Harbour")',
        'h[ttps://x.example/a "Harbour"](https://x.example/a "Harbour")',
    ):
        assert repair_split_url_links(line) == line, line


def test_an_empty_link_followed_by_its_whole_target_is_rejoined() -> None:
    line = "[](https://x.example/a)https://x.example/a"
    assert repair_split_url_links(line) == "[https://x.example/a](https://x.example/a)"


def test_a_fence_in_a_blockquote_indented_code_and_a_long_span_s_middle_are_not_code() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    split, whole = (
        "h[ttps://x.example/a](https://x.example/a)",
        "[https://x.example/a](https://x.example/a)",
    )
    for doc in (
        f"> ```\n> {split}\n> ```\n",
        f"Para.\n\n    {split}\n",
        f"Text `a\n{split}\nb` end\n",
    ):
        assert whole in cleanup_markdown(doc), doc
    for doc in (f"```\n{split}\n```\n", f"Text `a {split}\nb` end\n", f"Text `a\nb {split}` end\n"):
        assert whole not in cleanup_markdown(doc), doc


def test_an_escaped_backtick_counts_as_a_backtick() -> None:
    split = "h[ttps://x.example/a](https://x.example/a)"
    for line in (f"A \\`x {split} y\\` z.", f"A \\` then {split}."):
        assert repair_split_url_links(line) == line, line
    assert repair_split_url_links(f"A \\`x\\` then {split}.") == (
        "A \\`x\\` then [https://x.example/a](https://x.example/a)."
    )
