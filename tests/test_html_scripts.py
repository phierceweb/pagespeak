from __future__ import annotations

from bs4 import BeautifulSoup

from pagespeak.utils._html_scripts import mark_scripts
from pagespeak.utils._mathml import prepare_mathml_for_markdown


def _text(body: str) -> str:
    """The text of `body` once its raised and lowered tags are marked."""
    soup = BeautifulSoup(body, "html.parser")
    mark_scripts(soup)
    return soup.get_text()


def _check(cases: dict[str, str]) -> None:
    for body, expected in cases.items():
        assert _text(f"<p>{body}</p>") == expected, body


def test_power_of_a_number_is_marked() -> None:
    _check(
        {
            "about 6.02 × 10<sup>23</sup> atoms": "about 6.02 × 10^23 atoms",
            "10<sup>−5</sup>": "10^−5",
            "10<sup>-5</sup>": "10^-5",
            "10<sup>–26</sup>": "10^–26",
            "8<sup>2</sup>": "8^2",
            "2<sup>n</sup>": "2^n",
            "2<sup><em>n</em></sup>": "2^n",
        }
    )


def test_power_of_an_italic_variable_is_marked() -> None:
    _check(
        {
            "<em>x</em><sup>2</sup> + <i>y</i><sup>n</sup>": "x^2 + y^n",
            "<em>E</em> = <em>mc</em><sup>2</sup>": "E = mc^2",
            "<em>sec</em><sup>2</sup>θ": "sec^{2}θ",
            "<em>5x</em><sup>2</sup>": "5x^2",
        }
    )


def test_italic_word_with_a_raised_number_is_left() -> None:
    _check({"in <em>The Lancet</em><sup>2</sup> and": "in The Lancet2 and"})


def test_power_of_a_bracket_is_marked() -> None:
    _check(
        {
            "(<em>a</em> + <em>b</em>)<sup>2</sup>": "(a + b)^2",
            "[<em>x</em>]<sup>n</sup>": "[x]^n",
            "[Cu(NH<sub>3</sub>)<sub>4</sub>]<sup>2+</sup>": "[Cu(NH3)4]2+",
        }
    )


def test_power_gets_braces_when_it_is_longer_or_runs_into_the_next_text() -> None:
    _check(
        {
            "<em>e</em><sup>−<em>x</em></sup>": "e^{−x}",
            "<em>Ae</em><sup><em>kt</em></sup>": "Ae^{kt}",
            "10<sup>9–8</sup>": "10^{9–8}",
            "10<sup>0.5</sup>": "10^{0.5}",
            "1<em>s</em><sup>2</sup>2<em>s</em><sup>2</sup>": "1s^{2}2s^2",
            "<em>x</em><sup>2</sup><em>y</em>": "x^{2}y",
            "10<sup>−<span>5</span></sup> m": "10^−5 m",
        }
    )


def test_ordinals_and_degrees_are_left() -> None:
    _check(
        {
            "the 1<sup>st</sup> and 22<sup>ND</sup>": "the 1st and 22ND",
            "the 3<sup>rd</sup> and 4<sup>th</sup>": "the 3rd and 4th",
            "24<sup>o</sup>C": "24oC",
            "45<sup>°</sup>": "45°",
            "Core 2<sup>TM</sup>": "Core 2TM",
            "the <em>n</em><sup>th</sup> term": "the nth term",
        }
    )


def test_units_and_lowered_text_are_left() -> None:
    _check(
        {
            "5 cm<sup>3</sup>": "5 cm3",
            "9.8 m/s<sup>2</sup>": "9.8 m/s2",
            "H<sub>2</sub>O": "H2O",
            "x<sub>1</sub>": "x1",
        }
    )


def test_only_a_charge_that_reads_as_part_of_the_number_is_marked() -> None:
    _check(
        {
            "Ca<sup>2+</sup>": "Ca2+",
            "HCO<sub>3</sub><sup>–</sup>": "HCO3–",
            "PO<sub>4</sub><sup>3−</sup>": "PO4^{3−}",
            "<em>M</em><sup>n+</sup>": "Mn+",
        }
    )


def test_number_in_another_base_is_marked() -> None:
    _check(
        {
            "4<sub>6</sub> + 3<sub>6</sub>": "4_6 + 3_6",
            "3,024<sub>6</sub> means": "3,024_6 means",
            "3B<sub>12</sub>": "3B_12",
            "1Z<sub>36</sub>": "1Z_36",
            "4<sub>6</sub>x": "4_{6}x",
        }
    )


def test_letters_that_are_no_digits_of_the_base_are_left() -> None:
    _check(
        {
            "vitamin B<sub>12</sub>": "vitamin B12",
            "CO<sub>2</sub>": "CO2",
            "AC<sub>12</sub>": "AC12",
            "C<sub>12</sub>H<sub>22</sub>O<sub>11</sub>": "C12H22O11",
            "3H<sub>4</sub>": "3H4",
            "LD<sub>50</sub>": "LD50",
            "4<sub>a</sub>": "4a",
        }
    )


def test_power_across_a_space_closes_the_gap() -> None:
    _check(
        {
            "1.67 × 10 <sup>−8</sup> m": "1.67 × 10^−8 m",
            "10<span> </span><sup>3</sup>": "10^3",
            "<em>x</em> <sup>2</sup>": "x^2",
            "<em>x</em> <sup><em>a</em>+2</sup>": "x^{a+2}",
            "<em>M</em> <sup>2+</sup>": "M 2+",
        }
    )


def test_raised_number_after_a_space_is_left_when_it_opens_the_next_word() -> None:
    _check(
        {
            "a <sup>24</sup>Mg atom": "a 24Mg atom",
            "10 <sup>14</sup>C atoms": "10 14C atoms",
            "in 2010 <sup>3</sup>": "in 2010 3",
            "in 5.10 <sup>3</sup>": "in 5.10 3",
            "of water <sup>2</sup>": "of water 2",
            "10 <sup>a</sup>": "10 a",
        }
    )


def test_note_marks_are_left() -> None:
    _check(
        {
            'in 2010<sup><a href="#n3">3</a></sup>': "in 20103",
            'in 2010<a href="#n3"><sup>3</sup></a>': "in 20103",
            'in 2010<a href="#n3"><sup>3</sup> </a>and': "in 20103 and",
            'in 2010<a href="#n3"><sup>3 </sup></a>and': "in 20103 and",
            "in 2010<sup>[3]</sup>": "in 2010[3]",
            'in 2010<sup><img src="n.png"/>3</sup>': "in 20103",
        }
    )


def test_power_inside_a_longer_link_is_marked() -> None:
    _check({'<a href="#t">the 10<sup>5</sup> table</a>': "the 10^5 table"})


def test_punctuation_raised_with_the_number_moves_out() -> None:
    _check(
        {
            "10<sup>5.</sup>": "10^5.",
            "142<sup>12.</sup>": "142^12.",
            "10<sup>.</sup>": "10.",
            "10<sup>5, </sup>and": "10^5, and",
            "10<sup>5 </sup>kg": "10^5 kg",
        }
    )


def test_text_raised_on_raised_text_is_left() -> None:
    _check(
        {
            "10<sup>5</sup><sup>2</sup>": "10^{5}2",
            "10 <sup><sup>5</sup></sup>": "10^5",
            "2<sup><em>x</em><sup>2</sup></sup>": "2^{x2}",
        }
    )


def test_raised_formula_is_left() -> None:
    page, formulas = prepare_mathml_for_markdown("10<sup><math><mn>5</mn></math></sup>")
    assert _text(page) == f"10{next(iter(formulas))}"


def test_raised_text_that_opens_its_block_is_left() -> None:
    _check(
        {"<sup>2</sup>H and": "2H and", " <sup>14</sup>C and": " 14C and", "<sup></sup>10": "10"}
    )
    for apart in (
        "<table><tr><td>10</td><td><sup>2</sup></td></tr></table>",
        "<div><p>10</p><sup>2</sup></div>",
        "<p>10<br/><sup>2</sup></p>",
    ):
        assert _text(apart) == "102", apart


def test_comment_between_a_number_and_its_power_changes_nothing() -> None:
    soup = BeautifulSoup("<p>10<!-- x --><sup>2</sup></p>", "html.parser")
    assert mark_scripts(soup) == 1
    assert soup.get_text() == "10^2"


def test_marks_are_counted() -> None:
    soup = BeautifulSoup("<p>10<sup>5</sup> and 4<sub>6</sub>, H<sub>2</sub>O</p>", "html.parser")
    assert mark_scripts(soup) == 2
