import io
import threading

import pandas as pd
import pytest
from pypdf import PdfReader

from database import db
from services import attestation_service
from services import html_template_service as hts
from services import template_studio_service as studio
from services.permissions import PermissionDenied


def test_serials_unique_under_concurrency(fresh_db):
    serials, errors = [], []

    def worker():
        try:
            for _ in range(5):
                serials.append(db.issue_attestation(None, "Concurrence")["serial_number"])
        except Exception as error:  # pragma: no cover - signalé par l'assertion
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(serials) == 40 and len(set(serials)) == 40


def test_foreign_keys_enforced(fresh_db):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        with db.session_scope() as s:
            s.execute(text("INSERT INTO auth_sessions (user_id, token_hash, created_at, expires_at) "
                           "VALUES (999, 'x', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"))
    with db.session_scope() as s:
        assert s.execute(text("PRAGMA journal_mode")).scalar() == "wal"


@pytest.mark.browser
def test_landscape_and_long_name_fit():
    from services.render_service import ChromiumRenderer

    with ChromiumRenderer() as renderer:
        landscape = hts.build_document("<h1>Paysage</h1>", "", {"size": "A4", "orientation": "landscape"})
        page = PdfReader(io.BytesIO(renderer.pdf(landscape))).pages[0]
        assert float(page.mediabox.width) > float(page.mediabox.height)

        from pathlib import Path

        html = Path(__file__).resolve().parent.parent / "templates" / "academic-classic"
        markup = (html / "template.html").read_text(encoding="utf-8")
        css = (html / "styles.css").read_text(encoding="utf-8")
        long_name = "Mohamed-Amine Abderrahmane Ben Hadj Salah El Mabrouki " * 3
        doc = hts.build_document(markup, css, {"size": "A4", "orientation": "portrait"},
                                 values={"PRENOM": long_name, "NOM": "BEN SALEM", "CIVILITE": "Monsieur"})
        assert renderer.overflow_report(doc) == []
        text = PdfReader(io.BytesIO(renderer.pdf(doc))).pages[0].extract_text()
        assert "Mabrouki" in text  # le nom n'est pas tronqué silencieusement


@pytest.mark.browser
def test_failed_row_is_not_issued_and_downloads_are_confined(admin, operator, monkeypatch):
    from services import render_service
    from services.verification_service import verify_token

    template_id = studio.use_library_template(admin, "minimal-blue")
    original = render_service.ChromiumRenderer.pdf
    calls = {"n": 0}

    def flaky(self, document, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise render_service.RenderError("échec simulé")
        return original(self, document, **kwargs)

    monkeypatch.setattr(render_service.ChromiumRenderer, "pdf", flaky)
    df = pd.DataFrame([{"NOM": "A", "PRENOM": "Un"}, {"NOM": "B", "PRENOM": "Deux"}, {"NOM": "C", "PRENOM": "Trois"}])
    result = attestation_service.generate_batch(
        admin, template_id, df, [0, 1, 2], mappings={"NOM": "NOM", "PRENOM": "PRENOM"}, fixed_values={},
        filename_pattern="Att_{{NOM}}", combined=False, source_name="t.csv")
    assert len(result.pdf_paths) == 2 and len(result.failures) == 1 and result.error_report.exists()
    rows = attestation_service.list_attestations(admin)
    statuses = sorted(r["status"] for r in rows)
    assert statuses == ["failed", "issued", "issued"]

    path = attestation_service.generation_file(admin, result.generation_id, "zip")
    assert path.exists()
    with pytest.raises(PermissionDenied):
        attestation_service.generation_file(operator, result.generation_id, "zip")
    with pytest.raises(PermissionDenied):
        attestation_service.revoke_attestation(operator, rows[0]["id"], "Motif suffisant")
