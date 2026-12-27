"""``vidgen plan`` (Step 58): outline parsing, sentences and beats, compression, cue -> scene type
mapping, the commented YAML, the command and the committed example (a golden file)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from vidgen.cli import main, validate_all
from vidgen.languages import language_rules
from vidgen.outline import Code, Heading, Image, ListBlock, ListItem, Math, Paragraph, Quote, Table, parse_outline, plain
from vidgen.plan import Plan, PlannedScene, PlanOptions, _number_text, _stat_params, make_plan
from vidgen.plan_yaml import plan_config, plan_yaml, write_plan
from vidgen.project import Project
from vidgen.prose import compress, merge_short, narration_beats, sentence_spans, split_long, split_sentences, words

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "plan"


def plan_of(text: str, **options: Any) -> Plan:
    return make_plan(parse_outline(text), PlanOptions(**options))


def scenes_of(text: str, **options: Any) -> list[PlannedScene]:
    return plan_of(text, **options).scenes


def one(text: str, kind: str, **options: Any) -> PlannedScene:
    """The only scene of type ``kind`` planned from ``text``."""
    found = [s for s in scenes_of(text, **options) if s.type == kind]
    assert len(found) == 1, [(s.type, s.params) for s in scenes_of(text, **options)]
    return found[0]


# ----- the outline reader -------------------------------------------------------------------------


def test_outline_blocks() -> None:
    text = """---
author: me
---
# Title

Intro line one
continues here.

Setext heading
--------------

<!-- a note
over lines -->
- one
- two
  more of two
  - nested

1. first
2) second

| a | b |
|---|---:|
| x | 1 |

```py
print(1)
```

$$
a = b \\\\
c = d
$$

$$x^2$$

![A chart](img/chart.png "The chart")

> Be brief.
> — Someone, Somewhere

***
"""
    blocks = parse_outline(text)
    assert blocks[0] == Heading(1, "Title")
    assert blocks[1] == Paragraph("Intro line one\ncontinues here.")
    assert blocks[2] == Heading(2, "Setext heading")
    lst = blocks[3]
    assert isinstance(lst, ListBlock) and not lst.ordered
    assert [i.text for i in lst.items] == ["one", "two more of two"] and lst.items[1].children == ("nested",)
    numbered = blocks[4]
    assert isinstance(numbered, ListBlock) and numbered.ordered and [i.text for i in numbered.items] == ["first", "second"]
    assert blocks[5] == Table(("a", "b"), (("x", "1"),))
    assert blocks[6] == Code("print(1)", "py")
    assert blocks[7] == Math(("a = b", "c = d"))
    assert blocks[8] == Math(("x^2",))
    assert blocks[9] == Image("A chart", "img/chart.png", "The chart")
    assert blocks[10] == Quote("Be brief.", "Someone", "Somewhere")
    assert len(blocks) == 11


def test_fenced_code_in_a_list_follows_it() -> None:
    steps = "1. Install it\n\n   ```bash\n   npm i\n   ```\n2. Run it\n   ```bash\n   npm start\n\n3. Look at it\n\nDone.\n"  # the second is left open
    numbered = ListBlock(tuple(ListItem(t) for t in ("Install it", "Run it", "Look at it")), ordered=True)
    assert parse_outline(steps) == [numbered, Code("npm i", "bash"), Code("npm start", "bash"), Paragraph("Done.")]
    assert parse_outline("- ```sh\n  ls\n  ```\n- Read ```this```\n") == [ListBlock((ListItem("Read ```this```"),)), Code("ls", "sh")]
    assert parse_outline("- a\n  ```sh\n  ```\n- b\n") == [ListBlock((ListItem("a"), ListItem("b")))]  # no empty code scene
    assert not any(isinstance(b, Code) for b in parse_outline(steps, plain=True))
    scenes = scenes_of(f"## Setup\n\n{steps}")
    assert [s.type for s in scenes] == ["title", "process", "code", "code"]
    assert not any("npm" in beat for s in scenes for beat in s.beats)


def test_plain_text_script_headings() -> None:
    blocks = parse_outline("The title\n\nA first paragraph.\nStill it.\n\nPart two\n\nMore text here.\n", plain=True)
    assert blocks == [Heading(1, "The title"), Paragraph("A first paragraph.\nStill it."), Heading(2, "Part two"), Paragraph("More text here.")]


def test_plain_removes_inline_markdown_and_collects_links() -> None:
    result = plain("Use **bold**, *it*, `code`, [the docs](https://x.org/a) and <https://y.org>, see https://z.org/b. snake_case stays")
    assert result.text == "Use bold, it, code, the docs and https://y.org, see https://z.org/b. snake_case stays"
    assert result.links == ["https://x.org/a", "https://y.org", "https://z.org/b"]


# ----- footnotes, reference links, checkboxes, entities -----------------------------------------------

DOCS = "\n\n[1]: https://a.org/docs\n[Docs]: <b/guide.md> \"The (guide)\"\n[pic]: img/p.png\n[wiki]: https://w.org/Foo_(bar)\n[^n]: A note.\n"


@pytest.mark.parametrize(
    ("markdown", "written"),
    [
        ("Up in 2023.[^1] Then [^n] down.", "Up in 2023. Then down."),
        ("Up[^1], [^n]; and [1], [^n] end.", "Up; and end."),
        ("Up ([1]), down ([^1]; [^n]), see [1]–[1] and f().", "Up, down, see and f()."),
        ("See [the docs][1] now.", "See [the docs](https://a.org/docs) now."),
        ("See [the\nlong docs][1] now.", "See [the\nlong docs](https://a.org/docs) now."),
        ("See [docs][] or [DOCS].", 'See [docs](b/guide.md "The [guide]") or [DOCS](b/guide.md "The [guide]").'),
        ("Read [Foo][wiki].", "Read [Foo](https://w.org/Foo_%28bar%29)."),
        ("So ![a pic][pic] and [![a pic][pic]][1].", "So ![a pic](img/p.png) and [![a pic](img/p.png)](https://a.org/docs)."),
        ("Shown before [1] and [1][1].", "Shown before and."),
        ("A [1](https://b.org) link.", "A [1](https://b.org) link."),
        ("The [a][b], [x], [^a-z] and [2] stay.", "The [a][b], [x], [^a-z] and [2] stay."),
        ("Code `[^1] [t][1]` and `` [1] ` `` stays.", "Code `[^1] [t][1]` and `` [1] ` `` stays."),
        (r"An escaped \[1] stays.", r"An escaped \[1] stays."),
        ("[Host]: Hello.", "[Host]: Hello."),
        ("[Score]: 4/5", "[Score]: 4/5"),
        ("[Host]: See https://x.org for it", "[Host]: See https://x.org for it"),
        ("[//]: # (a comment)\nText.", "Text."),
        ("[Kyiv](/kiv/) is big.", "[Kyiv](/kiv/) is big."),
    ],
)
def test_references_are_resolved(markdown: str, written: str) -> None:
    assert parse_outline(markdown + DOCS) == [Paragraph(written)]


def test_a_footnote_ends_with_its_paragraph_or_indented_lines() -> None:
    text = "A.[^a]\n\n[^a]: One\n  more.\n\n    ```\n    code\n    ```\n[^b]: Two\nlines.\n[r]: www.r.org\nB, see [r].\n\n[^c]: Three.\n\n  - item\n"
    assert parse_outline(text) == [Paragraph("A."), Paragraph("B, see [r](www.r.org)."), ListBlock((ListItem("item"),))]


def test_references_leave_code_comments_and_maths_alone() -> None:
    code = "[1]: https://x.org\nx[^1] = [t][1]"
    listed = "- ```\n  y = [t][1]\n  ```\n- Next [t][1]"
    text = f"```\n{code}\n```\n\n<!-- ```\n[1]: https://no.org -->\n\n$$\nx[^2]\n$$\n\n{listed}\n\n[1]: https://a.org\n"
    assert parse_outline(text) == [
        Code(code), Math(("x[^2]",)), ListBlock((ListItem("Next [t](https://a.org)"),)), Code("y = [t][1]")]


def test_an_image_by_reference_and_a_list_of_sources() -> None:
    text = '![The lab][lab]\n\n- [^1]\n- [^1] Kept words\n\n[lab]: lab.png "Our lab"\n'
    assert parse_outline(text) == [Image("The lab", "lab.png", "Our lab"), ListBlock((ListItem("Kept words"),))]


def test_checkboxes_are_removed() -> None:
    text = "- [x] Pay\n  - [ ] Rent\n  - [X] Water\n- [ ] Ship\n- [ ]\n- [x](https://a.org) link\n- [y] other\n"
    items = (ListItem("Pay", ("Rent", "Water")), ListItem("Ship"), ListItem("[x](https://a.org) link"), ListItem("[y] other"))
    assert parse_outline(text) == [ListBlock(items)]


def test_plain_text_scripts_keep_brackets() -> None:
    text = "- [x] Pay[^1]\n\nSee [t][1] now, please.\n\n[1]: https://a.org"
    assert parse_outline(text, plain=True)[:2] == [ListBlock((ListItem("[x] Pay[^1]"),)), Paragraph("See [t][1] now, please.")]
    assert "[1]: https://a.org" in parse_outline(text, plain=True)[2].text


@pytest.mark.parametrize(
    ("markdown", "text"),
    [
        ("AT&amp;T, AT&T and R&#38;D&#x21;", "AT&T, AT&T and R&D!"),
        ("5&nbsp;ms &mdash; fast", "5 ms — fast"),
        ("&copy 2023, &nosuch; and &notit;", "&copy 2023, &nosuch; and &notit;"),
        ("Use &lt;b&gt; <b>and</b> `&lt;`", "Use <b> and &lt;"),
        ("&amp;lt; and &#42;x&#42;", "&lt; and *x*"),
    ],
)
def test_plain_decodes_entities(markdown: str, text: str) -> None:
    assert plain(markdown).text == text


def test_links_have_their_entities_decoded() -> None:
    assert plain("[a](https://a.org/?x=1&amp;y=2) https://b.org/?x&amp;y").links == ["https://a.org/?x=1&y=2", "https://b.org/?x&y"]


def test_markdown_leftovers_reach_neither_voice_nor_screen() -> None:
    text = """---
title: Front matter
---

# Doc

## Facts

AT&amp;T grew by 20% in 2023.[^1] See [the docs][1] for the whole story of the company.

- [x] Pay the bills on time every month
- [ ] Ship the product to all users

[^1]: Annual report, page 4.
[1]: https://example.com/docs
"""
    scenes = scenes_of(text)
    said = " ".join(beat for scene in scenes for beat in scene.beats)
    assert "AT&T grew by 20% in 2023. See the docs for the whole story of the company." in said
    assert "Pay the bills on time every month. Ship the product to all users." in said
    shown = said + json.dumps([scene.params for scene in scenes])
    assert not any(leftover in shown for leftover in ("[^", "[x]", "[ ]", "][", "&amp;", "Annual report", "example.com"))


def test_a_reference_link_reaches_the_end_card() -> None:
    scene = one("# T\n\n## Part\n\nWe looked at it for a while.\n\n## Summary\n\nRead [the docs][d] today.\n\n[d]: https://a.org/docs\n", "end_card")
    assert "a.org/docs" in json.dumps(scene.params)


# ----- sentences, beats, compression ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("markdown", "text"),
    [
        ("Use `<video>` tag", "Use <video> tag"),
        ("`__init__` runs", "__init__ runs"),
        ("`List<String>`", "List<String>"),
        ("**`x_y`**", "x_y"),
        ("*`*args`* and _`_a_`_", "*args and _a_"),
        ("`` a `<b>` c ``", "a `<b>` c"),
        ("`\\*` and \\*", "\\* and *"),
        ("![the `<img>` tag](a.png) shown", "the <img> tag shown"),
        ("`[x](y)`", "[x](y)"),
        ("<b>x</b>, __x__ and snake_case_name", "x, x and snake_case_name"),
        ("\U000f0000 `<a>` \U000f0001", "\U000f0000 <a> \U000f0001"),  # private-use characters of the author's own
    ],
)
def test_plain_keeps_code_spans_as_written(markdown: str, text: str) -> None:
    assert plain(markdown).text == text


def test_plain_collects_links_around_and_inside_code() -> None:
    linked = plain("[`<a>`](http://x.y)")
    assert (linked.text, linked.links) == ("<a>", ["http://x.y"])
    assert plain("`curl https://x.org/a`").links == ["https://x.org/a"]
    assert plain("`[x](https://x.org/a)` <https://y.org>").links == ["https://x.org/a", "https://y.org"]


def test_sentences_english() -> None:
    text = "Dr. Smith measured 3.5 ms, e.g. in tests. It works! J. R. R. Tolkien wrote it. The U.S. Army agreed. Done?"
    assert split_sentences(text) == ["Dr. Smith measured 3.5 ms, e.g. in tests.", "It works!", "J. R. R. Tolkien wrote it.", "The U.S. Army agreed.", "Done?"]
    assert split_sentences("We tested apples, pears, etc. Then we ate.") == ["We tested apples, pears, etc.", "Then we ate."]
    assert split_sentences("She said no. Then she left.") == ["She said no.", "Then she left."]
    assert split_sentences("Fig. A shows it. Vol. I is out.") == ["Fig. A shows it.", "Vol. I is out."]
    assert split_sentences("Wait... what happened") == ["Wait... what happened"]


def test_sentences_portuguese() -> None:
    text = "O Sr. Silva chegou às 3,5 h, p.ex. cedo. Depois saiu. Custou R$ 3,50 etc. Fim."
    assert split_sentences(text, "pt-BR") == ["O Sr. Silva chegou às 3,5 h, p.ex. cedo.", "Depois saiu.", "Custou R$ 3,50 etc.", "Fim."]


def test_beats_follow_the_pacing_rule() -> None:
    text = (
        "Most teams think their deploys are fast, but when you measure the time from a merged pull request "
        "to running in production, the median is more than two days. That is slow. Really slow."
    )
    beats = narration_beats(text)
    assert " ".join(beats) == " ".join(text.split())
    assert all(6 <= words(b) <= 15 for b in beats), beats
    assert beats[0].endswith(",")  # cut at a clause mark


def test_split_long_prefers_phrase_boundaries() -> None:
    sentence = "The cache keeps every answer close to the code, and the database only sees the rare misses that remain"
    pieces = split_long(sentence)
    assert pieces == ["The cache keeps every answer close to the code,", "and the database only sees the rare misses that remain"]
    assert split_long("Short sentence here.") == ["Short sentence here."]


def test_merge_short_joins_tiny_beats() -> None:
    assert merge_short(["That is slow.", "Really slow.", "Then we fixed the whole pipeline in a week."]) == [
        "That is slow. Really slow. Then we fixed the whole pipeline in a week."
    ]
    long = ["We measured every request for a whole week.", "Ok.", "Then we cached the slowest endpoint of the app."]
    merged = merge_short(long)
    assert all(6 <= words(b) <= 15 for b in merged) and " ".join(merged) == " ".join(long)
    assert merge_short([]) == []


def test_beats_in_portuguese() -> None:
    text = "Equipes com testes entregam mais rápido, e os erros caem pela metade quando o pipeline bloqueia o merge de código sem testes."
    beats = narration_beats(text, "pt-BR")
    assert len(beats) == 2 and all(words(b) <= 15 for b in beats)
    assert beats[1].split()[0] in language_rules("pt-BR").conjunctions  # cut before a conjunction ("quando")


@pytest.mark.parametrize(
    ("text", "limit", "expected"),
    [
        ("In this video we will look at why small models win", 6, "Look at why small models win"),
        ("Slow reviews: waiting two days for a review", 6, "Slow reviews"),
        ("Step 2: Measure the baseline", 6, "Measure the baseline"),
        ("Why does it matter?", 6, "Why does it matter?"),
        ("Basically, there are three really important steps to follow", 6, "Three important steps to follow"),
        ("On a miss, query the database", 3, "Query the database"),
        ("Store the result with an expiry time", 3, "Store result"),
        ("Account balances and stock levels must always be exact", 6, "Account balances and stock levels"),
        ("Sign in", 3, "Sign in"),
        ("The model (a small one) works", 6, "The model works"),
    ],
)
def test_compress(text: str, limit: int, expected: str) -> None:
    assert compress(text, limit) == expected


def test_compress_portuguese() -> None:
    assert compress("Neste vídeo vamos ver por que os modelos pequenos ganham sempre", 5, "pt-BR") == "Ver por que modelos pequenos"
    assert compress("Rode os testes a cada commit", 3, "pt-BR") == "Rode testes"


# ----- cues -> scene types ----------------------------------------------------------------------------


def test_bullet_list_becomes_bullets_with_one_beat_per_item() -> None:
    scene = one("## Tips\n\n- Keep each function under twenty lines long\n- Name things after what they do\n- Delete dead code without mercy\n", "bullets")
    assert scene.params["heading"] == "Tips"
    assert all(words(i) <= 6 for i in scene.params["items"])
    assert scene.beats == ["Keep each function under twenty lines long.", "Name things after what they do.", "Delete dead code without mercy."]
    assert any("repeats the items" in t for t in scene.todos)


def test_short_nouns_with_icons_become_icon_grid() -> None:
    scene = one("## Benefits\n\nIt pays off.\n\n- Speed\n- Cost\n- Security\n\nAnswers come back faster. The bill gets smaller. Fewer moving parts can break.\n", "icon_grid")
    assert [i["label"] for i in scene.params["items"]] == ["Speed", "Cost", "Security"]
    assert all(i["icon"] for i in scene.params["items"]) and len({i["icon"] for i in scene.params["items"]}) == 3
    assert scene.beats[0] == "It pays off. Answers come back faster."  # a short intro joins the first beat
    assert any("icon choice" in t for t in scene.todos)


def test_short_nouns_without_icons_stay_bullets() -> None:
    scene = one("## Names\n\n- Qwxyz\n- Blorpt\n", "bullets")
    assert scene.params["items"] == ["Qwxyz", "Blorpt"]
    assert any("placeholder" in t for t in scene.todos)


def test_numbered_steps_become_process() -> None:
    scene = one("## Ship it\n\n1. Write the code\n2. Run the tests\n3. Deploy to production\n", "process")
    assert scene.params["stages"] == ["Write the code", "Run the tests", "Deploy to production"]
    assert len(scene.beats) == 3


def test_dated_items_become_timeline() -> None:
    scene = one("## History\n\n- 1957: Sputnik reaches orbit\n- 1961: Gagarin flies\n- July 1969: Apollo 11 lands\n", "timeline")
    assert [e["date"] for e in scene.params["events"]] == [1957, 1961, "July 1969"]
    assert scene.params["events"][0]["title"] == "Sputnik reaches orbit"


@pytest.mark.parametrize(
    ("item", "date"),
    [
        ("1969: Apollo 11 lands", 1969),
        ("July 1969 — Apollo 11 lands", "July 1969"),
        ("1990s: the web grows", "1990s"),
        ("2024-07: the launch", "2024-07"),
        ("2023-05-01: the launch", "2023-05-01"),
        ("Q1 2024: the launch", "Q1 2024"),
        ("1914-18: the war", "1914-18"),
        ("1914–18: the war", "1914–18"),
        ("1914-1918: the war", "1914-1918"),
        ("1914 - 1918: the war", "1914 - 1918"),
        ("2019 - 1500 users joined", 2019),
        ("1914—1918: the war", "1914—1918"),
        ("44 BC: Caesar dies", "44 BC"),
        ("27 BC - 476 AD: the Roman Empire", "27 BC - 476 AD"),
        ("27 BC – AD 14: Augustus rules", "27 BC – AD 14"),
        ("264-146 BC: the Punic wars", "264-146 BC"),
        ("800 CE: the coronation", "800 CE"),
        ("AD 79: Vesuvius erupts", "AD 79"),
        ("1066 AD campaigns ran", 1066),
        ("0800: the doors open", "0800"),
    ],
)
def test_a_leading_date_is_kept_as_written(item: str, date: int | str) -> None:
    scene = one(f"## History\n\n- {item}\n- 2025: the end comes\n", "timeline")
    assert scene.params["events"][0]["date"] == date


@pytest.mark.parametrize("item", ["12000 users joined at once", "1080p video for everyone", "1200.50 dollars were spent", "1200,50 euros were spent", "1200_a is a name", "500 AD campaigns ran"])
def test_a_longer_number_is_no_date(item: str) -> None:
    assert "timeline" not in [s.type for s in scenes_of(f"## Facts\n\n- {item}\n- 2025: the end comes\n")]


def test_a_spaced_year_range_is_not_narrated_in_two_halves() -> None:
    scene = one("## History\n\n- 1914 - 1918: the great war spreads over Europe\n- 2025: the end comes\n", "timeline")
    assert scene.beats[0] == "The great war spreads over Europe."


CITIES = ["Cost of living in Paris", "Cost of living in Rome", "Cost of living"]


def test_only_equal_short_labels_get_more_words() -> None:
    rows = "".join(f"| {city} | {n} |\n" for n, city in enumerate([*CITIES, "Average rent of a flat"], start=1))
    chart = one(f"## Data\n\n| Name | Value |\n|---|---|\n{rows}", "bar_chart")
    assert chart.params["labels"] == [*CITIES, "Average rent"]
    process = one("## Steps\n\n" + "".join(f"{n}. {city}\n" for n, city in enumerate(CITIES, start=1)), "process")
    assert process.params["stages"] == CITIES
    bullets = one("## Results\n\n- Revenue of the shop (2023)\n- Revenue of the shop (2024)\n", "bullets")
    assert bullets.params["items"] == ["Revenue of the shop (2023)", "Revenue of the shop (2024)"]
    same = one("## Data\n\n| Name | Value |\n|---|---|\n| Rent | 1 |\n| Rent | 2 |\n", "bar_chart")
    assert same.params["labels"] == ["Rent", "Rent"]
    repeated = one("## Steps\n\n1. Run the complete set of tests\n2. Fix the code\n3. Run the complete set of tests\n", "process")
    assert repeated.params["stages"] == ["Run complete set", "Fix the code", "Run complete set"]


def test_long_numbered_list_becomes_numbered_bullets() -> None:
    items = "\n".join(f"{n}. Item number {n} of the list" for n in range(1, 10))
    scene = one(f"## Many\n\n{items}\n", "bullets")
    assert scene.params["numbered"] is True and scene.params["dim_previous"] is True
    assert any("limit is 5" in t for t in scene.todos)


def test_table_becomes_table() -> None:
    text = "## Results\n\n| Model | Params | Accuracy |\n|---|---|---|\n| Base | 110 | 0.812 |\n| Sparse | 55 | 0.809 |\n\nThe base model is big. The sparse one is half.\n"
    scene = one(text, "table")
    assert scene.params["header"] == ["Model", "Params", "Accuracy"]
    assert scene.params["rows"] == [["Base", 110, 0.812], ["Sparse", 55, 0.809]]
    assert len(scene.beats) == 2 and "reveal" not in scene.params


def test_table_with_few_beats_reveals_all() -> None:
    text = "## Results\n\n| A | B | C |\n|---|---|---|\n| x | y | z |\n| u | v | w |\n| p | q | r |\n"
    scene = one(text, "table")
    assert scene.params["reveal"] == "all" and len(scene.beats) == 1


def test_numeric_two_column_table_becomes_bar_chart() -> None:
    text = "## Latency\n\n| Where | Time |\n|---|---|\n| Memory | 0.1 ms |\n| Disk | 10 ms |\n| Network | 250 ms |\n\nEach step is slower. The network is the slowest.\n"
    scene = one(text, "bar_chart")
    assert scene.params["labels"] == ["Memory", "Disk", "Network"]
    assert scene.params["values"] == [0.1, 10, 250] and scene.params["unit"] == " ms"
    assert scene.params["highlight"] == "Network"  # named by the last beat


@pytest.mark.parametrize(
    ("cells", "values", "unit", "value_format"),
    [
        (("900 ms", "1.2 s"), [0.9, 1.2], " s", None),
        (("$900K", "$1.2M"), [0.9, 1.2], "M", "${:,.1f}"),
        (("$900k", "$1.2m"), [0.9, 1.2], "M", "${:,.1f}"),
        (("0", "250 ms"), [0, 250], " ms", None),
        (("800 m", "2 km"), [0.8, 2], " km", None),
        (("5000", "2K"), [5000, 2000], None, None),
        (("R$ 5", "R$ 7"), [5, 7], None, "R${:,.0f}"),
        (("$1.50", "$2.50"), [1.5, 2.5], None, "${:,.2f}"),
        (("$1.50", "$3"), [1.5, 3], None, "${:,.2f}"),
        (("$1.50M", "$2.50M"), [1.5, 2.5], "M", "${:,.1f}"),
    ],
)
def test_mixed_units_are_charted_in_one(cells: tuple[str, str], values: list[float], unit: str | None, value_format: str | None) -> None:
    params = one(f"## Cost\n\n| Plan | Value |\n|---|---|\n| A | {cells[0]} |\n| B | {cells[1]} |\n", "bar_chart").params
    assert (params["values"], params.get("unit"), params.get("value_format")) == (values, unit, value_format)


@pytest.mark.parametrize("cells", [("900 ms", "2 GB"), ("$5", "€7"), ("5 m", "2M"), ("5", "2 ms"), ("1 ns", "5 h")])
def test_units_that_do_not_convert_stay_a_table(cells: tuple[str, str]) -> None:
    scene = one(f"## Cost\n\n| Plan | Value |\n|---|---|\n| A | {cells[0]} |\n| B | {cells[1]} |\n", "table")
    assert [str(row[1]) for row in scene.params["rows"]] == list(cells)


@pytest.mark.parametrize(
    ("language", "texts", "cells"),
    [
        ("en", ("1.50", "2.25"), [1.5, 2.25]),
        ("en", ("1,000", "2,500"), [1000, 2500]),
        ("pt-BR", ("1.000", "2.500"), [1000, 2500]),
        ("pt-BR", ("1,50", "2,25"), [1.5, 2.25]),
        ("en", ("-5", "n/a"), [-5, "n/a"]),
        ("en", ("7", "NaN"), [7, "NaN"]),
        ("en", ("inf", "1e999"), ["inf", "1e999"]),
        ("en", ("1_000", "1e3"), ["1_000", "1e3"]),
        ("en", ("3.10", "3.9"), None),
        ("pt-BR", ("3,10", "3,9"), None),
        ("en", ("12", "7.5"), [12, 7.5]),
        ("en", ("1.50", "2.50"), [1.5, 2.5]),
        ("en", ("1,000", "2.50"), [1000, 2.5]),
        ("en", (".5", "2"), [0.5, 2]),
        ("en", ("0.1234", "0.5"), [0.1234, 0.5]),
        ("en", ("0.12345", "0.5"), None),
        ("en", ("0.00003", "0.01"), None),
        ("en", ("+5", "-3"), None),
        ("en", ("02134", "10001"), None),
        ("en", ("1234567890123", "5"), None),
    ],
)
def test_table_columns_keep_their_digits(language: str, texts: tuple[str, str], cells: list[Any] | None) -> None:
    """``cells`` is ``None`` for a column kept as written and aligned right."""
    text = f"## Data\n\n| Name | Value | Note |\n|---|---|---|\n| A | {texts[0]} | x |\n| B | {texts[1]} | y |\n"
    params = one(text, "table", language=language).params
    assert [row[1] for row in params["rows"]] == (list(texts) if cells is None else cells)
    assert params.get("align") == (["auto", "right", "auto"] if cells is None else None)


@pytest.mark.parametrize("texts", [("02134", "10001"), ("3.10", "3.9"), ("3.10", "3.12", "3.9")])
def test_zip_codes_and_versions_are_not_charted(texts: tuple[str, ...]) -> None:
    rows = "".join(f"| Item {n} | {text} |\n" for n, text in enumerate(texts))
    scene = one(f"## Data\n\n| Name | Value |\n|---|---|\n{rows}", "table")
    assert [row[1] for row in scene.params["rows"]] == list(texts) and scene.params["align"] == ["auto", "right"]
    assert not any("units" in todo for todo in scene.todos)


@pytest.mark.parametrize(
    ("texts", "values"), [(("1.50", "2.25"), [1.5, 2.25]), (("12", "7.5", "3.25"), [12, 7.5, 3.25]), (("$1,200", "$900"), [1200, 900]), (("45 ms", "7.5 ms"), [45, 7.5]), (("81%", "9%"), [81, 9])]
)
def test_quantities_are_still_charted(texts: tuple[str, ...], values: list[float]) -> None:
    rows = "".join(f"| Item {n} | {text} |\n" for n, text in enumerate(texts))
    scene = one(f"## Data\n\n| Name | Value |\n|---|---|\n{rows}", "bar_chart")
    assert scene.params["values"] == values


def test_nan_and_infinity_are_written_as_text() -> None:
    text = "## Data\n\n| Name | Loss | Note |\n|---|---|---|\n| A | NaN | x |\n| B | inf | y |\n"
    config = yaml.safe_load(plan_yaml(make_plan(parse_outline(text))))
    rows = next(s for s in config["scenes"] if s["type"] == "table")["params"]["rows"]
    assert [row[1] for row in rows] == ["NaN", "inf"]


def test_money_column_gets_a_value_format() -> None:
    scene = one("## Cost\n\n| Plan | Price |\n|---|---|\n| Basic | $1,200 |\n| Pro | $2,500 |\n", "bar_chart")
    assert scene.params["values"] == [1200, 2500] and scene.params["value_format"] == "${:,.0f}"


def test_short_code_becomes_code_with_highlights() -> None:
    text = "## Code\n\nWe load the data.\n\n```python\ndata = load()\n\nmodel = fit(data)\nsave(model)\n```\n\nThen we fit and save.\n"
    scene = one(text, "code")
    assert scene.params["language"] == "python" and scene.params["highlight"] == ["1", "3-4"]
    assert scene.beats == ["We load the data.", "Then we fit and save."]


def test_long_code_becomes_walkthrough() -> None:
    code = "\n\n".join(f"def f{n}():\n    a = {n}\n    return a" for n in range(6))
    scene = one(f"## Walk\n\n```py\n{code}\n```\n", "code_walkthrough")
    assert len(scene.params["steps"]) == len(scene.beats) == 6
    assert scene.params["steps"][0] == {"lines": "1-3"} and scene.params["language"] == "python"


def test_maths() -> None:
    assert one("## F\n\n$$E = mc^2$$\n", "equation").params["latex"] == "E = mc^2"
    assert one("## F\n\n$$a = b$$\n\n$$b = c$$\n", "equation").params["latex"] == ["a = b", "b = c"]
    scene = one("## Solve\n\n$$\n2x + 3 = 11 \\\\\n2x = 8 \\\\\nx = 4\n$$\n", "equation_derivation")
    assert scene.params["steps"] == ["2x + 3 = 11", "2x = 8", "x = 4"] and len(scene.beats) == 3


def test_image_found_is_copied_else_generated(tmp_path: Path) -> None:
    (tmp_path / "pics").mkdir()
    (tmp_path / "pics" / "lab.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    plan = plan_of("## Lab\n\n![Our lab](pics/lab.png)\n\nEverything ran here.\n", base=tmp_path)
    scene = next(s for s in plan.scenes if s.type == "image")
    assert scene.params["path"] == "assets/lab.png" and scene.params["caption"] == "Our lab"
    assert plan.assets == {"assets/lab.png": (tmp_path / "pics" / "lab.png").resolve()}
    missing = one("## Harbour\n\n![a quiet harbour at dawn](nowhere.png)\n", "image", base=tmp_path)
    assert missing.params["generate"] == "a quiet harbour at dawn" and any("not found" in t for t in missing.todos)


def test_quote_keeps_two_beats() -> None:
    scenes = scenes_of(
        "## Simple\n\n> Simplicity is prerequisite for reliability.\n> — Edsger W. Dijkstra\n\n"
        "Simple systems fail less often than clever ones. They are easier to fix at three in the morning. "
        "And they are easier to explain to a new team.\n"
    )
    quote = next(s for s in scenes if s.type == "quote")
    assert quote.params == {"text": "Simplicity is prerequisite for reliability.", "author": "Edsger W. Dijkstra"}
    assert len(quote.beats) == 2
    assert scenes[-1].type in ("bullets", "text_card") and scenes[-1] is not quote


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Teams that automate deploys ship 46% more often than the rest.", {"value": 46, "suffix": "%", "label": "more often than the rest"}),
        ("A cache makes the page 40x faster.", {"value": 40, "suffix": "x"}),
        ("The bill went from 120 to 15 dollars a month.", {"value": 15, "comparison": {"value": 120, "kind": "before"}}),
        ("The startup raised $3.5 million last year.", {"prefix": "$", "value": 3.5, "suffix": "M"}),
    ],
)
def test_prominent_numbers_become_stat(sentence: str, expected: dict[str, Any]) -> None:
    scene = one(f"## Numbers\n\n{sentence}\n", "stat")
    assert expected.items() <= scene.params.items()


@pytest.mark.parametrize(
    ("sentence", "number", "before"),
    [
        ("The price fell from $120 to $45 in one year.", "$45", 120),
        ("Revenue grew from $2 million to $9 million.", "$9M", 2),
        ("Revenue grew from $900K to $1.2M last year.", "$1.2M", 0.9),
        ("Revenue fell from $1.2 million to $900,000.", "$900000", 1200000),
        ("Sales went from 2 to 9 million.", "9M", 2),
        ("Growth fell from 5% to -2% in May.", "-2%", 5),
        ("The price dropped from about $120 down to $45.", "$45", 120),
        ("Sales changed by -12% last year.", "-12%", None),
        ("Sales changed by −12% last year.", "-12%", None),
        ("The fund lost -$5 million in May.", "−$5M", None),
        ("The market is worth $2 trillion today.", "$2T", None),
        ("From 2019 to 2024 revenue grew 40% a year.", "40%", None),
        ("The price fell from $120 in May to $45 in June.", "$45", None),
        ("We gave $5 million to 40 schools.", "$5M", None),
        ("We gave $500 to 40 families.", "$500", None),
        ("Users grew from 0 to 5 million.", "5M", 0),
        ("The team doubled from 5 to 10 people.", "10", 5),
        ("The club has tripled, from 200 to 600 members.", "600", 200),
        ("The count rises from 5 to 50.", "50", 5),
        ("Inflation eased from 9.1% to 3.2%.", "3.2%", 9.1),
    ],
)
def test_stat_says_the_number_of_the_text(sentence: str, number: str, before: float | None) -> None:
    params = _stat_params(sentence, None)
    assert params is not None and _number_text(params) == number
    assert params.get("comparison") == (None if before is None else {"value": before, "kind": "before"})


@pytest.mark.parametrize(
    "sentence",
    [
        "From 2019 to 2024 the team rebuilt everything.",
        "Attendance grew from 1950 to 2010.",
        "We work from 9 to 5 every day.",
        "She went to work from 9 to 5.",
        "The temperature rose from 9 to 5 pm.",
        "Prices range from $5 to $10 a month.",
        "Plans from $5 to $50 a month.",
        "Adoption rose from 2019 to 45% today.",
        "Population grew from 1950 to 8 billion.",
        "In the fall we work from 9 to 5.",
        "Plans cost $5-10 a month.",
        "Expect 10-12% growth.",
        "Keep it between 20% and 80%.",
        "The price went from $120 to €45.",
        "Adoption rose from 12% to 45 users.",
        "Revenue fell from $2 million to $900.",
        "Users grew from 900 to 1.2 million.",
        "The call took $1.5ms to bill.",
        "Draw a 3 x 4 grid.",
    ],
)
def test_doubtful_numbers_give_no_stat(sentence: str) -> None:
    assert _stat_params(sentence, None) is None


@pytest.mark.parametrize(
    ("language", "sentence", "number"),
    [
        # limits
        ("en", "Deals over $3 million are rare.", ">$3M"),
        ("en", "Losses of more than -$5 million hurt.", ">−$5M"),
        ("en", "It runs in less than 40% of the time.", "<40%"),
        ("en", "It takes no more than 40% of memory.", "≤40%"),
        ("en", "Expect at least 40% growth.", "≥40%"),
        ("en", "It keeps no less than 40% of users.", "≥40%"),
        ("en", "Save up to 40% on hosting.", "≤40%"),
        ("en", "In 2024 up to 40% of users left.", "≤40%"),
        ("en", "Rates are 40% or less in winter.", "≤40%"),
        ("en", "Now 40%+ of users pay.", "≥40%"),
        ("en", "Turnout was 60% or higher in most towns.", "≥60%"),
        ("en", "There is less than a 40% chance of rain.", "<40%"),
        ("en", "Costs fell up to 40% last year.", "≤40%"),
        ("en", "Up to 40% or more of users left.", None),
        ("en", "It is faster than 40% of rivals.", None),
        ("en", "Prices went up to 40% of income.", "40%"),
        ("en", "It all adds up to $5 million a year.", "$5M"),
        ("en", "Demand rose from 5% in May up to 12% in June.", "12%"),
        ("en", "The price fell from $120 up to $45.", "$45"),
        ("en", "The price fell from over $120 to $45.", None),
        ("en", "The price fell from $120 to under $45.", None),
        ("en", "The rate rose from 5% to up to 9%.", None),
        ("pt-BR", "Mais de 40% dos clientes pagam.", ">40%"),
        ("pt-BR", "Economize até 40% por mês.", "≤40%"),
        ("pt-BR", "O preço subiu até 40% em maio.", "40%"),
        ("pt-BR", "São 40% ou mais dos casos.", "≥40%"),
        ("de", "Nicht mehr als 40% der Nutzer zahlen.", "≤40%"),
        ("de", "Mindestens 40% der Nutzer zahlen.", "≥40%"),
        ("de", "Die Quote stieg von 5% auf bis zu 9%.", None),
        # negations
        ("en", "This does not save 40%, the new pump saves 20%.", "20%"),
        ("en", "This doesn’t save 40% of the cost.", None),
        ("en", "It never took 1.5 days or 40% of the cost.", None),
        ("en", "The price did not fall from $120 to $45.", None),
        ("en", "It does not cost more than 40% of the budget.", None),
        ("en", "Not only 40% of users stay.", "40%"),
        ("en", "Nobody saves 40% with this.", None),
        ("en", "You win without paying $500 a month.", None),
        ("en", "Without insulation a house loses 40% of its heat.", "40%"),
        ("en", "No doubt 40% of users will leave.", "40%"),
        ("en", "73% of developers do not test.", "73%"),
        ("pt-BR", "Isso não economiza 40% por mês.", None),
        ("pt-BR", "Não é só 40% mais rápido.", "40%"),
        ("pt-BR", "No Brasil 40% dos clientes pagam.", "40%"),
        ("de", "Es spart nicht 40% der Kosten.", None),
        # unread magnitudes and written decimals
        ("en", "The debt hit $5 quadrillion.", None),
        ("en", "They raised $5 lakh today.", None),
        ("en", "Coffee costs $1.50 a cup.", "$1.50"),
        ("en", "Coffee costs less than $1.50 a cup.", "<$1.50"),
        ("en", "Coffee rose from $1.50 to $2 a cup.", "$2.00"),
        ("en", "The fund lost $1.50 million.", "$1.5M"),
    ],
)
def test_stat_keeps_limits_negations_and_decimals(language: str, sentence: str, number: str | None) -> None:
    params = _stat_params(sentence, language)
    assert (None if params is None else _number_text(params)) == number


@pytest.mark.parametrize(
    ("language", "limit"),
    [("en", "up to 40%"), ("en", "at least 40%"), ("en", "more than 40%"), ("en", "40% or more"), ("pt", "40% ou mais"), ("de", "mehr als 40%")],
)
def test_a_long_sentence_is_not_cut_inside_a_limit(language: str, limit: str) -> None:
    others = [f"word{n}" for n in range(22)]
    for at in range(len(others) + 1):
        pieces = split_long(" ".join([*others[:at], limit, *others[at:]]), language)
        assert len(pieces) > 1 and any(limit in piece for piece in pieces), pieces


def test_limit_words_are_not_in_the_label_and_the_draft_validates(tmp_path: Path) -> None:
    text = "## Costs\n\nMore than $1.50 per user is lost every single day.\n\n## Users\n\nNow 40% or more of all users pay for it.\n"
    plan = plan_of(text)
    assert [s.params["label"] for s in plan.scenes if s.type == "stat"] == ["per user is lost every single", "of all users pay for it"]
    config = tmp_path / "video.yaml"
    config.write_text(plan_yaml(plan), encoding="utf-8")
    assert validate_all(Project.load(config))[0] == []
    assert [s["params"]["prefix"] for s in plan_config(plan)["scenes"] if s["type"] == "stat"] == [">$", "≥"]


@pytest.mark.parametrize(
    ("beat", "label"),
    [
        ("The old model scored 60%. The new one is free.", "The old model scored"),
        ("We shipped it. A cache makes it 40x faster.", "faster with a cache"),
        ("Costs fell. The price fell from $120 to $45. We cheered.", "The price fell"),
        ("Dr. Smith saw sales of $1.2 million in the U.S. last year. Good.", "in the U.S. last year"),
        ("We shipped it.\nThe old  model\nscored 60%.\nThe new one is free.", "The old model scored"),
        ("73%. That is the share of developers who test.", "the share of developers who test"),
        ("It is 73%. That is the share of developers who test.", "the share of developers who test"),
        ("The old model scored 60%.", "The old model scored"),
    ],
)
def test_stat_label_comes_from_the_sentence_of_the_number(beat: str, label: str) -> None:
    params = _stat_params(beat, None)
    assert params is not None and params["label"] == label
    assert params.get("comparison") == ({"value": 120, "kind": "before"} if "$120" in beat else None)


@pytest.mark.parametrize(
    ("beat", "label"),
    [
        ("Sales fell by 12% in 2021.", "Sales fell in 2021"),
        ("Accuracy fell from 92% to 71% after the change.", "Accuracy fell after the change"),
        ("Emissions are down 20% since 1990.", "Emissions are down since 1990"),
        ("From 2019 to 2024 revenue grew 40% a year.", "From 2019 to 2024 revenue grew each year"),
        ("Sales of the new electric cars in Europe fell by 12% in 2021.", "Sales of new electric cars in Europe fell"),
        ("Sales fell 20%, the company said.", "Sales fell"),
        ("The rate fell by over 20% in May.", "The rate fell in May"),
        ("The bill fell from 120 to 15 dollars a month.", "dollars a month"),
        # what the verb changes stands between it and the number
        ("The bank cut rates by 40% in winter.", "The bank cut rates in winter"),
        ("We cut the build time by 70%.", "We cut the build time"),
        ("We cut costs by 5% a year.", "We cut costs each year"),
        ("The pilot reduced errors by 80% while costs rose.", "The pilot reduced errors"),
        ("The price cut announced by 40% of shops in May failed.", "of shops in May failed"),
        # the new value, not the size of the change
        ("Profit fell to $5 million in 2020.", "Profit fell to"),
        ("The rate fell to below 20% in May.", "The rate fell to"),
        ("Debt rose to 120% of GDP in 2020.", "of GDP in 2020"),
        ("The population grew to 3 million people by 2020.", "people by 2020"),
        # another amount, or another change, in another clause
        ("GDP fell 3.4% in 2020 and grew 5.9% in 2021.", "GDP fell in 2020"),
        ("Unemployment fell 2% while wages rose 5%.", "Unemployment fell"),
        ("Unemployment fell 2% while wages rose sharply.", "Unemployment fell"),
        ("Although prices rose, sales fell 20% in May.", "Sales fell in May"),
        ("20% of users stayed and 30% left.", "of users stayed"),
        ("This does not save 40%, the new pump saves 20%.", "The new pump saves"),
        # what was lost or gained
        ("The town lost 25% of its people.", "of its people lost by the town"),
        ("The town has lost 25% of its people since 1990.", "of its people lost by the town"),
        ("In 2020 the town lost 25% of its people.", "of its people lost"),
        ("It lost 25% of its value.", "of its value lost"),
        ("The dam lost 30% of its water, and farmers left.", "of its water lost by the dam"),
        ("The state shed 20% of its jobs and gained 5% of its people.", "of its jobs shed by the state"),
        ("The town of 4,000 people lost 25% of its 4,000 people.", "of its 4,000 people lost"),
    ],
)
def test_stat_label_says_what_happened(beat: str, label: str) -> None:
    params = _stat_params(beat, None)
    assert params is not None and params["label"] == label


@pytest.mark.parametrize(
    "beat",
    [
        "This does not save 40%, it saves 20%.",
        "It fell 20%.",
        "Traffic grew 3x in 2020, then fell 40% in 2021.",
        "If prices rise 10%, demand falls 5%.",
        "The rate fell below 20% in May.",
        "The town could lose 25% of its people.",
        "The army lost 30% of its men, women and children.",
        "It rose to 8% in April.",
        "If you cut sugar by 40% in a week, you sleep better.",
        "The team lost 40% of the time.",
        "People who lost 10% of their weight lived longer.",
        "Exports fell 2 million tonnes in 2020.",
        "Sales fell 20% less than every one of the analysts had expected.",
        "The reports of the last seven years all say that the sales fell 20%.",
    ],
)
def test_no_stat_when_its_label_would_mislead(beat: str) -> None:
    assert _stat_params(beat, None) is None


@pytest.mark.parametrize(
    ("language", "beat", "label"),
    [
        ("pt-BR", "O PIB caiu 3,4% em 2020 e cresceu 5,9% em 2021.", "em 2020"),
        ("es", "Las ventas cayeron 20% y los costos subieron 5%.", "Las ventas cayeron"),
    ],
)
def test_stat_label_leaves_out_another_amount_in_every_language(language: str, beat: str, label: str) -> None:
    params = _stat_params(beat, language)
    assert params is not None and params["label"] == label


def test_stat_label_skips_a_portuguese_sentence_that_says_nothing() -> None:
    params = _stat_params("É 73%. Essa é a parcela dos desenvolvedores.", "pt-BR")
    assert params is not None and "parcela dos desenvolvedores" in params["label"]


def test_sentence_spans_point_into_the_text() -> None:
    text = "  Dr. Smith  came.\n\nHe left at 5.  Good "
    assert [text[a:b] for a, b in sentence_spans(text)] == ["Dr. Smith  came.", "He left at 5.", "Good"]
    assert sentence_spans("  ") == []


def test_portuguese_and_german_changes() -> None:
    params = _stat_params("O preço caiu de R$ 1.200 para R$ 450 em um ano.", "pt-BR")
    assert params is not None and (_number_text(params), params["comparison"]["value"]) == ("R$450", 1200)
    params = _stat_params("O custo recuou de 120 para 90 reais.", "pt-BR")
    assert params is not None and (params["value"], params["comparison"]["value"]) == (90, 120)
    assert _stat_params("Trabalhamos de 9 a 5 todo dia.", "pt-BR") is None
    assert _stat_params("Os juros são de 5% a 12% ao ano.", "pt-BR") is None
    params = _stat_params("Der Preis stieg von 5 auf 9 Euro.", "de")
    assert params is not None and (params["value"], params["comparison"]["value"]) == (9, 5)


def test_portuguese_stat_leaves_its_marks_to_the_language() -> None:
    scene = one("## Números\n\nO tempo caiu para 3,5 vezes menos.\n", "stat", language="pt-BR")
    assert scene.params["value"] == 3.5 and not {"decimal_mark", "thousands"} & scene.params.keys()


# ----- lists keep the order of the document ---------------------------------------------------------

LISTS = {
    "icon_grid": "- **Speed**: users leave after three seconds\n- **Cost**: every query costs money\n- **Trust**: errors drive customers away\n",
    "process": "1. **Build**: compile the package in release mode\n2. **Test**: run the suite on a clean machine\n3. **Ship**: upload the wheel to the index\n",
    "timeline": "- 1969: ARPANET sends its first message\n- 1983: TCP/IP is adopted by every host\n- 1991: The Web opens to the public\n",
    "bullets": "- Locks block every reader during long updates\n- Missing indexes force scans of whole tables\n- Network round trips add a delay each time\n",
}
SPOKEN = {
    "icon_grid": ["Users leave after three seconds.", "Every query costs money.", "Errors drive customers away."],
    "process": ["Compile the package in release mode.", "Run the suite on a clean machine.", "Upload the wheel to the index."],
    "timeline": ["ARPANET sends its first message.", "TCP/IP is adopted by every host.", "The Web opens to the public."],
    "bullets": ["Locks block every reader during long updates.", "Missing indexes force scans of whole tables.", "Network round trips add a delay each time."],
}
UNRELATED = ["Results came quickly in the first year.", "Nobody had expected this outcome at all.", "Many papers wrote about it for months."]


def section_beats(text: str) -> list[str]:
    """Every beat of the only section of ``text``, in order."""
    return [beat for scene in scenes_of(f"# T\n\n## Part\n\n{text}") if scene.type != "title" for beat in scene.beats]


@pytest.mark.parametrize("kind", LISTS)
def test_a_closing_sentence_is_spoken_after_the_list(kind: str) -> None:
    scene = one(f"## Part\n\n{LISTS[kind]}\nNothing else matters here.\n", kind)
    assert scene.beats == [*SPOKEN[kind], "Nothing else matters here."]


@pytest.mark.parametrize("kind", LISTS)
@pytest.mark.parametrize("count", [2, 3])
def test_several_closing_sentences_follow_the_list(kind: str, count: int) -> None:
    text = f"Here is the list.\n\n{LISTS[kind]}\n{' '.join(UNRELATED[:count])}\n"
    assert " ".join(section_beats(text)) == " ".join(["Here is the list.", *SPOKEN[kind], *UNRELATED[:count]])


@pytest.mark.parametrize("kind", LISTS)
def test_as_many_unrelated_sentences_as_items_do_not_replace_them(kind: str) -> None:
    assert " ".join(section_beats(f"{' '.join(UNRELATED)}\n\n{LISTS[kind]}")) == " ".join([*UNRELATED, *SPOKEN[kind]])


def test_sentences_naming_each_item_still_replace_its_own() -> None:
    told = ["Speed keeps your visitors on the page.", "Cost grows with every new customer.", "Trust is lost in one bad day."]
    for text in (f"{' '.join(told)}\n\n{LISTS['icon_grid']}", f"{LISTS['icon_grid']}\n{' '.join(told)}\n"):
        assert section_beats(text) == told


def test_names_spread_over_both_sides_of_a_list_do_not_replace_its_sentences() -> None:
    before, after = "Everybody asks about speed first.", "Cost comes up later. Trust comes up when it is gone."
    said = section_beats(f"{before}\n\n{LISTS['icon_grid']}\n{after}\n")
    assert " ".join(said) == " ".join([before, *SPOKEN["icon_grid"], after])


@pytest.mark.parametrize("closing", ["Check it all before you climb.", " ".join(UNRELATED)])
def test_own_sentences_are_spoken_beside_an_item_without_one(closing: str) -> None:
    gear = "- **Helmet**: protects the head from falling stones\n- Gloves\n- **Boots**: keep the feet dry and stable\n"
    own = ["Protects the head from falling stones.", "Gloves.", "Keep the feet dry and stable."]
    assert " ".join(section_beats(f"You need three things.\n\n{gear}\n{closing}\n")) == " ".join(["You need three things.", *own, closing])


@pytest.mark.parametrize(
    ("kind", "items", "beats"),
    [
        ("bullets", "- Pressure in the pipe: under 30 bar\n- **Noise** below 80 dB\n- **Motor** off\n", ["Pressure in the pipe: under 30 bar.", "Noise below 80 dB.", "Motor off."]),
        ("bullets", "- **Noise** - below 80 dB\n- **Pressure in the pipe** — never let it rise\n- **Frost** -5 °C\n",
         ["Noise - below 80 dB.", "Never let it rise.", "Frost -5 °C."]),
        ("process", "1. Motor: start it\n2. Pump: keep the valve open all day\n", ["Motor: start it.", "Keep the valve open all day."]),
        ("icon_grid", "- **Speed:** 30 km/h\n- Cost: 5 euros\n", ["Speed: 30 km/h.", "Cost: 5 euros."]),
        ("timeline", "- 1914: war begins\n- 1918: war ends\n", ["War begins.", "War ends."]),
    ],
)
def test_a_short_description_is_spoken_with_its_label(kind: str, items: str, beats: list[str]) -> None:
    scene = one(f"## Part\n\n{items}", kind)
    assert scene.beats == beats
    assert not any("left out" in todo for todo in scene.todos)


@pytest.mark.parametrize(
    ("items", "left_out"),
    [
        ("- Pressure: under 30 bar\n- Noise: below 80 dB\n", '"Pressure: under 30 bar"; say it or delete it'),
        ("- Pressure: never let it rise over 30 bar\n- **Noise:** keep\n",
         '"Pressure: never let it rise over 30 bar", "Noise: keep"; say them or delete them'),
        ("- 1914: pressure rises\n- 1918: noise is measured in all of Europe\n", '"1918: noise is measured in all of Europe"; say it or delete it'),
        ("- Pressure\n- Noise: below 80 dB\n", None),
    ],
)
def test_a_description_the_prose_does_not_say_gets_a_todo(items: str, left_out: str | None) -> None:
    prose = ["Watch the pressure first.", "Then hold the noise well below 80 dB."]
    scenes = scenes_of(f"# T\n\n## Part\n\n{' '.join(prose)}\n\n{items}")
    assert scenes[-1].beats == prose
    expected = [] if left_out is None else [f"left out of the narration: {left_out}"]
    assert [todo for todo in scenes[-1].todos if "left out" in todo] == expected


def test_nouns_with_a_closing_sentence_keep_their_order() -> None:
    nouns = "- Speed\n- Cost\n- Security\n"
    assert section_beats(f"{nouns}\nThese three add up quickly.\n") == ["Speed.", "Cost.", "Security.", "These three add up quickly."]
    assert section_beats(f"It pays off in many ways.\n\n{nouns}\nThese add up quickly.\n") == [
        "It pays off in many ways.", "Cost.", "Security.", "These add up quickly."]


def test_two_closing_beats_get_a_scene_of_their_own() -> None:
    closing = ["Results came quickly in the first year of the whole project.", "Nobody in the whole company had expected this outcome at all."]
    scenes = scenes_of(f"## Part\n\n{LISTS['process']}\n{' '.join(closing)}\n")
    place = [scene.type for scene in scenes].index("process")
    assert scenes[place].beats == SPOKEN["process"] and scenes[place + 1].beats == closing


@pytest.mark.parametrize("count", [2, 3])
def test_prose_after_a_comparison_is_spoken_after_it(count: int) -> None:
    closing = [
        "Results came quickly in the first year of the whole project.",
        "Nobody in the whole company had expected this outcome at all.",
        "Many papers and magazines wrote about it for months and months.",
    ][:count]
    lists = "Pros:\n\n- No commute\n- Quiet focus\n\nCons:\n\n- Lonely days\n- Slow answers\n"
    said = " ".join(section_beats(f"Many teams now work from home on most days of the week.\n\n{lists}\n{' '.join(closing)}\n"))
    places = [said.index(part) for part in ("Many teams", "o commute", "onely days", *closing)]
    assert places == sorted(places)


def test_vs_heading_with_two_lists_becomes_comparison() -> None:
    text = "## Monolith vs Microservices\n\nMonolith:\n\n- One deploy\n- Simple setup\n\nMicroservices:\n\n- Many deploys\n- Network failures\n"
    scene = one(text, "comparison")
    assert [c["heading"] for c in scene.params["columns"]] == ["Monolith", "Microservices"]
    assert scene.params["columns"][1]["points"] == ["Many deploys", "Network failures"] and scene.params["vs"] == "vs"


def test_pros_and_cons_lists_become_comparison() -> None:
    text = "## Remote work\n\nPros:\n\n- No commute\n- Quiet focus\n\nCons:\n\n- Lonely days\n"
    scene = one(text, "comparison")
    assert [c.get("tone") for c in scene.params["columns"]] == ["positive", "negative"] and "vs" not in scene.params


def test_vs_heading_over_prose_becomes_comparison() -> None:
    text = "## Tabs vs Spaces\n\nTabs let every reader pick a width. Spaces look the same everywhere you paste them.\n"
    scene = one(text, "comparison")
    assert [len(c["points"]) for c in scene.params["columns"]] == [1, 1]


def test_arrow_chain_becomes_diagram() -> None:
    scene = one("## Flow\n\nRequest -> Cache -> Database\nCache -> Logs\n", "diagram")
    assert [n["id"] for n in scene.params["nodes"]] == ["request", "cache", "database", "logs"]
    assert scene.params["edges"] == ["request -> cache", "cache -> database", "cache -> logs"]


def test_prose_without_cues() -> None:
    assert one("## Idea\n\nOne thought on its own here.\n", "text_card").params["text"] == "Idea"
    scene = one(
        "## Why\n\nMeetings are cheap to schedule and expensive to attend. Nobody ever sees the total bill of them. "
        "Calendars fill up one small invitation at a time.\n",
        "bullets",
    )
    assert len(scene.params["items"]) == len(scene.beats) == 3


# ----- structure ----------------------------------------------------------------------------------------


CODE_OUTLINE = """# The `<video>` element

## `__init__` and `List<String>`

- `<video>` plays a clip
- **`__init__`** runs when the object is made
- `List<String>`: holds the names of the clips
- **`**kwargs`** collects the other named arguments

## Sizes of `<video>`

| tag | size |
|---|---|
| `<video>` | 3 |
| `List<String>` | 5 |

## Methods

| name | returns |
|---|---|
| `__init__` | `List<String>` |

## Playback

Use the `<video>` tag for every clip on the page. Python calls `__init__` before any other method runs.

## `<video>` vs `<audio>`

The `<video>` tag shows moving pictures. The `<audio>` tag only plays recorded sound.

## Picture

![a `<video>` player](missing.png)

## Flow

`<video>` -> `__init__`
"""


def test_inline_code_reaches_every_scene_as_written() -> None:
    plan = plan_of(CODE_OUTLINE)
    title, bullets, chart, table, prose, versus, picture, flow = plan.scenes
    assert title.params["title"] == "The <video> element"
    assert bullets.params == {
        "heading": "__init__ and List<String>",
        "items": ["<video> plays a clip", "__init__", "List<String>", "**kwargs"],
    }
    assert bullets.beats[1:] == [
        "Runs when the object is made.",
        "Holds the names of the clips.",
        "Collects the other named arguments.",
    ]
    assert (chart.type, chart.params["title"]) == ("bar_chart", "Sizes of <video>")
    assert chart.params["labels"] == ["<video>", "List<String>"]
    assert table.params["rows"] == [["__init__", "List<String>"]]
    assert prose.beats == [
        "Use the <video> tag for every clip on the page.",
        "Python calls __init__ before any other method runs.",
    ]
    assert prose.params["items"][0].startswith("Use <video> tag")
    assert "__init__" in prose.params["items"][1]
    assert [c["heading"] for c in versus.params["columns"]] == ["<video>", "<audio>"]
    assert versus.beats[0] == "The <video> tag shows moving pictures."
    assert picture.params["generate"] == "a <video> player"
    assert [n["label"] for n in flow.params["nodes"]] == ["<video>", "__init__"]
    assert yaml.safe_load(plan_yaml(plan))["scenes"] == plan_config(plan)["scenes"]


def test_title_subtitle_and_hook() -> None:
    scenes = scenes_of("# Caching\n\nA short explainer.\n\nYour app feels slow, and the database is why.\n")
    assert scenes[0].type == "title" and scenes[0].params == {"title": "Caching", "subtitle": "A short explainer"}
    assert scenes[0].beats == ["Your app feels slow, and the database is why."]


def test_an_opening_number_comes_before_the_title() -> None:
    scenes = scenes_of("# Meetings\n\nEngineers spend 30% of their week in meetings.\n")
    assert [s.type for s in scenes] == ["stat", "title"]
    assert any("placeholder" in t for t in scenes[1].todos)


def test_title_option_and_default_title() -> None:
    assert plan_of("# Doc title\n\nText here for the title.\n", title="Mine").title == "Mine"
    assert plan_of("Just a paragraph of text.\n", default_title="My file").title == "My file"


def test_summary_ends_with_end_card_and_links() -> None:
    text = "## Part\n\nSome words here to say.\n\n## Conclusion\n\n- Measure first\n- Cache second\n- Expire always\n\nTry it today. Code at [GitHub](https://github.com/me/x).\n"
    scenes = scenes_of(text)
    assert scenes[-1].type == "end_card"
    assert scenes[-1].params["lines"] == ["github.com/me/x"] and scenes[-1].beats == ["Try it today. Code at GitHub."]
    assert scenes[-2].type in ("bullets", "icon_grid")


def test_no_closing_section_is_noted() -> None:
    plan = plan_of("## Only part\n\nNothing else to say here.\n")
    assert any("no closing section" in n for n in plan.notes)


def long_outline(sections: int = 4) -> str:
    prose = " ".join(f"This is sentence number {n} of the section, and it carries about twelve words." for n in range(8))
    parts = "\n\n".join(f"## Section {k}\n\n{prose}" for k in range(1, sections + 1))
    return f"# Long video\n\n{parts}\n\n## Summary\n\nThanks for watching this one.\n"


def test_long_videos_get_chapter_cards_and_a_progress_bar() -> None:
    plan = plan_of(long_outline())
    cards = [s for s in plan.scenes if s.type == "chapter"]
    assert plan.chapters and [c.params["number"] for c in cards] == [1, 2, 3, 4]
    assert all(c.duration and not c.beats for c in cards)
    assert plan_config(plan)["overlays"] == [{"type": "progress_bar"}]
    short = plan_of("# Short\n\n## A\n\nWords.\n\n## B\n\nWords.\n\n## C\n\nWords.\n")
    assert not short.chapters and not any(s.type == "chapter" for s in short.scenes)


def test_subheadings_are_scene_boundaries() -> None:
    text = "## Part\n\n### First\n\n- Alpha item here\n- Beta item here\n\n### Second\n\n- Gamma item here\n- Delta item here\n"
    headings = [s.params.get("heading") for s in scenes_of(text) if s.type == "bullets"]
    assert headings == ["First", "Second"]


def test_scene_ids_are_unique_and_valid() -> None:
    plan = plan_of(long_outline(5))
    ids = [s.id for s in plan.scenes]
    assert len(ids) == len(set(ids)) and all(i.replace("_", "").isalnum() and i.isascii() for i in ids)


def test_long_beats_and_parentheses_get_todos() -> None:
    scene = one("## Note\n\nThis sentence (with an aside) is fine.\n", "text_card")
    assert any("parentheses" in t for t in scene.todos)


# ----- YAML and validation ------------------------------------------------------------------------------

RICH = """# Rich outline

The whole tour.

Every scene type the planner knows, in one file.

## Lists

- Speed
- Cost
- Security

1. Write the code
2. Run the tests

- 1957: Sputnik
- 1969: Apollo 11

## Data

| Where | Time |
|---|---|
| Memory | 0.1 ms |
| Network | 250 ms |

| Model | Params | Accuracy |
|---|---|---|
| Base | 110 | 0.812 |

## Why it matters

Teams ship 46% more often with tests.

## Code and maths

```python
x = 1
y = 2
```

$$E = mc^2$$

## Pictures

![a quiet harbour at dawn](missing.png)

> Simplicity is prerequisite for reliability.
> — Edsger W. Dijkstra

Request -> Cache -> Database

## Tabs vs Spaces

Tabs:

- Pick a width

Spaces:

- Same everywhere

## Summary

Try it today at https://example.org.
"""


@pytest.mark.slow
@pytest.mark.parametrize("fmt", ["16:9", "9:16"])
def test_rich_outline_validates(tmp_path: Path, fmt: str) -> None:
    plan = plan_of(RICH)
    types = {s.type for s in plan.scenes}
    assert types >= {"title", "icon_grid", "process", "timeline", "bar_chart", "table", "stat", "code", "equation", "image", "quote", "diagram", "comparison", "end_card"}
    result = write_plan(plan, tmp_path / "proj", fmt=fmt, preset="light_academic", source="rich.md")
    project = Project.load(result.config)
    problems, _ = validate_all(project)
    assert problems == []
    assert project.config.format.height == (1920 if fmt == "9:16" else 1080)


def test_yaml_round_trips_with_comments() -> None:
    plan = plan_of(RICH, language="en")
    text = plan_yaml(plan, source="rich.md")
    assert yaml.safe_load(text) == plan_config(plan)
    assert text.count("# TODO:") == plan.todo_count
    assert text.count("  # plan:") == len(plan.scenes)
    assert "from rich.md" in text and "\nlanguage: en\n" in text
    assert "code: |-\n        x = 1\n        y = 2\n" in text  # code as a literal block


def test_yaml_writer_edge_cases() -> None:
    params = {
        "code": "    indented first line\nback\n\nafter a blank",
        "latex": "\\frac{a}{b} = it's",
        "words": ["yes", "no", "null", "on", "plain", "with: colon", "#hash", "1.5"],
        "numbers": [0.1, 1e-07, 3, -2.5, True, None],
        "nested": [{"a": 1, "b": [1, 2]}, {"only": "x"}],
        "empty": [],
        "long": ["word " * 30],
    }
    plan = Plan("T: a title", [PlannedScene("s", "text_card", params, ["Ünïcode — and \"quotes\"."], reason="why", todos=["check"])])
    text = plan_yaml(plan)
    assert yaml.safe_load(text) == plan_config(plan)


def test_plan_is_deterministic() -> None:
    assert plan_yaml(plan_of(RICH)) == plan_yaml(plan_of(RICH))


def test_portuguese_outline_validates(tmp_path: Path) -> None:
    text = "# Testes\n\nUm guia rápido.\n\n## Como começar\n\n1. Escreva um teste para cada bug\n2. Rode os testes a cada commit\n\n## Conclusão\n\nComece hoje com um único teste.\n"
    plan = plan_of(text, language="pt-BR")
    result = write_plan(plan, tmp_path / "pt.yaml")
    project = Project.load(result.config)
    assert project.config.language == "pt-BR" and validate_all(project)[0] == []
    process = next(s for s in plan.scenes if s.type == "process")
    assert process.params["stages"] == ["Escreva teste", "Rode testes"]


def test_write_plan_refuses_to_overwrite(tmp_path: Path) -> None:
    from vidgen.errors import VidgenError

    plan = plan_of("## A\n\nSome words to say here.\n")
    target = tmp_path / "proj"
    result = write_plan(plan, target)
    assert result.created and (target / ".gitignore").is_file() and (target / "assets").is_dir()
    with pytest.raises(VidgenError, match="not empty"):
        write_plan(plan, target)
    again = write_plan(plan, target, force=True)
    assert not again.created
    (tmp_path / "x.yaml").write_text("title: x\n", encoding="utf-8")
    with pytest.raises(VidgenError, match="already exists"):
        write_plan(plan, tmp_path / "x.yaml")


def picture_plan(folder: Path, *pictures: tuple[str, bytes]) -> Plan:
    """A plan with one image scene per ``(path in folder, bytes)``."""
    for name, data in pictures:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return plan_of("".join(f"## Part {i}\n\nHere it is.\n\n![Chart {i}]({name})\n\n" for i, (name, _) in enumerate(pictures)), base=folder)


def image_paths(config: Path) -> list[str]:
    scenes = yaml.safe_load(config.read_text(encoding="utf-8"))["scenes"]
    return [s["params"]["path"] for s in scenes if s["type"] == "image"]


@pytest.mark.parametrize("force", [False, True])
def test_write_plan_never_overwrites_an_image(tmp_path: Path, force: bool) -> None:
    assets = tmp_path / "proj" / "assets"
    assets.mkdir(parents=True)
    (assets / "chart.png").write_bytes(b"red")
    plan = picture_plan(tmp_path / "src", ("chart.png", b"blue"), ("b/chart.png", b"green"))
    config = tmp_path / "proj" / "second.yaml"
    result = write_plan(plan, config, force=force)
    names = ["assets/chart_2.png", "assets/chart_3.png"]
    assert result.assets == list(plan.assets) == image_paths(config) == names
    assert [(assets / n).read_bytes() for n in ("chart.png", "chart_2.png", "chart_3.png")] == [b"red", b"blue", b"green"]
    again = write_plan(picture_plan(tmp_path / "src", ("chart.png", b"blue"), ("b/chart.png", b"green")), config, force=True)
    assert again.assets == [] and image_paths(config) == names and len(list(assets.iterdir())) == 3


def test_write_plan_reuses_an_image_already_in_assets(tmp_path: Path) -> None:
    plan = picture_plan(tmp_path, ("pics/chart.png", b"blue"), ("assets/chart.png", b"red"))
    result = write_plan(plan, tmp_path / "video.yaml", force=True)
    assert result.assets == ["assets/chart_2.png"]
    assert image_paths(result.config) == ["assets/chart_2.png", "assets/chart.png"]
    assert (tmp_path / "assets" / "chart.png").read_bytes() == b"red"


def test_image_names_differing_only_in_case_get_two_files(tmp_path: Path) -> None:
    plan = picture_plan(tmp_path / "src", ("a/Chart.png", b"blue"), ("b/chart.png", b"red"))
    assert write_plan(plan, tmp_path / "proj").assets == ["assets/Chart.png", "assets/chart_2.png"]


def test_refused_write_plan_copies_no_image(tmp_path: Path) -> None:
    from vidgen.errors import VidgenError

    plan = picture_plan(tmp_path / "src", ("chart.png", b"blue"))
    (tmp_path / "video.yaml").write_text("title: x\n", encoding="utf-8")
    with pytest.raises(VidgenError, match="already exists"):
        write_plan(plan, tmp_path / "video.yaml")
    assert not (tmp_path / "assets").exists()


# ----- the command ----------------------------------------------------------------------------------------


def test_cli_plan_human(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "talk.md"
    source.write_text(RICH, encoding="utf-8")
    out_dir = tmp_path / "talk"
    assert main(["plan", str(source), "--output", str(out_dir), "--title", "My talk"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("planned ") and "TODOs to review" in out and f"created project in {out_dir}" in out
    assert yaml.safe_load((out_dir / "video.yaml").read_text(encoding="utf-8"))["title"] == "My talk"


def test_cli_plan_json_and_image_copy(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "pic.png").write_bytes((ROOT / "src" / "vidgen" / "data" / "gallery" / "picture.png").read_bytes())
    source = tmp_path / "talk.txt"
    source.write_text("Talk\n\nA picture follows.\n\n![The lab](pic.png)\n", encoding="utf-8")
    assert main(["plan", str(source), "-o", str(tmp_path / "out" / "video.yaml"), "--json", "--language", "pt-br", "--format", "9:16"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] and doc["command"] == "plan" and doc["language"] == "pt-BR" and doc["format"] == "9:16"
    assert doc["scene_count"] == len(doc["scenes"]) and doc["beat_count"] >= 2 and doc["estimated_duration"] > 0
    assert doc["todo_count"] >= 1 and doc["problems"] == [] and doc["assets"] == ["assets/pic.png"]
    assert {"id", "type", "beats", "words", "estimated_duration", "reason", "todos"} <= doc["scenes"][0].keys()
    assert (tmp_path / "out" / "assets" / "pic.png").is_file()


def test_cli_plan_run_again_reports_no_new_picture(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from PIL import Image as PILImage

    source = tmp_path / "talk.md"
    source.write_text("# Talk\n\n## Lab\n\nA picture follows.\n\n![The lab](pic.png)\n", encoding="utf-8")
    PILImage.new("RGB", (4, 4), "blue").save(tmp_path / "pic.png")
    argv = ["plan", str(source), "-o", str(tmp_path / "out.yaml"), "--force"]
    assert main(argv) == 0
    assert "  copied assets/pic.png\n" in capsys.readouterr().out
    assert main(argv) == 0
    assert "copied" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["missing.md"], "no such file"),
        (["{src}", "--preset", "dark_tek"], "did you mean 'dark_tech'"),
        (["{src}", "--language", "not a tag"], "--language"),
    ],
)
def test_cli_plan_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], message: str) -> None:
    source = tmp_path / "a.md"
    source.write_text("## A\n\nWords here.\n", encoding="utf-8")
    argv = ["plan", *(a.replace("{src}", str(source)) for a in args), "-o", str(tmp_path / "p")]
    assert main(argv) == 1
    assert message in capsys.readouterr().err


# ----- the example (golden file) ----------------------------------------------------------------------------


def test_example_draft_is_current() -> None:
    """examples/plan/video.yaml is what `vidgen plan examples/plan/outline.md -o examples/plan/video.yaml
    --force` writes today; regenerate it after changing the planner."""
    blocks = parse_outline((EXAMPLE / "outline.md").read_text(encoding="utf-8"))
    plan = make_plan(blocks, PlanOptions(default_title="Outline", base=EXAMPLE))
    assert plan_yaml(plan, source="outline.md") == (EXAMPLE / "video.yaml").read_text(encoding="utf-8")


def test_example_draft_is_a_good_start() -> None:
    project = Project.load(EXAMPLE)
    assert validate_all(project)[0] == []
    types = [s.type for s in project.config.scenes]
    assert types[0] == "title" and types[-1] == "end_card" and types.count("chapter") >= 3
    assert {"stat", "icon_grid", "diagram", "process", "bar_chart", "equation", "code", "comparison", "quote"} <= set(types)
    assert 120 <= project.estimated_duration() <= 180
    beats = [b.text for s in project.config.scenes for b in s.beats]
    assert all(words(b) <= 20 for b in beats)
