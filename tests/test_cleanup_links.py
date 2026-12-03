"""Split-URL link repair: Marker sometimes starts a PDF link annotation a few
characters into a printed URL, so the visible URL is split around the link."""

from __future__ import annotations

from pagespeak.services._cleanup_links import repair_split_url_links


def test_leading_character_outside_the_link_is_pulled_in() -> None:
    line = "h[ttps://freek.dev/1371-refactoring-to-actions](https://freek.dev/1371-refactoring-to-actions)"
    assert repair_split_url_links(line) == (
        "[https://freek.dev/1371-refactoring-to-actions]"
        "(https://freek.dev/1371-refactoring-to-actions)"
    )


def test_url_split_on_both_sides_of_the_link_is_rejoined() -> None:
    line = (
        "https://[timacdonald.](https://timacdonald.me/dedicated-eloquent-model-query-builders)"
        "me/dedicated-eloquent-model-query-builders"
    )
    url = "https://timacdonald.me/dedicated-eloquent-model-query-builders"
    assert repair_split_url_links(line) == f"[{url}]({url})"


def test_surrounding_text_that_is_not_part_of_the_url_stays() -> None:
    line = "See h[ttps://x.com/a](https://x.com/a). Then read on."
    assert repair_split_url_links(line) == "See [https://x.com/a](https://x.com/a). Then read on."


def test_every_split_link_on_a_line_is_repaired() -> None:
    line = "h[ttps://x.com/a](https://x.com/a) and h[ttps://x.com/b](https://x.com/b)"
    assert repair_split_url_links(line) == (
        "[https://x.com/a](https://x.com/a) and [https://x.com/b](https://x.com/b)"
    )


def test_link_whose_text_is_not_part_of_its_url_is_untouched() -> None:
    for line in (
        "[S](https://symfony.com/doc/current/workflow.html)ymfony's workflow package",
        "Head over to [Freek's talk](https://www.youtube.com/watch?v=f4) [Online.](https://www.youtube.com/watch?v=f4)",
        "a power house package: [Laravel Data](https://spatie.be/docs/laravel-data).",
    ):
        assert repair_split_url_links(line) == line, line


def test_text_inside_the_url_without_touching_text_that_completes_it_is_untouched() -> None:
    line = "the [docs](https://spatie.be/docs) page and spatie.be/[docs](https://spatie.be/docs)"
    assert repair_split_url_links(line) == line


def test_image_ref_is_untouched() -> None:
    line = "h![ttps://x.com/a.png](https://x.com/a.png)"
    assert repair_split_url_links(line) == line


def test_inline_code_is_untouched() -> None:
    line = "Run `h[ttps://x.com/a](https://x.com/a)` or see h[ttps://x.com/b](https://x.com/b)"
    assert repair_split_url_links(line) == (
        "Run `h[ttps://x.com/a](https://x.com/a)` or see [https://x.com/b](https://x.com/b)"
    )


def test_cleanup_repairs_prose_and_leaves_a_code_fence_alone() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    text = (
        "h[ttps://x.com/a](https://x.com/a)\n\n"
        "```markdown\nh[ttps://x.com/b](https://x.com/b)\n```\n"
    )
    out = cleanup_markdown(text)
    assert "[https://x.com/a](https://x.com/a)" in out, out
    assert "h[ttps://x.com/b](https://x.com/b)" in out, out


def test_cleanup_repairs_a_url_whose_visible_underscores_marker_escaped() -> None:
    from pagespeak.services._cleanup import cleanup_markdown

    out = cleanup_markdown("h[ttps://x.com/a\\_b](https://x.com/a_b)\n")
    assert out == "[https://x.com/a_b](https://x.com/a_b)\n", out
