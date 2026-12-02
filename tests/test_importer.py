"""Importer tests with synthetic fixtures only (no real recipe sites)."""

from __future__ import annotations

from pathlib import Path

import pytest

from custom_components.dishwish import importer
from custom_components.dishwish.store import get_store

from .conftest import call, jpeg_bytes

FIXTURES = Path(__file__).parent / "fixtures"

CATEGORIES = [
    {"id": "c-bake", "name": "Baking"},
    {"id": "c-vegan", "name": "Vegan"},
    {"id": "c-soup", "name": "Soup"},
]


def _draft(name: str, url: str = "https://www.example.org/r/1"):
    html = (FIXTURES / name).read_text("utf-8")
    node = importer.extract_recipe_node(html)
    assert node is not None
    return importer.build_draft(node, url, CATEGORIES, default_servings=4)


def test_direct_recipe():
    draft, image = _draft("jsonld_direct.html")
    assert draft["name"] == "Test Cake & Co"
    assert draft["description"] == "A simple cake."
    assert draft["servings"] == 4
    assert (draft["prep_minutes"], draft["cook_minutes"]) == (15, 60)
    assert [i["name"] for i in draft["ingredients"]] == ["flour", "eggs", "onion"]
    assert draft["ingredients"][0]["quantity"] == 200
    assert draft["ingredients"][2]["note"] == "finely diced"
    assert [s["text"] for s in draft["steps"]] == ["Sift the flour.", "Bake it."]
    assert set(draft["category_ids"]) == {"c-bake", "c-vegan"}
    assert draft["source_url"] == "https://www.example.org/r/1"
    assert draft["source_name"] == "example.org"
    assert image == "https://img.example.org/cake.jpg"
    assert draft["image_ids"] == [] and draft["visibility"] == "household"


def test_graph_with_sections_and_total_time():
    draft, image = _draft("jsonld_graph.html")
    assert draft["name"] == "Graph Soup"
    assert draft["servings"] == 6
    assert (draft["prep_minutes"], draft["cook_minutes"]) == (15, 30)  # total - cook
    assert [s["section"] for s in draft["steps"]] == ["Broth", "Broth", "Serve"]
    assert draft["ingredients"][1]["name"] == "Salt"
    assert draft["ingredients"][1]["quantity"] is None
    assert image == "/img/soup.png"


def test_list_with_string_instructions_and_total_only():
    draft, image = _draft("jsonld_list.html")
    assert draft["name"] == "List Salad"
    assert draft["servings"] == 2
    assert (draft["prep_minutes"], draft["cook_minutes"]) == (20, None)  # total only -> prep
    assert [s["text"] for s in draft["steps"]] == ["Wash the lettuce.", "Cut it.", "Serve."]
    assert image is None  # missing image is fine


def test_broken_block_is_skipped():
    draft, _ = _draft("jsonld_broken.html")
    assert draft["name"] == "Survivor"
    assert draft["servings"] == 4  # default


def test_no_recipe():
    html = (FIXTURES / "no_recipe.html").read_text("utf-8")
    assert importer.extract_recipe_node(html) is None
    assert importer.extract_recipe_node("<html>no scripts</html>") is None


def test_empty_recipe_node_rejected():
    with pytest.raises(importer.ImportFailed) as err:
        importer.build_draft({"@type": "Recipe"}, "https://x.org/", CATEGORIES)
    assert err.value.code == "no_recipe_found"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("PT1H30M", 90),
        ("P0DT45M", 45),
        ("PT90S", 2),
        ("P1DT1H", 1440),  # clamped to 24 h
        ("PT0M", 0),
        ("garbage", None),
        ("PT", None),
        (None, None),
        (45, None),
    ],
)
def test_parse_duration(value, expected):
    assert importer.parse_duration(value) == expected


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "192.168.1.5", "10.0.0.2", "::1"])
async def test_private_hosts_rejected(host):
    with pytest.raises(importer.ImportFailed) as err:
        await importer._check_host(host)
    assert err.value.code == "invalid_url"


@pytest.mark.parametrize(
    "url", ["ftp://example.org/x", "javascript:alert(1)", "not a url", "http://"]
)
def test_invalid_urls(url):
    with pytest.raises(importer.ImportFailed) as err:
        importer._validate_url(url)
    assert err.value.code == "invalid_url"


def test_url_too_long():
    with pytest.raises(importer.ImportFailed):
        importer._validate_url("https://example.org/" + "a" * 2000)


@pytest.fixture
def public_hosts(monkeypatch):
    async def ok(_host: str) -> None:
        return None

    monkeypatch.setattr(importer, "_check_host", ok)


async def test_import_via_websocket(
    hass, setup_integration, make_client, aioclient_mock, public_hosts
):
    html = (FIXTURES / "jsonld_direct.html").read_bytes()
    aioclient_mock.get(
        "https://old.example.org/r", status=301, headers={"Location": "https://www.example.org/r/1"}
    )
    aioclient_mock.get(
        "https://www.example.org/r/1",
        content=html,
        headers={"Content-Type": "text/html; charset=utf-8"},
    )
    aioclient_mock.get(
        "https://img.example.org/cake.jpg",
        content=jpeg_bytes((900, 700)),
        headers={"Content-Type": "image/jpeg"},
    )
    client, _ = await make_client("alice")

    resp = await call(client, "dishwish/recipes/import_url", url="https://old.example.org/r")
    assert resp["success"], resp
    draft = resp["result"]
    assert draft["name"] == "Test Cake & Co"
    assert draft["source_url"] == "https://www.example.org/r/1"  # after redirect
    assert len(draft["image_ids"]) == 1
    assert draft["category_ids"]
    # the draft is not saved
    assert (await call(client, "dishwish/recipes/list"))["result"] == []
    # but the image is processed and can be attached when saving
    store = get_store(hass)
    assert (store.images_dir / f"{draft['image_ids'][0]}_thumb.jpg").is_file()
    saved = await call(
        client,
        "dishwish/recipes/create",
        **{k: v for k, v in draft.items() if k not in ("category_ids", "new_categories")},
    )
    assert saved["success"], saved
    assert saved["result"]["shareable"] == 0
    assert saved["result"]["images"][0]["id"] == draft["image_ids"][0]


async def test_import_image_failure_does_not_fail(
    hass, setup_integration, make_client, aioclient_mock, public_hosts
):
    html = (FIXTURES / "jsonld_direct.html").read_bytes()
    aioclient_mock.get(
        "https://www.example.org/a", content=html, headers={"Content-Type": "text/html"}
    )
    aioclient_mock.get("https://img.example.org/cake.jpg", status=404)
    client, _ = await make_client("alice")
    resp = await call(client, "dishwish/recipes/import_url", url="https://www.example.org/a")
    assert resp["success"] and resp["result"]["image_ids"] == []


async def test_import_errors(hass, setup_integration, make_client, aioclient_mock, public_hosts):
    aioclient_mock.get(
        "https://www.example.org/none",
        content=(FIXTURES / "no_recipe.html").read_bytes(),
        headers={"Content-Type": "text/html"},
    )
    aioclient_mock.get("https://www.example.org/missing", status=404)
    aioclient_mock.get(
        "https://www.example.org/huge",
        content=b"x" * (5 * 1024 * 1024 + 10),
        headers={"Content-Type": "text/html"},
    )
    aioclient_mock.get(
        "https://www.example.org/loop",
        status=302,
        headers={"Location": "https://www.example.org/loop"},
    )
    client, _ = await make_client("alice")

    async def code(url: str) -> str:
        return (await call(client, "dishwish/recipes/import_url", url=url))["error"]["code"]

    assert await code("https://www.example.org/none") == "no_recipe_found"
    assert await code("https://www.example.org/missing") == "fetch_failed"
    assert await code("https://www.example.org/huge") == "too_large"
    assert await code("https://www.example.org/loop") == "fetch_failed"
    assert await code("ftp://www.example.org/x") == "invalid_url"


def test_image_candidates_and_meta_images():
    html = (FIXTURES / "jsonld_images.html").read_text("utf-8")
    node = importer.extract_recipe_node(html)
    assert importer.image_candidates(node) == [
        "https://img.example.org/broken.jpg",
        "https://img.example.org/ok.jpg",
    ]
    og = (FIXTURES / "jsonld_ogimage.html").read_text("utf-8")
    assert importer.extract_meta_images(og) == ["https://img.example.org/og.jpg?x=1&y=2"]
    assert importer.image_candidates({"@type": "Recipe"}) == []


async def test_import_uses_next_image_when_first_fails(
    hass, setup_integration, make_client, aioclient_mock, public_hosts
):
    page = (FIXTURES / "jsonld_images.html").read_bytes()
    aioclient_mock.get(
        "https://www.example.org/m", content=page, headers={"Content-Type": "text/html"}
    )
    aioclient_mock.get(
        "https://img.example.org/broken.jpg",
        content=b"<html>not an image</html>",
        headers={"Content-Type": "image/jpeg"},
    )
    aioclient_mock.get(
        "https://img.example.org/ok.jpg",
        content=jpeg_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    client, _ = await make_client("alice")
    resp = await call(client, "dishwish/recipes/import_url", url="https://www.example.org/m")
    assert resp["success"] and len(resp["result"]["image_ids"]) == 1
    sent = aioclient_mock.mock_calls[-1][3]
    assert sent["Referer"] == "https://www.example.org/m"
    assert "image/webp" in sent["Accept"]


async def test_import_falls_back_to_og_image(
    hass, setup_integration, make_client, aioclient_mock, public_hosts
):
    page = (FIXTURES / "jsonld_ogimage.html").read_bytes()
    aioclient_mock.get(
        "https://www.example.org/og", content=page, headers={"Content-Type": "text/html"}
    )
    aioclient_mock.get(
        "https://img.example.org/og.jpg?x=1&y=2",
        content=jpeg_bytes(),
        headers={"Content-Type": "image/jpeg"},
    )
    client, _ = await make_client("alice")
    resp = await call(client, "dishwish/recipes/import_url", url="https://www.example.org/og")
    assert resp["success"] and len(resp["result"]["image_ids"]) == 1


def test_template_macros_and_escaped_markup_become_plain_text():
    assert (
        importer.clean_text('Put {{ link("RZT", "1829", "Powidl") }} inside') == "Put Powidl inside"
    )
    assert importer.clean_text("{{ other() }}x") == "x"
    assert (
        importer.clean_text('See &lt;a href="https://x.example"&gt;the video&lt;/a&gt; now')
        == "See the video now"
    )
    html = (FIXTURES / "jsonld_template.html").read_text("utf-8")
    draft, _ = importer.build_draft(importer.extract_node(html), "https://x.org/", [], 4)
    assert draft["steps"][0]["text"] == "Put 1 tbsp plum jam on each disc."
    assert draft["steps"][1]["text"] == "See the video for the folding."
    assert (draft["ingredients"][0]["name"], draft["ingredients"][0]["note"]) == (
        "flour",
        "plain, type 480",
    )
    assert draft["ingredients"][1]["name"] == "onion (red, large)"


def test_categories_new_ones_are_suggested_and_existing_ones_matched():
    html = (FIXTURES / "jsonld_template.html").read_text("utf-8")
    node = importer.extract_node(html)
    draft, _ = importer.build_draft(node, "https://x.org/", CATEGORIES, 4)
    assert draft["new_categories"] == ["Germteig"]  # "Rezepte" suffix removed
    assert draft["category_ids"] == ["c-bake"]  # keyword "Baking" selects the existing category
    # an existing category named by the page is not suggested again
    node["recipeCategory"] = ["Baking Rezepte", "Soup", "A", "B", "C", "D"]
    draft, _ = importer.build_draft(node, "https://x.org/", CATEGORIES, 4)
    assert "c-bake" in draft["category_ids"] and "c-soup" in draft["category_ids"]
    assert draft["new_categories"] == ["A", "B", "C"]  # at most three new ones


def test_page_chrome_inside_the_instructions_is_dropped():
    html = (FIXTURES / "jsonld_chrome_steps.html").read_text("utf-8")
    draft, _ = importer.build_draft(importer.extract_node(html), "https://x.org/", [], 4)
    assert [s["text"] for s in draft["steps"]] == ["Form patties.", "Fry them hot."]
    assert all(s["section"] is None for s in draft["steps"])  # one section = the dish name, dropped


def test_amounts_are_taken_from_the_page_list_when_json_ld_lacks_them():
    html = (FIXTURES / "shop_quantities.html").read_text("utf-8")
    draft, _ = importer.build_draft(importer.extract_node(html), "https://x.org/", [], 4)
    rows = [
        (i["group_name"], i["quantity"], i["unit"], i["name"], i["note"])
        for i in draft["ingredients"]
    ]
    assert rows == [
        ("For the patties", 600, "g", "Beef", "fatty"),
        ("For the patties", None, "", "Salt", ""),
        ("For the buns", 4, "", "Buns", ""),
    ]


def test_page_list_that_differs_from_json_ld_is_ignored():
    html = (
        (FIXTURES / "shop_quantities.html").read_text("utf-8").replace("Buns</div>", "Rolls</div>")
    )
    draft, _ = importer.build_draft(importer.extract_node(html), "https://x.org/", [], 4)
    assert [i["quantity"] for i in draft["ingredients"]] == [None, None, None]


def test_nextjs_page_without_json_ld():
    html = (FIXTURES / "nextjs_page.html").read_text("utf-8")
    assert importer.extract_recipe_node(html) is None
    draft, image = importer.build_draft(
        importer.extract_node(html), "https://www.example.at/r", CATEGORIES, 4
    )
    assert draft["name"] == "Test Quiche" and draft["servings"] == 12
    assert draft["prep_minutes"] == 60 and draft["description"] == "Crisp and simple."
    assert image == "https://img.example.org/quiche.jpg"
    assert draft["new_categories"] == ["Gemüse", "Hauptspeise"]
    rows = [
        (i["group_name"], i["quantity"], i["unit"], i["name"], i["note"])
        for i in draft["ingredients"]
    ]
    assert rows == [
        ("Dough", 250, "g", "flour", ""),
        ("Dough", 160, "g", "butter", "soft"),
        ("Dough", 1, "", "egg", ""),
        ("Filling", 100, "ml", "cream", ""),
        ("Filling", 2, "Dose", "spread", ""),
        ("Filling", None, "", "salt", ""),
    ]
    assert [(s["section"], s["text"]) for s in draft["steps"]] == [
        (None, "Knead the dough."),
        (None, "Bake it."),
        ("Serve", "Slice."),
    ]


def _microdata(html: str):
    node = importer.extract_node(html)
    assert node is not None
    return importer.build_draft(node, "https://www.example.at/goulash", CATEGORIES, 4)


def test_microdata_page_with_cart_widget_data():
    html = (FIXTURES / "microdata_happycart.html").read_text("utf-8")
    assert importer.extract_recipe_node(html) is None  # no JSON-LD on the page
    draft, image = _microdata(html)
    assert draft["name"] == "Test Goulash"  # not the author, breadcrumb or comment name
    assert draft["description"] == "A hearty stew – slow cooked."  # from the widget data
    assert draft["servings"] == 4
    assert (draft["prep_minutes"], draft["cook_minutes"]) == (90, None)
    assert draft["new_categories"] == ["Hauptspeise"]
    assert draft["category_ids"] == ["c-bake"]  # keyword "Baking"
    rows = [
        (i["group_name"], i["quantity"], i["unit"], i["name"], i["note"])
        for i in draft["ingredients"]
    ]
    assert rows == [
        (None, 500, "g", "Beef", "lean"),
        (None, 2, "", "Onions", ""),
        ("For the sauce", 1, "EL", "Paprika powder", "sweet"),
        ("For the sauce", 200, "g", "Sour cream", ""),
        ("For the sauce", None, "", "Salt", ""),
    ]
    assert [(s["section"], s["text"]) for s in draft["steps"]] == [
        (None, "Cut the onions & the meat."),
        (None, "Brown the meat well."),  # bold inside a step is no heading
        ("Sauce", "Stir in the paprika."),  # a bold-only step starts a section
        ("Sauce", "Add the sour cream."),
    ]
    # original photo of the widget first, then the page's (cropped) microdata image
    assert image == "https://img.example.org/original/goulash.jpg"
    assert importer.image_candidates(importer.extract_node(html)) == [
        "https://img.example.org/original/goulash.jpg",
        "https://img.example.org/goulash.jpg?w=960&h=428",
    ]


def test_microdata_page_without_cart_widget_data():
    html = (FIXTURES / "microdata_happycart.html").read_text("utf-8")
    draft, image = _microdata(html.replace('id="happycart-data"', 'id="other-data"'))
    assert draft["name"] == "Test Goulash" and draft["servings"] == 4
    assert draft["description"] == ""  # it only repeated the first step
    assert [(i["group_name"], i["name"], i["note"]) for i in draft["ingredients"]] == [
        (None, "Beef", ""),
        (None, "Onions", ""),
        (None, "Paprika powder", ""),
        (None, "Sour cream", ""),
        (None, "Salt", ""),
    ]
    assert image == "https://img.example.org/goulash.jpg?w=960&h=428"


def test_cart_widget_list_that_differs_from_microdata_is_ignored():
    html = (FIXTURES / "microdata_happycart.html").read_text("utf-8")
    draft, _ = _microdata(html.replace('"name":"Salt"', '"name":"Pepper"'))
    assert {i["group_name"] for i in draft["ingredients"]} == {None}
    assert draft["ingredients"][0]["note"] == ""
    assert draft["description"] == "A hearty stew – slow cooked."  # the rest is still used


def test_generic_microdata_variants():
    html = """<div itemscope itemtype="http://schema.org/Recipe">
      <span itemprop="name">Plain Soup</span>
      <img itemprop="image" src="data:image/gif;base64,R0lGOD" data-src="/img/soup.jpg">
      <span itemprop="recipeYield" content="3">3 bowls</span>
      <time itemprop="cookTime" datetime="PT20M">20 min</time>
      <ul><li itemprop="recipeIngredient">1 l water<li itemprop="recipeIngredient">Salt</ul>
      <div itemprop="recipeInstructions"><p>Boil the water.<p>Add salt.<script>var x = 1;</script></div>
    </div>"""
    draft, image = _microdata(html)
    assert draft["name"] == "Plain Soup" and draft["servings"] == 3
    assert draft["cook_minutes"] == 20
    assert [(i["quantity"], i["unit"], i["name"]) for i in draft["ingredients"]] == [
        (1, "l", "water"),
        (None, "", "Salt"),
    ]
    assert [s["text"] for s in draft["steps"]] == ["Boil the water.", "Add salt."]
    assert image == "/img/soup.jpg"  # lazy-loading placeholder skipped

    bold = """<div itemscope itemtype="https://schema.org/Recipe"><h1 itemprop="name">Bold</h1>
      <li itemprop="recipeInstructions" itemscope itemtype="https://schema.org/HowToStep"><b itemprop="text">Mix.</b></li>
      <li itemprop="recipeInstructions" itemscope itemtype="https://schema.org/HowToStep"><b itemprop="text">Bake.</b></li>
    </div>"""
    draft, _ = _microdata(bold)
    assert [(s["section"], s["text"]) for s in draft["steps"]] == [(None, "Mix."), (None, "Bake.")]
    assert importer.extract_microdata_node("<p itemprop='name'>no item</p>") is None


async def test_import_microdata_page_via_websocket(
    hass, setup_integration, make_client, aioclient_mock, public_hosts
):
    aioclient_mock.get(
        "https://www.example.at/goulash",
        content=(FIXTURES / "microdata_happycart.html").read_bytes(),
        headers={"Content-Type": "text/html; charset=utf-8"},
    )
    aioclient_mock.get("https://img.example.org/original/goulash.jpg", status=404)
    aioclient_mock.get(
        "https://img.example.org/goulash.jpg?w=960&h=428",
        content=jpeg_bytes(),
        headers={"Content-Type": "image/jpeg"},
    )
    client, _ = await make_client("alice")
    resp = await call(client, "dishwish/recipes/import_url", url="https://www.example.at/goulash")
    assert resp["success"], resp
    assert resp["result"]["name"] == "Test Goulash"
    assert resp["result"]["source_name"] == "example.at"
    assert len(resp["result"]["image_ids"]) == 1  # second candidate after the 404
