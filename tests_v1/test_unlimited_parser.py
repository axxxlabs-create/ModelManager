"""Per-page crawl discovery keeps existing controls outside unlimited crawls."""
import json

from bs4 import BeautifulSoup
import pytest

from modelmanager.connectors import MAX_ITEMS, MAX_MEDIA_HINTS, _extract_page


ORIGIN = "https://gallery.example.org"
PAGE = ORIGIN + "/index"


def test_many_unique_links_and_media_keep_order_without_leaking_indexes():
    html = "".join(
        f'<a href="/post/{i}">Post</a><img src="/photo/{i}.jpg">'
        f'<a href="/post/{i}#top">same page</a><img src="/photo/{i}.jpg">'
        for i in range(1105)
    )
    bounded = _extract_page(html, PAGE)
    # Ordinary discovery examines the first 300 img tags, which are pairs here.
    assert len(bounded["links"]) == 200 and len(bounded["media"]) == 150
    page = _extract_page(html, PAGE, unlimited=True)
    assert page.keys() == bounded.keys()
    assert page["links"] == [f"{ORIGIN}/post/{i}" for i in range(1105)]
    assert [m["url"] for m in page["media"]] == [f"{ORIGIN}/photo/{i}.jpg" for i in range(1105)]
    assert all(item["source_url"] == PAGE for item in page["media"])
    assert json.loads(json.dumps(page)) == page


def test_large_alternate_media_sets_and_repeated_previews_survive():
    sizes = ",".join(f"/size/{i}.jpg {i + 1}w" for i in range(510))
    variants = "".join(f'<source src="/clip/{i}.mp4">' for i in range(207))
    videos = "".join(f'<video src="/video/{i}.webm"></video>' for i in range(105))
    html = ('<meta property="og:image" content="/first.jpg">'
            '<meta property="og:image" content="/second.jpg">'
            f'<img srcset="{sizes}"><video>{variants}</video>{videos}'
            '<img src="/first.jpg" data-model-name="Synthetic Label">'
            '<a href="/trailer.mp4">Trailer</a>')
    assert len(_extract_page(html, PAGE)["media"]) == MAX_ITEMS
    page = _extract_page(BeautifulSoup(html, "html.parser"), PAGE, unlimited=True)
    assert len(page["media"]) == 2 + 510 + 207 + 105 + 1
    assert page["media"][0]["name_hints"][0]["name"] == "Synthetic Label"
    assert page["media"][1]["url"].endswith("/second.jpg")
    assert [m["url"] for m in page["media"][2:512]] == [f"{ORIGIN}/size/{i}.jpg" for i in range(510)]
    assert all(m["kind"] == "video" for m in page["media"][512:])
    assert page["media"][-1]["url"].endswith("/trailer.mp4")


def test_unclosed_media_tags_keep_sources_and_labels_with_their_nearest_owner():
    html = "".join(f'<video title="Clip {i}"><source src="/{i}.mp4">' for i in range(610))
    html += "".join(f'<a href="/{i}.jpg"><span>Photo {i}</span>' for i in range(610))
    page = _extract_page(html, PAGE, unlimited=True)
    assert [item["title"] for item in page["media"]] == [
        f"{kind} {i}" for kind in ("Clip", "Photo") for i in range(610)]


def test_responsive_images_do_not_share_records_or_other_tags_labels():
    html = ('<img src="/first.jpg" data-model-name="First Label">'
            '<img src="/first.jpg" srcset="/second.jpg 2x, /third.jpg 3x" data-model-name="Local Label">'
            '<img src="/second.jpg" data-model-name="Extra Label">')
    page = _extract_page(html, PAGE, unlimited=True)
    assert [[h["name"] for h in item["name_hints"]] for item in page["media"]] == [
        ["First Label", "Local Label"], ["Local Label", "Extra Label"], ["Local Label"]]


def test_json_ld_array_and_property_counts_are_unlimited_but_read_depth_and_size_still_apply():
    def schema(value):
        return f'<script type="application/ld+json">{json.dumps(value)}</script>'

    tail = {f"f{i}": i for i in range(110)}
    tail["image"] = [f"/album/{i}.jpg" for i in range(180)]
    html = schema({"@graph": [{"image": f"/p/{i}.jpg"} for i in range(118)] + [tail]})
    html += "".join(schema({"contentUrl": f"/film/{i}.mp4"}) for i in range(34))
    deep = {"image": "/too-deep.jpg"}
    for _ in range(16):
        deep = {"nested": deep}
    html += schema(deep) + schema({"image": "/oversized.jpg", "text": "x" * 200001})
    bounded = _extract_page(html, PAGE)
    assert len(bounded["media"]) == 100 + 29
    page = _extract_page(html, PAGE, unlimited=True)
    assert len(page["media"]) == 118 + 180 + 34
    assert page["media"][-1]["url"].endswith("/film/33.mp4")
    assert not any(x["url"].endswith(("too-deep.jpg", "oversized.jpg")) for x in page["media"])


@pytest.mark.parametrize("unlimited", [False, True])
def test_preserves_scoped_hints_public_url_checks_and_existing_output(unlimited):
    html = ('<img src="http://127.0.0.1/unavailable.jpg">'
            '<img src="https://user:pass@example.org/private.jpg">'
            '<a href="/secret?api_key=secret">Bad</a><a href="/ok">Good</a>'
            '<img src="/photo.jpg" alt="Sample">'
            '<a href="/photo.jpg">Duplicate</a><img src="/other.jpg">')
    html += "".join(f'<img src="/photo.jpg" data-model-name="Test {i}">' for i in range(20))
    page = _extract_page(html, PAGE, unlimited=unlimited)
    assert page == _extract_page(html, PAGE)
    assert page["links"] == [ORIGIN + "/ok"]
    first, second = page["media"]
    assert first["title"] == "Sample" and len(first["name_hints"]) == MAX_MEDIA_HINTS
    assert not second["name_hints"]
