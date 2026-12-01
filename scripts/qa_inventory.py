"""Contract tests for generated inventory pages; fixtures never reach the site."""
import ast
import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from html.parser import HTMLParser

import generate_marketplace_seo as gen
import marketplace_inventory as inv


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.rows = 0
        self.links = []
        self.images = []
        self.canonical = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article" and a.get("class") == "inventory-row":
            self.rows += 1
        if tag == "a":
            self.links.append(a)
        if tag == "img":
            self.images.append(a)
        if tag == "link" and a.get("rel") == "canonical":
            self.canonical = a["href"]


def main():
    for listing_type, segment in [("sale", "mua-ban-lumi-hanoi"), ("rent", "cho-thue-lumi-hanoi")]:
        template = (gen.ROOT / segment / "index.html").read_text()
        # Synthetic records exercise page boundaries and escaping only in a temp dir.
        rows = [dict(id=f"{i:04}", slug=f"qa-listing-{i:04}", listing_type=listing_type, title=f"QA căn hộ {i}",
                     approved_at="2026-09-05T10:00:00Z", created_at="2026-09-05T09:00:00Z",
                     unit_type="2PN", phase="Signature", tower="S3", price_vnd=4280000000,
                     area_sqm=54, poster_name="QA", contact_phone="", listing_images=[]) for i in range(56)]
        rows[0].update(approved_at="2026-08-01T10:00:00Z", feed_at="2026-09-05T17:01:00+07:00")
        rows[1].update(is_featured=True, feed_at="2026-07-01T00:00:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / segment / "index.html"
            target.parent.mkdir(parents=True)
            target.write_text(template)
            g = SimpleNamespace(**{k: getattr(gen, k) for k in dir(gen) if not k.startswith("__")})
            g.ROOT = root
            inv.sync_inventory(g, rows, listing_type)
            first = Page(target.read_text())
            first_urls = list(dict.fromkeys(link["href"] for link in first.links if "/qa-listing-" in link.get("href", "")))
            assert first_urls[0].endswith("/qa-listing-0001/")
            assert first_urls[1].endswith("/qa-listing-0000/")
            assert "TIN VIP" in target.read_text()
            assert "Đăng 01/08/2026" in target.read_text(), "The promoted card retains its original date"
            seen = set()
            for n in range(1, 7):
                page = root / inv.page_url(n, listing_type).lstrip("/") / "index.html"
                raw = page.read_text()
                parsed = Page(raw)
                assert parsed.rows == (10 if n < 6 else 6), (n, parsed.rows)
                assert parsed.canonical == gen.SITE + inv.page_url(n, listing_type)
                links = {a["href"] for a in parsed.links if "data-page" in a}
                if n < 6:
                    assert inv.page_url(n+1, listing_type) in links
                if n > 1:
                    assert inv.page_url(n-1, listing_type) in links
                    assert re.search(r'content="index,follow(?:,max-image-preview:large)?"', raw)
                    assert 'class="container article-layout' not in raw
                detail_links = {a["href"] for a in parsed.links if "/qa-listing-" in a.get("href", "")}
                assert not seen.intersection(detail_links), "Pages repeat listings"
                seen.update(detail_links)
                for data in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', raw, re.S):
                    json.loads(data)
            assert len(seen) == 56
            original = target.read_bytes()
            inv.sync_inventory(g, rows, listing_type)
            assert target.read_bytes() == original, "Scheduled sync must be idempotent"
            inv.sync_inventory(g, [], listing_type)
            assert Page(target.read_text()).rows == 0
            assert 'data-listing-state hidden' not in target.read_text()
            assert not (root / segment / "page/2").exists()

    for count in (0, 1, 2, 3, 4, 7):
        pics = [dict(storage_path=f"qa/{i}.jpg", sort_order=i) for i in range(count)]
        vip_row = dict(rows[1], listing_images=pics)
        raw = inv.render_row(gen, vip_row)
        assert 'data-vip="true"' in raw and "TIN VIP" in raw
        assert len(Page(raw).images) == min(count, 4)
        assert ('class="inventory-vip-gallery"' in raw) == bool(count)
        assert 'data-vip="true"' not in inv.render_row(gen, dict(vip_row, is_featured=False))
    rental = inv.render_row(gen, dict(rows[0], listing_type="rent", price_vnd=10000000))
    assert "triệu/tháng" in rental and "tr/m²" not in rental, "Rental cards show monthly total only"
    assert '/cho-thue-lumi-hanoi/qa-listing-' in rental
    sale = inv.render_row(gen, dict(rows[0], listing_type="sale"))
    assert "tr/m²" in sale and '/mua-ban-lumi-hanoi/qa-listing-' in sale
    unusual = dict(rows[0], title='<script>alert("x")</script>', poster_name="", area_sqm=None, floor_label=None,
                   tower="", phase="", listing_images=[dict(storage_path="qa/one.jpg", sort_order=0)])
    raw = inv.render_row(gen, unusual)
    parsed = Page(raw)
    assert "<script>" not in raw and "&lt;script&gt;" in raw
    assert "— m²" not in raw and "Tầng —" not in raw and 'class="inventory-avatar"' not in raw
    assert parsed.images[0]["loading"] == "eager"
    assert parsed.images[0]["width"] and parsed.images[0]["height"] and parsed.images[0]["alt"]
    assert 'loading="lazy"' in inv.render_row(gen, unusual, 1)
    assert r"\1" in gen.replace_marked_block("A body B", "A", "B", r"Title \1"), "User text is not a regex replacement"
    for file in ("marketplace_inventory.py", "generate_marketplace_seo.py"):
        ast.parse((gen.ROOT / "scripts" / file).read_text(), feature_version=(3, 11))
    print("Both inventory hubs: 56 records → 6 crawlable pages, 10/page, self-canonicals, no duplicates, empty state, escaping, image hints, idempotent sync: PASS")


if __name__ == "__main__":
    main()
