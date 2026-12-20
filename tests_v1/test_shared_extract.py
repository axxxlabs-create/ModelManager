"""Offline, fictional shared-page fixtures."""
import json

from bs4 import BeautifulSoup
import pytest

from modelmanager.shared_extract import extract_profile, render_preview

URL = "https://studio.example.org/model/fox/"


def schema(data):
    return '<script type="application/ld+json">' + json.dumps(data) + '</script>'


def test_main_person_graph_excludes_credits_and_keeps_extra_properties():
    html = """<title>Photography | Studio</title><link rel="canonical" href="/bio/Fox">
              <meta property="og:image" content="/fallback.jpg"><h1>A. Fox</h1>"""
    html += schema({"@graph": [
        {"@type": "ProfilePage", "mainEntity": {"@id": "#subject"}},
        {"@id": "#byline", "@type": "Person", "name": "Other", "height": "155 cm"},
        {"@id": "#subject", "@type": ["Thing", "Person"], "name": "A. Fox",
         "description": "Editorial <b>work</b>.", "alternateName": ["Fox", "Studio Fox"],
         "image": {"@type": "ImageObject", "contentUrl": "https://cdn.example.org/photo.jpg"},
         "sameAs": ["https://social.example.org/Fox", "/links", "javascript:alert(1)"],
         "height": {"value": 175, "unitCode": "CMT"}, "weight": "121 lbs",
         "birthPlace": {"@type": "Place", "name": "Fictional City"},
         "additionalProperty": [{"name": "Favorite camera", "value": "Compact"}],
         "interactionStatistic": {"interactionType": "https://schema.org/FollowAction", "userInteractionCount": 340},
         "author": {"@type": "Person", "name": "Not the subject"}, "email": "excluded@example.org"}]})
    result = extract_profile(html, URL, "Fox")
    assert result["fields"] == {"display_name": "A. Fox", "height_cm": "175",
                                "weight_kg": "54.9", "bio": "Editorial work."}
    assert result["facts"]["Birthplace"] == "Fictional City"
    assert result["facts"]["Aliases"] == "Fox, Studio Fox"
    assert result["facts"]["Favorite camera"] == "Compact"
    assert result["facts"]["FollowAction"] == "340"
    assert "email" not in result["facts"]
    assert result["canonical"] == "https://studio.example.org/bio/Fox"
    assert result["links"] == ["https://social.example.org/Fox", "https://studio.example.org/links"]
    assert result["images"] == ["https://cdn.example.org/photo.jpg", "https://studio.example.org/fallback.jpg"]
    assert result["title"] == "Photography | Studio"
    assert "byline" not in json.dumps(result)


def test_dom_details_and_unknown_labels_separate_conflicts_and_counts():
    result = extract_profile("""
        <nav><h1>Browse</h1><a href="/other">Other</a></nav>
        <main><h1>A. Fox</h1>
        <div class="bio">Portraits &amp; <em>prints</em>.</div>
        <dl><dt>Country</dt><dd>Canada</dd><dt>Hair color:</dt><dd>Brown</dd></dl>
        <table><tr><th>Height (cm)</th><td>168</td></tr>
        <tr><th>Weight</th><td>54 kg</td></tr><tr><th>Weight</th><td>57 kg</td></tr></table>
        <div><span class="fact-label">Favorite lens</span><span>70 mm</span></div>
        <ul><li><strong>Measurements:</strong> 84-66-90 cm</li><li>Likes: Film</li></ul>
        <div><span>Dislikes</span><span>Crowds</span></div>
        <div><span data-test="link_span_eyecolor">Hazel</span></div>
        <div class="related-profiles"><h1>Elsewhere</h1><img src="outside.png"></div>
        <div class="comments"><p>Likes: Commentary</p></div>
        <p hidden>private</p><p style="display: none">hidden</p>
        <em aria-hidden="true">2022</em>
        <div itemprop="author"><span itemprop="name">Byline</span></div>
        </main>""", URL)
    assert result["fields"] == {"display_name": "A. Fox", "height_cm": "168", "weight_kg": "54",
                                "measurements": "84-66-90 cm", "bio": "Portraits & prints.",
                                "likes": "Film", "dislikes": "Crowds", "appearance": "Hair: Brown · Eyes: Hazel"}
    assert result["facts"]["Country"] == "Canada"
    assert result["facts"]["Weight (2)"] == "57 kg"
    assert result["facts"]["Favorite lens"] == "70 mm"
    assert "Portraits" in result["text"]
    for excluded in ("Commentary", "Byline", "Elsewhere", "private", "hidden", "2022", "outside", "/other"):
        assert excluded not in json.dumps(result)


def test_provider_profile_fields_and_mixed_units():
    html = """<main><h1>Studio Fox</h1><h2>Personal Info</h2><span>Aliases</span><span>Fox</span>
        <div>Hip</div><div>37 in</div><div>Bust</div><div>32 in</div><div>Waist</div><div>26 in</div>
        <div>Height</div><div>5'5"</div><div>Weight</div><div>125 lbs</div>
        <h2>Comments</h2><div>Weight: 91 kg</div></main>"""
    data = extract_profile(html, "https://www.freeones.com/studio-fox/bio/")
    assert data["fields"] == {"display_name": "Studio Fox", "measurements": "32-26-37 in",
                              "height_cm": "165.1", "weight_kg": "56.7"}
    assert data["facts"]["Aliases"] == "Fox"
    assert "91 kg" not in str(data)


def test_durable_relative_urls_and_og_fallbacks_without_requests(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("extractors must work offline")
    monkeypatch.setattr("socket.getaddrinfo", blocked)
    data = extract_profile("""
        <meta property="og:title" content="Fox (@fox) | Studio">
        <meta name="twitter:description" content="Portrait artist">
        <meta property="og:url" content="https://studio.example.org/fox">
        <link rel="me" href="//social.example.org/fox">
        <main><a href="next">Social</a><a href="next">Social</a>
        <a href="mailto:name@example.org">Contact</a><a href="https://user:p@foo.example.org/">Private</a>
        <a href="http://127.0.0.1/">Local</a><a href="#bio">Bio</a>
        <a href="/go?access_token=secret">Token</a>
        <img src="avatar.jpg" srcset="small.jpg 250w, large.jpg 500w"><img data-src="/other.jpg">
        <img src="https://cdn.example.org/profile?signature=secret"><img src="data:image/png;base64,NQ==">
        </main>""", URL)
    assert data["fields"] == {"display_name": "Fox", "bio": "Portrait artist"}
    assert data["links"] == ["https://social.example.org/fox", URL + "next"]
    assert data["images"] == [URL + "large.jpg", "https://studio.example.org/other.jpg"]
    assert data["canonical"] == "https://studio.example.org/fox"


@pytest.mark.parametrize("body", [
    "<title>Just a moment...</title><p>Bio: Site</p>",
    "<h1>Access denied</h1>",
    "<meta property='og:title' content='Login required'>",
    "<h1>One</h1><h1>Two</h1>",
    schema([{"@type": "Person", "name": "One"}, {"@type": "Person", "name": "Two"}]),
    schema({"@type": "Person", "name": "One"}) + "<h1>Two</h1>",
    "<" * 50001,
])
def test_no_model_suggestions_for_ambiguous_or_inaccessible_pages(body):
    data = extract_profile(body, URL, "Fox")
    assert not data["fields"]
    assert data["warning"]


def test_missing_units_unknown_labels_and_bounded_hints():
    html = "<script type='application/ld+json'>{</script><p>Height: 172</p><p>Likes: 12.5k</p>"
    data = extract_profile(html, URL, "A Fox")
    assert data["fields"] == {"display_name": "A Fox"}
    assert data["facts"] == {"Height": "172", "Likes": "12.5k"}
    assert not extract_profile("<div></div>", URL, "A Fox")["fields"]
    assert not extract_profile("<div>Empty</div>", URL, "X" * 2000)["fields"]


def test_preview_reconstructs_inert_markup_with_no_attributes_or_live_urls():
    html = """<!doctype html><html><head><base href="//remote.example.org">
        <meta http-equiv="refresh" content="1;url=//remote.example.org"></head>
        <body class=x><h1 id="evil" onclick="steal()">Fox &amp; Co.</h1>
        <p style="background:url(//tracker)">Bio <strong>text</strong></p>
        <a href="javascript:alert(1)">label</a><img src="//tracker" alt="&lt;script&gt;">
        <table><tr><td id="x">Value</td></tr></table><ul><li>Fact</li></ul>
        <script>steal()</script><noscript><img src=x></noscript><style>url(//tracker)</style>
        <iframe srcdoc="<script>execute()</script>"></iframe>
        <svg><foreignObject><p>unsafe</p></foreignObject></svg><form><button>Go</button></form>
        <template><img onerror=steal()></template><!-- unsafe --></body></html>"""
    result = render_preview(html)
    parsed = BeautifulSoup(result, "html.parser")
    assert {t.name for t in parsed.find_all(True)} == {"h1", "p", "strong", "table", "tr", "td", "ul", "li"}
    assert all(not t.attrs for t in parsed.find_all(True))
    assert parsed.h1.get_text() == "Fox & Co."
    assert parsed.strong.get_text() == "text"
    assert "label" in result and "&lt;script&gt;" in result
    for excluded in ("tracker", "steal", "unsafe", "execute", "remote"):
        assert excluded not in result


def test_bounded_preview_and_extraction_work_for_deep_or_oversized_pages():
    deep = "<div>" * 1250 + "<img onerror=fire()>" + "</div>" * 1250
    assert "shortened" in render_preview(deep)
    assert not extract_profile(deep, URL)["fields"]
    big = "<p>" + "a" * 600000 + "</p>"
    assert len(render_preview(big)) < 530000
    assert len(extract_profile(big, URL)["text"]) <= 50000
    assert "Preview unavailable" in render_preview("<" * 53000)


def test_scoped_sibling_sections_and_metadata_preserve_the_subject():
    html = """
        <head><meta property="profile:username" content="@fox">
          <meta property="profile:gender" content="Female"></head>
        <main>
          <h1>A. Fox</h1><p>I make studio portraits in the city.</p>
          <div>Shoe size (US)</div><div>9</div>
          <li><strong>Favorite paint</strong>Watercolor</li>
          <h2>Comments</h2>
          <table><tr><td>Height</td><td>144 cm</td></tr></table>
          <img src="someone-else.jpg"><a href="/other">Other profile</a>
          <h2>Profiles</h2>
          <a href="/fox">Portfolio</a><a href="/ref?csrf=abc">Invalid</a>
        </main>""" + '<aside>' + schema({"@type": "Person", "name": "Commenter"}) + '</aside>'
    result = extract_profile(html, URL)
    assert result["fields"] == {"display_name": "A. Fox", "bio": "I make studio portraits in the city."}
    assert result["facts"]["Shoe size (US)"] == "9"
    assert result["facts"]["Favorite paint"] == "Watercolor"
    assert result["facts"]["Username"] == "@fox"
    assert result["facts"]["Gender"] == "Female"
    assert result["links"] == ["https://studio.example.org/fox"]
    assert not result["images"]
    assert "144" not in str(result)


def test_microdata_without_classes_and_without_explicit_units():
    html = """<div itemscope itemtype="https://schema.org/Person">
        <span itemprop="name">A Fox</span>
        <meta itemprop="height" content="173 cm">
        <span itemprop="weight">59</span>
        <span itemprop="birthPlace">Studio City</span>
        <a itemprop="sameAs" href="//social.example.org/fox">Social</a>
        </div>"""
    result = extract_profile(html, URL)
    assert result["fields"] == {"display_name": "A Fox", "height_cm": "173"}
    assert result["facts"]["Weight"] == "59"
    assert result["facts"]["Birthplace"] == "Studio City"
    assert result["links"] == ["https://social.example.org/fox"]
