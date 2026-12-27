import io
import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest
from pypdf import PdfReader

from services import html_template_service as hts
from services import template_studio_service as studio

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "templates"


# ------------------------------------------------------------ bibliothèque
def test_library_has_20_plus_documented_original_templates():
    manifest = json.loads((LIB / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["templates"]
    assert len(entries) >= 20
    slugs = set()
    for entry in entries:
        folder = LIB / entry["id"]
        meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        for key in ["name", "category", "license", "page", "placeholders"]:
            assert meta.get(key), f"{entry['slug']}: {key}"
        for name in ["template.html", "styles.css", "LICENSE.txt", "thumbnail.png"]:
            assert (folder / name).is_file(), f"{entry['slug']}/{name}"
        html = (folder / "template.html").read_text(encoding="utf-8")
        assert "<script" not in html.lower() and "http://" not in html and "https://" not in html
        slugs.add(entry["id"])
    assert len(slugs) == len(entries)
    assert (LIB / "THIRD_PARTY_NOTICES.md").is_file()


# ------------------------------------------------------------ assainissement
@pytest.mark.parametrize("payload", [
    '<script>alert(1)</script>', '<img src=x onerror="alert(1)">', '<a href="javascript:alert(1)">x</a>',
    '<iframe src="https://evil.example"></iframe>', '<object data="x.swf"></object>', '<form action="/x"><input></form>',
    '<svg><script>alert(1)</script></svg>', '<meta http-equiv="refresh" content="0;url=https://evil.example">',
])
def test_html_sanitizer_blocks_active_content(payload):
    cleaned = hts.sanitize_html(f"<p>ok</p>{payload}").lower()
    for marker in ["<script", "onerror", "javascript:", "<iframe", "<object", "<form", "http-equiv"]:
        assert marker not in cleaned


def test_css_sanitizer_blocks_remote_and_expressions():
    css = ("@import url(https://evil.example/x.css); .a{background:url(https://evil.example/t.png)}"
           ".b{width:expression(alert(1))} .c{behavior:url(x.htc)} .d{color:#183b56}")
    cleaned = hts.sanitize_css(css)
    assert "evil.example" not in cleaned and "expression" not in cleaned and "behavior" not in cleaned
    assert "#183b56" in cleaned


def test_build_document_has_csp_and_values_escaped():
    doc = hts.build_document("<p>{{NOM}}</p>", "p{color:red}", {"size": "A4"}, values={"NOM": "<b>Ben & Co</b>"})
    assert "Content-Security-Policy" in doc
    assert "&lt;b&gt;Ben &amp; Co&lt;/b&gt;" in doc


# ------------------------------------------------------------ import HTML / ZIP
def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_import_html_report(fresh_db):
    source = ("<html><head><title>Mon modèle</title><style>@page{size:A4 landscape} h1{color:#1769aa}</style>"
              "<script>steal()</script></head><body><h1>{{NOM}} {{PRENOM}}</h1>"
              "<img src='https://cdn.example/logo.png'></body></html>")
    parsed, _ = studio.import_template_file(source.encode(), "modele.html")
    assert parsed.page["orientation"] == "landscape"
    assert {"NOM", "PRENOM"} <= set(parsed.report.placeholders)
    assert parsed.report.removed and parsed.report.external
    assert "<script" not in parsed.html.lower() and "cdn.example" not in parsed.html


def test_import_zip_with_local_assets(fresh_db):
    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (20, 20), "navy").save(png, "PNG")
    data = _zip({"pack/index.html": b"<html><head><link rel='stylesheet' href='css/s.css'></head><body>"
                                    b"<img src='img/logo.png'><p>{{NOM}}</p></body></html>",
                 "pack/css/s.css": b"p{font-size:14pt}", "pack/img/logo.png": png.getvalue()})
    parsed, staging = studio.import_template_file(data, "pack.zip")
    assert "font-size" in parsed.css
    assert "img/logo.png" in parsed.assets and not parsed.report.missing_assets


@pytest.mark.parametrize("name", ["../evil.html", "/abs/index.html", "a/../../x.html"])
def test_zip_rejects_path_traversal(fresh_db, name):
    with pytest.raises(studio.ImportError_):
        studio.import_template_file(_zip({name: b"<p>x</p>"}), "bad.zip")


def test_zip_rejects_bomb(fresh_db):
    with pytest.raises(studio.ImportError_):
        studio.import_template_file(_zip({"index.html": b"<p>" + b" " * 5_000_000 + b"</p>"}), "bomb.zip")


def test_zip_rejects_symlink(fresh_db):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        info = zipfile.ZipInfo("link.html")
        info.external_attr = (0o120777 << 16)
        archive.writestr(info, "/etc/passwd")
    with pytest.raises(studio.ImportError_):
        studio.import_template_file(buffer.getvalue(), "link.zip")


# ------------------------------------------------------------ studio + versions
def test_library_use_save_versions_and_restore(admin):
    template_id = studio.use_library_template(admin, "academic-classic")
    tpl = studio.get_template(admin, template_id)
    studio.save_studio_template(admin, template_id=template_id, name=tpl["name"], html="<h1>{{NOM}} v2</h1>",
                                css="h1{color:#183b56}", page={"size": "A4", "orientation": "portrait"})
    versions = studio.list_versions(admin, template_id)
    assert len(versions) >= 2
    studio.restore_version(admin, template_id, versions[-1]["version"])
    assert "v2" not in studio.get_template(admin, template_id)["html"]


def test_operator_cannot_manage_templates(operator):
    from services.permissions import PermissionDenied

    with pytest.raises(PermissionDenied):
        studio.use_library_template(operator, "academic-classic")


# ------------------------------------------------------------ Chromium PDF + lot
@pytest.mark.browser
def test_chromium_pdf_is_a4_with_unicode():
    from services.render_service import ChromiumRenderer, validate_pdf

    doc = hts.build_document("<h1>Attestation — Zoé Ben Sālem · شهادة</h1>", "h1{font-size:20pt}",
                             {"size": "A4", "orientation": "portrait"})
    with ChromiumRenderer() as renderer:
        pdf = renderer.pdf(doc)
    validate_pdf(pdf)
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    assert abs(width - 595.3) < 2 and abs(height - 841.9) < 2
    import unicodedata

    text = unicodedata.normalize("NFKC", page.extract_text())  # formes de présentation arabes
    assert "Zoé" in text and "شهادة" in text


@pytest.mark.browser
def test_chromium_blocks_external_requests():
    from services.render_service import ChromiumRenderer

    # Document brut sans CSP : seule l'interception réseau du moteur protège.
    raw = ("<!DOCTYPE html><html><head><link rel='stylesheet' href='http://169.254.169.254/latest/meta-data'></head>"
           "<body><p>x</p><img src='https://example.com/track.png'>"
           "<script>window.__attReady = true</script></body></html>")
    with ChromiumRenderer() as renderer:
        renderer.pdf(raw)
    assert any("169.254.169.254" in url for url in renderer.blocked)
    assert any("example.com" in url for url in renderer.blocked)
    assert "Content-Security-Policy" in hts.build_document("<p>x</p>", "", {"size": "A4"})


@pytest.mark.browser
@pytest.mark.slow
def test_generate_batch_isolates_failures_and_issues_verifiable_pdfs(admin):
    import zxingcpp
    import pypdfium2 as pdfium

    from database import db
    from services import attestation_service, verification_service as vs

    vs.save_base_url(admin, "https://attestations.exemple.tn")
    vs.mark_tested(admin, "https://attestations.exemple.tn")
    vs.set_qr_enabled(admin, True)
    template_id = studio.use_library_template(admin, "minimal-blue")
    df = pd.DataFrame([{"NOM": "BEN SALEM", "PRENOM": "Ines"}, {"NOM": "TRABELSI", "PRENOM": "Sara"},
                       {"NOM": "AYARI", "PRENOM": "Mohamed"}])
    result = attestation_service.generate_batch(
        admin, template_id, df, [0, 1, 2], mappings={"NOM": "NOM", "PRENOM": "PRENOM"}, fixed_values={},
        filename_pattern="Attestation_{{NOM}}_{{PRENOM}}", combined=True, source_name="test.xlsx")
    assert len(result.pdf_paths) == 3 and not result.failures
    assert result.zip_path.exists() and result.combined_path.exists()
    assert len(PdfReader(str(result.combined_path)).pages) == 3
    image = pdfium.PdfDocument(str(result.pdf_paths[0]))[0].render(scale=2).to_pil()
    texts = [r.text for r in zxingcpp.read_barcodes(image)]
    assert len(texts) == 1
    token = vs.extract_token_from_qr(texts[0], allowed_bases=vs.allowed_verification_bases())
    assert vs.verify_token(token).outcome == "verified"
    history = attestation_service.list_history(admin)
    assert history[0]["pdf_count"] == 3
