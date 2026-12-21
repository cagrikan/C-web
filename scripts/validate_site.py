#!/usr/bin/env python3
"""Validate the static site using only Python's standard library."""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from build_collection import image_dimensions

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://cagricakir.com.tr"
COLLECTION_DATA = json.loads((ROOT / "data" / "collection-inventory.json").read_text(encoding="utf-8"))
PUBLIC_COLLECTION_ITEMS = [item for item in COLLECTION_DATA["items"] if item.get("show_as_separate_card", True)]
OFFER_STATUSES = {"sale-owner-working", "sale-unverified-working", "open-to-offers"}

EXPECTED_PAGES = {
    "index.html": f"{BASE_URL}/",
    "index_en.html": f"{BASE_URL}/index_en.html",
    "gizlilik.html": f"{BASE_URL}/gizlilik.html",
    "privacy.html": f"{BASE_URL}/privacy.html",
    "fractional-cto-danismanligi.html": f"{BASE_URL}/fractional-cto-danismanligi.html",
    "fractional-cto-advisory.html": f"{BASE_URL}/fractional-cto-advisory.html",
    "yonetici-teknoloji-danismanligi.html": f"{BASE_URL}/yonetici-teknoloji-danismanligi.html",
    "executive-technology-advisor.html": f"{BASE_URL}/executive-technology-advisor.html",
    "yapay-zeka-gorunurlugu-ve-yonetisimi.html": f"{BASE_URL}/yapay-zeka-gorunurlugu-ve-yonetisimi.html",
    "ai-visibility-and-governance.html": f"{BASE_URL}/ai-visibility-and-governance.html",
    "dijital-donusum-ofisi.html": f"{BASE_URL}/dijital-donusum-ofisi.html",
    "digital-transformation-office.html": f"{BASE_URL}/digital-transformation-office.html",
    "dijital-donusum-danismani-nedir.html": f"{BASE_URL}/dijital-donusum-danismani-nedir.html",
    "digital-transformation-consultant.html": f"{BASE_URL}/digital-transformation-consultant.html",
    "geo-yapay-zeka-gorunurlugu-nedir.html": f"{BASE_URL}/geo-yapay-zeka-gorunurlugu-nedir.html",
    "geo-ai-visibility-guide.html": f"{BASE_URL}/geo-ai-visibility-guide.html",
    "koleksiyon.html": f"{BASE_URL}/koleksiyon.html",
    "collection.html": f"{BASE_URL}/collection.html",
}
for _item in PUBLIC_COLLECTION_ITEMS:
    EXPECTED_PAGES[_item["slug_tr"]] = f"{BASE_URL}/{_item['slug_tr']}"
    EXPECTED_PAGES[_item["slug_en"]] = f"{BASE_URL}/{_item['slug_en']}"

LANGUAGE_PAIRS = [
    ("index.html", "index_en.html"),
    ("gizlilik.html", "privacy.html"),
    ("fractional-cto-danismanligi.html", "fractional-cto-advisory.html"),
    ("yonetici-teknoloji-danismanligi.html", "executive-technology-advisor.html"),
    ("yapay-zeka-gorunurlugu-ve-yonetisimi.html", "ai-visibility-and-governance.html"),
    ("dijital-donusum-ofisi.html", "digital-transformation-office.html"),
    ("dijital-donusum-danismani-nedir.html", "digital-transformation-consultant.html"),
    ("geo-yapay-zeka-gorunurlugu-nedir.html", "geo-ai-visibility-guide.html"),
    ("koleksiyon.html", "collection.html"),
]
LANGUAGE_PAIRS.extend((_item["slug_tr"], _item["slug_en"]) for _item in PUBLIC_COLLECTION_ITEMS)

ENGLISH_FILES = {
    "index_en.html",
    "privacy.html",
    "fractional-cto-advisory.html",
    "executive-technology-advisor.html",
    "ai-visibility-and-governance.html",
    "digital-transformation-office.html",
    "digital-transformation-consultant.html",
    "geo-ai-visibility-guide.html",
    "collection.html",
}
ENGLISH_FILES.update(_item["slug_en"] for _item in PUBLIC_COLLECTION_ITEMS)

PUBLISHED_COLLECTION_FILES = {
    filename
    for item in PUBLIC_COLLECTION_ITEMS
    for filename in (item["slug_tr"], item["slug_en"])
}
OFFER_COLLECTION_FILES = {
    filename
    for item in PUBLIC_COLLECTION_ITEMS
    if item["status"] in OFFER_STATUSES
    for filename in (item["slug_tr"], item["slug_en"])
}
PUBLISHED_COLLECTION_URLS = {f"{BASE_URL}/{filename}" for filename in PUBLISHED_COLLECTION_FILES}
PUBLISHED_GALLERY_URLS = {f"{BASE_URL}/koleksiyon.html", f"{BASE_URL}/collection.html"}
PUBLISHED_COLLECTION_IMAGES = {
    image
    for item in PUBLIC_COLLECTION_ITEMS
    for image in [*item.get("images", []), *item.get("reference_photos", [])]
}

FAQ_SECTION_MARKERS = (
    "sıkça sorulan sorular",
    "sikca sorulan sorular",
    "frequently asked questions",
    "faq",
)


@dataclass
class ParsedPage:
    path: Path
    lang: str | None = None
    title: str = ""
    descriptions: list[str] = field(default_factory=list)
    canonicals: list[str] = field(default_factory=list)
    alternates: dict[str, str] = field(default_factory=dict)
    hrefs: list[str] = field(default_factory=list)
    srcs: list[str] = field(default_factory=list)
    images: list[dict[str, str | None]] = field(default_factory=list)
    ids: list[str] = field(default_factory=list)
    json_ld: list[Any] = field(default_factory=list)
    visible_text: str = ""


class StaticPageParser(HTMLParser):
    def __init__(self, path: Path) -> None:
        super().__init__(convert_charrefs=True)
        self.page = ParsedPage(path=path)
        self._in_title = False
        self._in_json_ld = False
        self._json_buffer: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {key.lower(): value for key, value in attrs}
        tag = tag.lower()

        if tag == "html":
            self.page.lang = data.get("lang")
        elif tag == "title":
            self._in_title = True
        elif tag == "meta" and (data.get("name") or "").lower() == "description":
            if data.get("content"):
                self.page.descriptions.append(data["content"] or "")
        elif tag == "link":
            rel = (data.get("rel") or "").lower().split()
            href = data.get("href")
            if href:
                self.page.hrefs.append(href)
            if "canonical" in rel and href:
                self.page.canonicals.append(href)
            if "alternate" in rel and href and data.get("hreflang"):
                self.page.alternates[data["hreflang"] or ""] = href
        elif tag == "script" and (data.get("type") or "").lower() == "application/ld+json":
            self._in_json_ld = True
            self._json_buffer = []
        elif tag in {"script", "style", "template", "noscript"}:
            self._hidden_depth += 1

        if data.get("href") and tag != "link":
            self.page.hrefs.append(data["href"] or "")
        if data.get("src"):
            self.page.srcs.append(data["src"] or "")
            if tag == "img":
                self.page.images.append(data)
        if data.get("id"):
            self.page.ids.append(data["id"] or "")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_json_ld:
            raw = "".join(self._json_buffer).strip()
            if raw:
                self.page.json_ld.append(json.loads(raw))
            self._in_json_ld = False
            self._json_buffer = []
        elif tag in {"script", "style", "template", "noscript"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.page.title += data
        if self._in_json_ld:
            self._json_buffer.append(data)
        elif not self._hidden_depth:
            clean = " ".join(data.split())
            if clean:
                self.page.visible_text += " " + clean


def flatten_json_ld(value: Any) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    if isinstance(value, dict):
        nodes.append(value)
        graph = value.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                nodes.extend(flatten_json_ld(item))
    elif isinstance(value, list):
        for item in value:
            nodes.extend(flatten_json_ld(item))
    return nodes


def parse_pages(errors: list[str]) -> dict[str, ParsedPage]:
    pages: dict[str, ParsedPage] = {}
    for filename in EXPECTED_PAGES:
        path = ROOT / filename
        if not path.exists():
            errors.append(f"Missing expected page: {filename}")
            continue
        try:
            parser = StaticPageParser(path)
            parser.feed(path.read_text(encoding="utf-8"))
            parser.close()
            pages[filename] = parser.page
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Could not parse {filename}: {exc}")
    return pages


def validate_faq_node(filename: str, page: ParsedPage, node: dict[str, Any], errors: list[str]) -> None:
    entities = node.get("mainEntity", [])
    if not isinstance(entities, list) or not entities:
        errors.append(f"{filename}: FAQPage mainEntity must be a non-empty list")
        return

    visible = " ".join(page.visible_text.lower().split())
    if not any(marker in visible for marker in FAQ_SECTION_MARKERS):
        errors.append(f"{filename}: FAQPage JSON-LD exists but no visible FAQ section was found")

    for index, entity in enumerate(entities, start=1):
        if not isinstance(entity, dict) or entity.get("@type") != "Question":
            errors.append(f"{filename}: FAQ item {index} must be a Question object")
            continue
        question = entity.get("name")
        answer = entity.get("acceptedAnswer")
        if not isinstance(question, str) or not question.strip():
            errors.append(f"{filename}: FAQ item {index} has no question text")
        if not isinstance(answer, dict) or answer.get("@type") != "Answer":
            errors.append(f"{filename}: FAQ item {index} has no valid acceptedAnswer")
            continue
        answer_text = answer.get("text")
        if not isinstance(answer_text, str) or not answer_text.strip():
            errors.append(f"{filename}: FAQ item {index} has no answer text")


def validate_page_basics(pages: dict[str, ParsedPage], errors: list[str]) -> None:
    for filename, page in pages.items():
        expected_lang = "en" if filename in ENGLISH_FILES else "tr"
        if not page.lang or not page.lang.lower().startswith(expected_lang):
            errors.append(f"{filename}: expected html lang starting with {expected_lang!r}, got {page.lang!r}")
        if not page.title.strip():
            errors.append(f"{filename}: missing title")
        if len(page.descriptions) != 1 or not page.descriptions[0].strip():
            errors.append(f"{filename}: expected exactly one non-empty meta description")
        if page.canonicals != [EXPECTED_PAGES[filename]]:
            errors.append(f"{filename}: canonical mismatch: {page.canonicals!r}")
        if len(page.ids) != len(set(page.ids)):
            errors.append(f"{filename}: duplicate HTML id values")
        if not page.json_ld:
            errors.append(f"{filename}: missing JSON-LD")
        if any(urllib.parse.urlsplit(href).path.endswith("llms.txt") for href in page.hrefs):
            errors.append(f"{filename}: llms.txt must not appear as a visible page link")

        for block in page.json_ld:
            for node in flatten_json_ld(block):
                if node.get("@type") == "FAQPage":
                    validate_faq_node(filename, page, node, errors)


def validate_language_pairs(pages: dict[str, ParsedPage], errors: list[str]) -> None:
    for tr_file, en_file in LANGUAGE_PAIRS:
        if tr_file not in pages or en_file not in pages:
            continue
        tr_url, en_url = EXPECTED_PAGES[tr_file], EXPECTED_PAGES[en_file]
        for filename, page in ((tr_file, pages[tr_file]), (en_file, pages[en_file])):
            if page.alternates.get("tr-TR") != tr_url:
                errors.append(f"{filename}: incorrect or missing tr-TR hreflang")
            if page.alternates.get("en") != en_url:
                errors.append(f"{filename}: incorrect or missing en hreflang")
            if "x-default" not in page.alternates:
                errors.append(f"{filename}: missing x-default hreflang")


def resolve_local_reference(source: str, reference: str) -> tuple[Path, str | None] | None:
    reference = reference.strip()
    if not reference or reference.startswith(("http://", "https://", "mailto:", "tel:", "data:", "javascript:")):
        return None
    parsed = urllib.parse.urlsplit(reference)
    path_part = urllib.parse.unquote(parsed.path)
    fragment = urllib.parse.unquote(parsed.fragment) or None
    if not path_part:
        target = ROOT / source
    elif path_part.startswith("/"):
        target = ROOT / path_part.lstrip("/")
    else:
        target = (ROOT / source).parent / path_part
    if path_part.endswith("/"):
        target = target / "index.html"
    return target.resolve(), fragment


def validate_internal_links(pages: dict[str, ParsedPage], errors: list[str]) -> None:
    by_path = {page.path.resolve(): page for page in pages.values()}
    for filename, page in pages.items():
        for reference in page.hrefs + page.srcs:
            resolved = resolve_local_reference(filename, reference)
            if resolved is None:
                continue
            target, fragment = resolved
            if not target.exists():
                errors.append(f"{filename}: broken local reference {reference!r}")
                continue
            if fragment and target.suffix.lower() == ".html":
                target_page = by_path.get(target)
                if target_page is not None and fragment not in target_page.ids:
                    errors.append(f"{filename}: missing fragment #{fragment} in {target.name}")


def validate_supporting_files(errors: list[str]) -> None:
    css = ROOT / "assets/site.css"
    if not css.exists():
        errors.append("Missing assets/site.css")
    else:
        text = css.read_text(encoding="utf-8")
        if text.count("{") != text.count("}"):
            errors.append("assets/site.css: unbalanced braces")

    try:
        sitemap_root = ET.parse(ROOT / "sitemap.xml").getroot()
        namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locations = {node.text for node in sitemap_root.findall("sm:url/sm:loc", namespace)}
        missing = sorted(set(EXPECTED_PAGES.values()) - locations)
        if missing:
            errors.append("sitemap.xml missing URLs: " + ", ".join(missing))
        collection_locations = {
            location
            for location in locations
            if location and re.match(rf"^{re.escape(BASE_URL)}/(?:koleksiyon|collection)(?:-|\.).+", location)
        }
        expected_collection_locations = PUBLISHED_GALLERY_URLS | PUBLISHED_COLLECTION_URLS
        if collection_locations != expected_collection_locations:
            errors.append("sitemap.xml collection URL set mismatch: " + ", ".join(sorted(collection_locations)))
    except (OSError, ET.ParseError) as exc:
        errors.append(f"sitemap.xml is invalid: {exc}")

    try:
        robots = (ROOT / "robots.txt").read_text(encoding="utf-8")
        if f"Sitemap: {BASE_URL}/sitemap.xml" not in robots:
            errors.append("robots.txt: sitemap declaration is missing or incorrect")
    except OSError as exc:
        errors.append(f"robots.txt could not be read: {exc}")

    try:
        llms = (ROOT / "llms.txt").read_text(encoding="utf-8")
        service_files = {
            "fractional-cto-danismanligi.html",
            "fractional-cto-advisory.html",
            "yonetici-teknoloji-danismanligi.html",
            "executive-technology-advisor.html",
            "yapay-zeka-gorunurlugu-ve-yonetisimi.html",
            "ai-visibility-and-governance.html",
            "dijital-donusum-ofisi.html",
            "digital-transformation-office.html",
        }
        for filename in sorted(service_files):
            url = EXPECTED_PAGES[filename]
            if url not in llms:
                errors.append(f"llms.txt missing service URL: {url}")
        for item in PUBLIC_COLLECTION_ITEMS:
            for filename in (item["slug_tr"], item["slug_en"]):
                url = EXPECTED_PAGES[filename]
                if url not in llms:
                    errors.append(f"llms.txt missing collection URL: {url}")
    except OSError as exc:
        errors.append(f"llms.txt could not be read: {exc}")


def validate_known_regressions(errors: list[str]) -> None:
    try:
        english_home = (ROOT / "index_en.html").read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"index_en.html could not be read: {exc}")
        return
    for bad_text in ("Contacte Geç", "Experiencei İncele", "Hakkımda", "Birlikte çalışalım"):
        if bad_text in english_home:
            errors.append(f"index_en.html contains mixed-language regression: {bad_text!r}")


def validate_analytics_consent(pages: dict[str, ParsedPage], errors: list[str]) -> None:
    try:
        script = (ROOT / "assets" / "site.js").read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"assets/site.js could not be read: {exc}")
        return

    required_markers = (
        "G-W92EZDY9L4",
        "cc_analytics_consent_v1",
        "analytics_storage: 'denied'",
        "ad_storage: 'denied'",
        "window.location.search !== ''",
        "window.location.hash !== ''",
        "send_page_view: false",
        "allow_google_signals: false",
        "allow_ad_personalization_signals: false",
        "page_referrer: ''",
        "googletagmanager.com/gtag/js",
        "localStorage.setItem",
    )
    for marker in required_markers:
        if marker not in script:
            errors.append(f"assets/site.js missing consent marker: {marker!r}")
    if "send_page_view: true" in script:
        errors.append("assets/site.js must not send an automatic full-URL page_view")

    for filename, page in pages.items():
        if "assets/site.js" not in page.srcs:
            errors.append(f"{filename}: shared consent script is missing")
        raw = page.path.read_text(encoding="utf-8")
        if "googletagmanager.com/gtag/js" in raw:
            errors.append(f"{filename}: Google Analytics must not load before shared consent")

    try:
        css = (ROOT / "assets" / "site.css").read_text(encoding="utf-8")
        if "fonts.googleapis.com" in css:
            errors.append("assets/site.css: Google Fonts must not load before consent")
    except OSError as exc:
        errors.append(f"assets/site.css could not be read: {exc}")


def validate_published_collection(pages: dict[str, ParsedPage], errors: list[str]) -> None:
    current_revox_url = "https://revox.com/de-de/products/revox-b77-mk-iii-stereo-tape-recorder-alice-cooper-limited-edition"
    irrelevant_pioneer_url = "https://pioneer.jp/en/info/profile/pdf/pioneer_corporate_guide_2021.pdf"
    gallery_expected = {
        "koleksiyon.html": {item["slug_tr"] for item in PUBLIC_COLLECTION_ITEMS},
        "collection.html": {item["slug_en"] for item in PUBLIC_COLLECTION_ITEMS},
    }
    expected_offer_count = sum(item["status"] in OFFER_STATUSES for item in PUBLIC_COLLECTION_ITEMS)
    for filename, expected_links in gallery_expected.items():
        page = pages.get(filename)
        if page is None:
            continue
        collection_links = {
            href.split("#", 1)[0]
            for href in page.hrefs
            if re.match(r"^(?:koleksiyon|collection)-.+\.html$", href.split("#", 1)[0])
        }
        if collection_links != expected_links:
            errors.append(f"{filename}: published collection links mismatch: {sorted(collection_links)!r}")
        gallery_images = [image for image in page.images if image.get("src") in PUBLISHED_COLLECTION_IMAGES]
        if len(gallery_images) != len(PUBLIC_COLLECTION_ITEMS):
            errors.append(f"{filename}: missing published gallery images")
        for index, image in enumerate(gallery_images):
            expected_loading = "eager" if index < 2 else "lazy"
            expected_decoding = "sync" if index < 2 else "async"
            if image.get("loading") != expected_loading or image.get("decoding") != expected_decoding:
                errors.append(f"{filename}: gallery image {index + 1} has incorrect loading policy")
        visible = " ".join(page.visible_text.lower().split())
        if "draft photograph" in visible or "taslak fotoğraf" in visible or "local preview" in visible:
            errors.append(f"{filename}: draft-only wording leaked into the public gallery")
        removed_gallery_copy = (
            "record discipline",
            "kayıt disiplini",
            "price, provenance, originality and performance are never implied",
            "fiyat, köken, özgünlük veya performans ima edilmez",
        )
        if any(text in visible for text in removed_gallery_copy):
            errors.append(f"{filename}: removed gallery warning copy is still visible")
        raw = page.path.read_text(encoding="utf-8")
        offer_card_count = len(
            re.findall(
                r'data-status="(?:sale-owner-working|sale-unverified-working|open-to-offers)"',
                raw,
            )
        )
        if offer_card_count != expected_offer_count:
            errors.append(
                f"{filename}: expected {expected_offer_count} offer cards, found {offer_card_count}"
            )
        if "for sale" in visible or "satılık" in visible:
            errors.append(f"{filename}: legacy sale wording is still visible")
        nodes = [node for value in page.json_ld for node in flatten_json_ld(value)]
        lists = [node for node in nodes if node.get("@type") == "CollectionPage"]
        if not lists or lists[0].get("mainEntity", {}).get("numberOfItems") != len(PUBLIC_COLLECTION_ITEMS):
            errors.append(
                f"{filename}: CollectionPage must expose exactly {len(PUBLIC_COLLECTION_ITEMS)} published items"
            )

    for filename in PUBLISHED_COLLECTION_FILES:
        page = pages.get(filename)
        if page is None:
            continue
        visible = " ".join(page.visible_text.lower().split())
        has_mailto = any(href.startswith("mailto:mail@cagricakir.com.tr?subject=") for href in page.hrefs)
        should_offer = filename in OFFER_COLLECTION_FILES
        if should_offer and not has_mailto:
            errors.append(f"{filename}: missing product-specific enquiry CTA")
        if not should_offer and has_mailto:
            errors.append(f"{filename}: display-only record must not expose an enquiry CTA")
        expected_cta = "send an offer" if filename.startswith("collection-") else "teklif gönder"
        if should_offer and expected_cta not in visible:
            errors.append(f"{filename}: missing offer CTA")
        if not should_offer and expected_cta in visible:
            errors.append(f"{filename}: display-only record exposes offer CTA copy")
        removed_detail_copy = (
            "record status",
            "identification basis",
            "photographic record",
            "condition, originality, accessories",
            "kayıt durumu",
            "kimlik dayanağı",
            "fotoğraf kaydı",
            "durum, özgünlük, aksesuarlar",
            "the precise version",
            "remain unconfirmed",
            "require separate confirmation",
            "unverified promise",
            "ai-generated illustrative scene",
            "operating condition is unconfirmed",
            "operating condition are unconfirmed",
            "alt sürümü",
            "ayrıca belirlenmeli",
            "doğrulanmadan teknik",
            "çalışma durumu doğrulanmadı",
            "yapay zekâyla hazırlanmış temsili sahne",
        )
        if any(text in visible for text in removed_detail_copy):
            errors.append(f"{filename}: removed detail warning copy is still visible")
        nodes = [node for value in page.json_ld for node in flatten_json_ld(value)]
        if any(node.get("@type") == "Offer" for node in nodes):
            errors.append(f"{filename}: collection records must not expose Offer JSON-LD")
        records = [node for node in nodes if node.get("@type") in {"IndividualProduct", "VisualArtwork"}]
        image_urls = [
            f"{BASE_URL}/{image['src']}" for image in page.images
            if (image.get("src") or "").startswith("assets/collection/")
        ]
        if len(records) != 1 or records[0].get("image", []) != image_urls:
            errors.append(f"{filename}: JSON-LD images must match the detail page images")

        is_revox = filename in {"koleksiyon-revox-b77.html", "collection-revox-b77.html"}
        if is_revox:
            expected_label = "current b77 mk iii" if filename.startswith("collection-") else "güncel b77 mk iii"
            if current_revox_url not in page.hrefs or expected_label not in visible:
                errors.append(f"{filename}: missing labelled official current B77 MK III link")
        elif any("alice-cooper" in href for href in page.hrefs):
            errors.append(f"{filename}: current B77 MK III link leaked outside the Revox record")

        if irrelevant_pioneer_url in page.hrefs:
            errors.append(f"{filename}: unrelated Pioneer corporate brochure is still linked")
        if "pioneer-s-z85d" in filename and ("a-8" in visible or "1937" in visible):
            errors.append(f"{filename}: unrelated Pioneer corporate-history copy is still visible")

    referenced_images = {
        src
        for filename in ("koleksiyon.html", "collection.html", *PUBLISHED_COLLECTION_FILES)
        for src in pages.get(filename, ParsedPage(ROOT / filename)).srcs
        if src.startswith("assets/collection/")
    }
    if referenced_images != PUBLISHED_COLLECTION_IMAGES:
        errors.append(f"Published collection image set mismatch: {sorted(referenced_images)!r}")

    collection_pages = ("koleksiyon.html", "collection.html", *PUBLISHED_COLLECTION_FILES)
    for filename in collection_pages:
        page = pages.get(filename)
        if page is None:
            continue
        for image in page.images:
            src = image.get("src") or ""
            if not src.startswith("assets/collection/"):
                continue
            expected_width, expected_height = image_dimensions(src)
            if image.get("width") != str(expected_width) or image.get("height") != str(expected_height):
                errors.append(
                    f"{filename}: {src} dimensions must be {expected_width}x{expected_height}, "
                    f"found {image.get('width')}x{image.get('height')}"
                )


def main() -> int:
    errors: list[str] = []
    pages = parse_pages(errors)
    validate_page_basics(pages, errors)
    validate_language_pairs(pages, errors)
    validate_internal_links(pages, errors)
    validate_supporting_files(errors)
    validate_known_regressions(errors)
    validate_analytics_consent(pages, errors)
    validate_published_collection(pages, errors)

    if errors:
        print("Site validation failed:\n")
        for error in errors:
            print(f"- {error}")
        return 1

    print(f"Site validation passed for {len(pages)} expected HTML pages.")
    print("JSON-LD, canonical URLs, hreflang pairs, local links, sitemap and support files are valid.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
