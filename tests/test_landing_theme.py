"""The landing page deploys on its own, so it copies the app's colours. This keeps the copy honest."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgb|hsl)a?\(|\b(?:oklch|oklab|lab|lch)\(")


def read_css(path):
    return re.sub(r"/\*.*?\*/", "", (ROOT / path).read_text(encoding="utf-8"), flags=re.S)


def first_block(css, selector):
    match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, f"no {selector!r} block"
    return match.group(1)


def colours(block):
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]+)\s*;", block))


LANDING = read_css("landing/styles.css")
LIGHT = first_block(LANDING, ":root")
DARK = first_block(LANDING, ".site-header,\n.site-footer")


def assert_copied(landing_block, app_block):
    landing, app = colours(landing_block), colours(app_block)
    assert landing, "the landing page declares no colours"
    assert landing == {name: app.get(name) for name in landing}


def test_page_colours_match_the_app():
    assert_copied(LIGHT, first_block(read_css("frontend/src/index.css"), ":root"))


def test_header_and_footer_colours_match_the_sidebar():
    assert_copied(DARK, first_block(read_css("frontend/src/features/sidebar/Sidebar.css"), ".sidebar"))


def test_no_colour_is_written_outside_the_copies():
    rules = LANDING.replace(LIGHT, "").replace(DARK, "")
    assert COLOUR.findall(rules) == []
    for page in ("index.html", "app.html", "404.html"):
        styles = re.findall(r'style="([^"]*)"|<style.*?</style>', (ROOT / "landing" / page).read_text(encoding="utf-8"), re.S)
        assert COLOUR.findall(" ".join(styles)) == []
