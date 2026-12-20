"""Fictional profile fragments. No provider accounts, browsing or requests."""
import json

import pytest

from modelmanager.profile_fields import parse_profile, parse_profile_text


def schema(data):
    return '<script type="application/ld+json">' + json.dumps(data).replace("<", r"\u003c") + "</script>"


def test_babepedia_labeled_list_and_metric_preference():
    result = parse_profile("babepedia", """
        <nav><h1>Browse</h1><p>Height: 195 cm</p></nav>
        <h1>Studio Example</h1>
        <ul id="profildetails">
          <li><strong>Height:</strong> 5' 6" (or 168 cm)</li>
          <li><strong>Weight:</strong> 120 lbs (54 kg)</li>
          <li><strong>Measurements:</strong> 84-66-90 cm</li>
          <li><strong>Hair color:</strong> <a href="#">Brown</a></li>
          <li><strong>Eye colour:</strong> Blue</li>
          <li><strong>Birth name:</strong> Do Not Include</li>
        </ul>
        <div id="biography">Photo &amp; design <em>studio</em>.</div>
        <aside><p>Likes: 1000</p></aside>
        """)
    assert result == {
        "name": "Studio Example", "height_cm": "168", "weight_kg": "54",
        "measurements": "84-66-90 cm", "appearance": "Hair: Brown · Eyes: Blue",
        "bio": "Photo & design studio.",
    }


def test_freeones_structured_fields_and_profile_metadata():
    markup = """
        <meta property="og:title" content="Studio Sample | FreeOnes">
        <meta property="og:description" content="Fictional studio.">
        <div data-test="link_span_height">1.72 m</div>
        <span data-test="weight">130 lbs</span>
        <dl><dt>Body type:</dt><dd>Athletic</dd></dl>
        <div><strong>Measurements:</strong> 86-65-89 cm</div>
        <table><tr><th>Likes</th><td>Film cameras</td></tr>
        <tr><td>Dislikes:</td><td>Crowds</td></tr></table>
        <script>document.write("Likes: A password")</script>
        """
    assert parse_profile("freeones", markup) == {
        "name": "Studio Sample", "bio": "Fictional studio.", "height_cm": "172",
        "weight_kg": "59", "appearance": "Body type: Athletic", "likes": "Film cameras",
        "dislikes": "Crowds", "measurements": "86-65-89 cm",
    }


def test_onlyfans_public_profile_specific_fields():
    markup = """
        <meta property="og:title" content="Studio Sample (@studio.sample) | OnlyFans">
        <meta property="og:description" content="Portraits &amp; prints.">
        <p>Likes: Popular post</p>
        <script type="application/json">{"bio": "Do not copy", "password":"secret"}</script>
        """
    assert parse_profile("onlyfans", markup) == {"name": "Studio Sample", "bio": "Portraits & prints."}


@pytest.mark.parametrize("source", ["freeones", "onlyfans", "babepedia"])
def test_profilepage_uses_main_entity_and_excludes_authors(source):
    markup = schema({"@graph": [
        {"@type": "ProfilePage", "mainEntity": {
            "@type": ["Thing", "Person"], "name": "Studio Sample",
            "height": {"value": 172, "unitCode": "CMT"},
            "weight": {"value": "55", "unitText": "kg"},
            "description": "Text <b>only</b><script>tracking()</script>",
            "dateOfBirth": "ignored", "email": "private", "image": "ignored",
        }, "author": {"@type": "Person", "name": "Reporter", "height": "150 cm"}}
    ]})
    assert parse_profile(source, markup) == {
        "name": "Studio Sample", "bio": "Text only", "height_cm": "172", "weight_kg": "55",
    }


@pytest.mark.parametrize("markup", [
    "<h1>Access denied</h1><p>Bio: Denied</p>",
    "<title>Just a moment...</title><h1>Studio Sample</h1>",
    '<meta property="og:title" content="OnlyFans"><meta name="description" content="Join our site">',
    "<h1>Studio One</h1><h1>Studio Two</h1>",
    schema([{"@type": "Person", "name": "Studio One"}, {"@type": "Person", "name": "Studio Two"}]),
    schema({"@type": "Person", "name": "Studio One"}) + "<h1>Studio Two</h1>",
    schema({"@type": "Article", "author": {"@type": "Person", "name": "Reporter"}}),
    '<meta name="author" content="Reporter"><p>Bio: Someone</p>',
    '<script type="application/ld+json">not JSON</script><meta name="description" content="Welcome">',
])
def test_gates_byline_and_ambiguous_profiles_return_no_candidate(markup):
    assert parse_profile("freeones", markup) == {}


@pytest.mark.parametrize("field,raw,expected", [
    ("Height", "5′ 7″", {"height_cm": "170.2"}),
    ("Height", "66 inches", {"height_cm": "167.6"}),
    ("Height", "1,77 m", {"height_cm": "177"}),
    ("Height", "175", {}),
    ("Height", "175 cm (5' 1\")", {}),
    ("Height", "51–70 cm", {}),
    ("Height", "304 cm", {}),
    ("Weight", "52 kg", {"weight_kg": "52"}),
    ("Weight", "-50 kg", {}),
    ("Weight", "150 cm", {}),
    ("Weight", "13 lbs", {}),
    ("Weight", "N/A", {}),
    ("Likes", "1.2k", {}),
    ("Appearance", "🧩" * 251, {}),
    ("Bio", "https://example.org/?api_key=secret", {}),
])
def test_only_bounded_explicit_values(field, raw, expected):
    assert parse_profile_text("babepedia", f"{field}: {raw}") == expected


def test_pasted_text_bio_and_labelled_lines():
    assert parse_profile_text("onlyfans", "  Landscape prints\nfrom the coast. ") == {
        "bio": "Landscape prints from the coast."}
    assert parse_profile_text("freeones", "Name: Studio Demo\nHeight: 168 cm\n"
                              "Bio: Many projects.\nHair colour: Brown\nAge: 24\nStatus: Published") == {
        "name": "Studio Demo", "height_cm": "168", "bio": "Many projects.", "appearance": "Hair: Brown"}
    assert parse_profile_text("babepedia", "Studio Demo\nHeight: 168 cm") == {"height_cm": "168"}
    assert not parse_profile_text("onlyfans", "Name: A\nName: B\nBio: Shared")
    assert not parse_profile_text("other", "Bio: Some text")


FREEONES = """https://www.freeones.com/studio-example/bio
Links
Comments
Biography
Studio Example
2012
5 years in the business
2017
Personal Info
Name
Studio Example
Feature dancer
No
Career status
Retired
Aliases
Studio Demo, Studio Sample
Date of birth
04/18/1993
Appearance
Metric
Imperial
Hip
37 in
Weight
125 lbs
Hair Color
blonde
Eye color
hazel
Bra
32DDD
Tattoo
Yes
Tattoo locations
Back
Show more
: Tattoo locations
Bust
32 in
Waist
26 in
Height
5'5"
Shoe Size (US)
7.5
Piercings
Yes
Piercing locations
Tongue
Biography
Biography
N/A
Current overall rank of Studio Example
Comments (67)
Likes: Other comment
Name: Another Person"""


BABEPEDIA = """Videos
Links
Studio Example
Also known as: Example Studio - Studio One More info on her aliases
Official website
OnlyFans account
8.79/10
Studio Example Biography
Personal
Age: 31 years old
Birthplace: Philadelphia, Pennsylvania, United States (#1106)
Body
Hair color: Red
Eye color: Green
Height: 5'5" (or 165 cm)
Weight: 121 lbs (or 55 kg)
Body type: Slim
Measurements: 38–26–37 in (B–W–H) · WHR 0.70
Bra/cup size: 32F show conversions (32" band + 6" F cup = 38" bust)
Tattoos: Back.
Piercings: Tongue.
Performances
Other details
Extra
Instagram follower count: 20k (as of September 2026)
About Studio Example
Studio Example makes prints.
The studio also designs books.
ZISHY biography:
A third party biography
Studio Example Photos (Uploaded By Our Users)
Studio Example Links
User comments
Dislikes: A comment
https://www.babepedia.com/babe/Studio_Example"""


@pytest.mark.parametrize("provider,source,details,alias", [
    ("freeones", FREEONES, {
        "name": "Studio Example", "height_cm": "165.1", "weight_kg": "56.7",
        "measurements": "32-26-37 in",
        "appearance": "Hair: blonde · Eyes: hazel · Bra: 32DDD · Tattoos: Back · Piercings: Tongue",
    }, "Aliases"),
    ("babepedia", BABEPEDIA, {
        "name": "Studio Example", "height_cm": "165", "weight_kg": "55",
        "measurements": "38–26–37 in",
        "appearance": "Hair: Red · Eyes: Green · Body type: Slim · Bra: 32F · Tattoos: Back. · Piercings: Tongue.",
        "bio": "Studio Example makes prints. The studio also designs books.",
    }, "Also known as"),
])
def test_full_pages_text_and_html(provider, source, details, alias):
    from modelmanager.profile_fields import profile_lines, html_profile_lines

    html = "<main>" + "".join(f"<div>{line}</div>" for line in source.splitlines()) + "</main>"
    text_lines, html_lines = [], []
    assert parse_profile_text(provider, source, extra_lines=text_lines) == details
    assert parse_profile(provider, html, extra_lines=html_lines) == details
    assert text_lines == html_lines == profile_lines(provider, source) == html_profile_lines(provider, html)
    assert any(line.startswith(alias) for line in html_lines)
    assert all("https://" not in line and "comment" not in line.casefold() for line in text_lines)


def test_mixed_measurement_units_remain_separate():
    assert parse_profile_text("freeones", "Bust: 30 in\nWaist: 63 cm\nHip: 35 in") == {}


def test_sibling_spans_and_comment_sections():
    markup = """
        <main>
          <h1>Studio Demo</h1>
          <div><span>Name</span><span>Studio Demo</span></div>
          <div><span>Career status</span><span>Active</span></div>
          <div><span>Height</span><b>171 cm</b></div>
          <p><strong>Weight</strong>: 55 kg</p>
          <h2>Performances</h2>
          <p>Likes: unrelated activity</p>
          <h2>Extra</h2>
          <h2>About Studio Demo</h2>
          <p>Original studio bio.</p>
          <div class="comments"><p>Height: 180 cm</p><p>Bio: A comment</p></div>
        </main>"""
    lines = []
    assert parse_profile("babepedia", markup, extra_lines=lines) == {
        "name": "Studio Demo", "height_cm": "171", "weight_kg": "55", "bio": "Original studio bio."}
    assert "Career status : Active" in lines


def test_source_headings_and_plain_creator_bios():
    assert parse_profile_text("onlyfans", "My work: portraits and prints.") == {
        "bio": "My work: portraits and prints."}
    assert parse_profile_text("babepedia", "Name: Studio Sample\nBio: I take photos") == {
        "name": "Studio Sample", "bio": "I take photos"}
    assert parse_profile("freeones", """
        <meta property="og:title" content="Studio Sample Career and Other Facts | FreeOnes">
        <div>Personal Info</div><div>Name</div><div>Studio Sample</div><div>Weight: 61kg</div>""") == {
        "name": "Studio Sample", "weight_kg": "61"}
