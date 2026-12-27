"""Parcours navigateur réels (Chromium via Playwright) contre une instance en cours d'exécution.

Lancement : ``scripts/run_e2e.sh`` (démarre une instance jetable, crée un admin de test, exécute ces tests).
Ignorés si ``E2E_BASE_URL`` n'est pas défini.
"""
from __future__ import annotations

import io
import os
import re
import time
from pathlib import Path

import pytest

BASE = os.environ.get("E2E_BASE_URL", "").rstrip("/")
ADMIN_EMAIL = os.environ.get("E2E_ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.environ.get("E2E_ADMIN_PASSWORD", "")
pytestmark = [pytest.mark.browser, pytest.mark.slow,
              pytest.mark.skipif(not BASE, reason="E2E_BASE_URL non défini (voir scripts/run_e2e.sh)")]


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    qr_video = Path(os.environ.get("E2E_QR_VIDEO", ""))
    args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
    if qr_video.is_file():
        args.append(f"--use-file-for-fake-video-capture={qr_video}")
    with sync_playwright() as p:
        b = p.chromium.launch(args=args)
        yield b
        b.close()


def _write_camera_feed(image) -> None:
    """Produit un flux caméra factice (.y4m) montrant le QR, pour le test du scanner en direct."""
    import shutil
    import subprocess

    target = os.environ.get("E2E_QR_VIDEO")
    if not target or not shutil.which("ffmpeg"):
        return
    from PIL import Image

    w, h = image.size
    qr = image.crop((0, int(h * 0.72), int(w * 0.4), h))
    qr.thumbnail((420, 420))
    frame = Image.new("RGB", (640, 480), (235, 235, 235))
    frame.paste(qr, ((640 - qr.width) // 2, (480 - qr.height) // 2))
    png = Path(target).with_suffix(".png")
    frame.save(png)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(png), "-t", "4", "-r", "10",
                    "-pix_fmt", "yuv420p", target], check=True)


def _nav(page, name):
    page.locator("[data-testid=stSidebarNav]").get_by_text(name, exact=True).click()
    page.wait_for_timeout(3000)


def _login(browser, email=ADMIN_EMAIL, password=ADMIN_PASSWORD):
    page = browser.new_context(viewport={"width": 1440, "height": 1100}).new_page()
    page.goto(BASE + "/")
    page.wait_for_selector("input[name=email]", timeout=30000)
    page.fill("input[name=email]", email)
    page.fill("input[name=password]", password)
    page.click("button[type=submit]")
    page.wait_for_selector("text=Tableau de bord", timeout=30000)
    return page


def test_login_errors_are_generic_and_cookie_httponly(browser):
    page = browser.new_context().new_page()
    page.goto(BASE + "/")
    page.wait_for_selector("input[name=email]", timeout=30000)
    page.fill("input[name=email]", "inconnu@example.org")
    page.fill("input[name=password]", "mauvais")
    page.click("button[type=submit]")
    page.wait_for_timeout(1500)
    assert "Identifiants invalides" in page.inner_text("[data-role=error]")
    admin = _login(browser)
    session = [c for c in admin.context.cookies() if c["name"] == "att_session"][0]
    assert session["httpOnly"] and session["sameSite"] == "Lax"


def test_full_issue_verify_revoke_flow(browser, tmp_path):
    import pypdfium2 as pdfium
    import zxingcpp
    from PIL import Image, ImageEnhance

    page = _login(browser)
    _nav(page, "Paramètres")
    page.get_by_label("URL publique canonique").fill(BASE)
    page.keyboard.press("Enter")
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Enregistrer", exact=True).click()
    page.wait_for_timeout(2000)
    page.get_by_role("button", name="Tester l'URL").click()
    page.wait_for_timeout(3000)
    if page.get_by_role("button", name="Activer les QR codes").count():
        page.get_by_role("button", name="Activer les QR codes").click()
        page.wait_for_timeout(2000)
    assert "QR actifs" in page.content()

    _nav(page, "Importation Excel")
    page.get_by_role("button", name="Charger les données de démonstration (développement)").click()
    page.wait_for_timeout(2500)
    _nav(page, "Template Studio")
    page.locator("[data-testid=stButtonGroup]").get_by_text("Bibliothèque", exact=True).click()  # sélection maintenue (required)
    page.wait_for_timeout(2500)
    page.get_by_role("button", name="Utiliser").first.click()
    page.wait_for_timeout(5000)
    page.get_by_role("tab", name="Configuration").click()
    page.wait_for_timeout(2500)
    page.get_by_role("button", name="Sauvegarder la configuration").click()
    page.wait_for_timeout(2000)
    _nav(page, "Génération PDF")
    with page.expect_download() as download_info:
        page.get_by_role("button", name="Générer les attestations").click()
        page.wait_for_selector("text=attestation(s) émise(s)", timeout=180000)
        page.get_by_role("button", name=re.compile("Télécharger toutes")).click()
    archive = tmp_path / "lot.zip"
    download_info.value.save_as(archive)

    import zipfile

    with zipfile.ZipFile(archive) as z:
        pdf_name = sorted(n for n in z.namelist() if n.endswith(".pdf"))[0]
        pdf_bytes = z.read(pdf_name)
    image = pdfium.PdfDocument(pdf_bytes)[0].render(scale=2).to_pil().convert("RGB")
    url = zxingcpp.read_barcodes(image)[0].text
    assert url.startswith(BASE + "/verify?token=")
    photo = ImageEnhance.Contrast(image.rotate(15, expand=True, fillcolor=(200, 200, 200))).enhance(0.5)
    photo_path = tmp_path / "photo.jpg"
    photo.save(photo_path, quality=70)
    _write_camera_feed(image)

    public = browser.new_context().new_page()  # sans connexion
    public.goto(url)
    public.wait_for_selector("text=Attestation authentique", timeout=30000)
    assert "BEN SALEM" not in public.content()  # aucune donnée personnelle
    public.goto(BASE + "/verify")
    public.get_by_role("tab", name="Importer une photo").click()
    public.locator("input[type=file]").set_input_files(str(photo_path))
    public.wait_for_selector("text=Attestation authentique", timeout=30000)

    serial = re.search(r"ATT-\d{4}-\d{6}", public.content()).group(0)
    _nav(page, "Registre des attestations")
    page.get_by_label("Motif (visible lors de la vérification publique)").fill("Erreur matérielle constatée")
    page.get_by_text("Je confirme la révocation").click()
    page.locator("[data-testid=stForm] [data-testid=stSelectbox]").click()
    page.keyboard.type(serial)
    page.keyboard.press("Enter")
    page.wait_for_timeout(800)
    page.get_by_role("button", name="Révoquer").click()
    page.wait_for_timeout(2500)
    public.goto(url)
    public.wait_for_selector("text=révoquée", timeout=30000)


def test_live_camera_scanner(browser):
    if not Path(os.environ.get("E2E_QR_VIDEO", "")).is_file():
        pytest.skip("E2E_QR_VIDEO non fourni (créé automatiquement par test_full_issue_verify_revoke_flow)")
    if True:
        cam = browser.browser_type.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                      f"--use-file-for-fake-video-capture={os.environ['E2E_QR_VIDEO']}"])
        context = cam.new_context()
        context.grant_permissions(["camera"], origin=BASE)
        page = context.new_page()
        page.goto(BASE + "/verify")
        page.get_by_text("Démarrer le scanner").click()
        page.wait_for_selector("text=révoquée", timeout=30000)  # attestation révoquée par le test précédent
        assert page.evaluate("Array.from(document.querySelectorAll('video')).every(v => !v.srcObject)")
        cam.close()


def test_operator_permissions_and_invitation(browser):
    admin = _login(browser)
    _nav(admin, "Utilisateurs")
    email = f"op{int(time.time())}@example.org"
    admin.get_by_label("Adresse e-mail").fill(email)
    admin.get_by_label("Nom affiché").fill("Leila Opératrice")
    admin.get_by_role("button", name="Créer l'invitation").click()
    admin.wait_for_timeout(2500)
    link = re.search(re.escape(BASE) + r"/invitation\?token=[A-Za-z0-9_\-]+", admin.content()).group(0)

    op = browser.new_context(viewport={"width": 1440, "height": 1000}).new_page()
    op.goto(link)
    op.wait_for_selector("input[name=password]", timeout=30000)
    op.fill("input[name=password]", "Bureau!Saisie-2026")
    op.fill("input[name=password_confirm]", "Bureau!Saisie-2026")
    op.click("button[type=submit]")
    op.wait_for_selector("text=Tableau de bord", timeout=30000)
    nav = op.locator("[data-testid=stSidebarNav]").inner_text()
    assert "Paramètres" not in nav and "Utilisateurs" not in nav and "Journal d'audit" not in nav
    op.goto(BASE + "/settings")
    op.wait_for_timeout(3000)
    assert "Vérification des attestations" not in op.content()

    reuse = browser.new_context().new_page()
    reuse.goto(link)
    reuse.wait_for_timeout(3000)
    assert "invalide, expiré ou déjà utilisé" in reuse.content()

    _nav(admin, "Utilisateurs")
    admin.get_by_label("Utilisateur", exact=True).click()
    admin.keyboard.type(email)
    admin.keyboard.press("Enter")
    admin.wait_for_timeout(1500)
    admin.get_by_role("button", name="Désactiver").click()
    admin.wait_for_timeout(2500)
    op.goto(BASE + "/")
    op.wait_for_timeout(3000)
    assert op.locator("input[name=email]").count() == 1


def test_logout(browser):
    page = _login(browser)
    page.get_by_text("Se déconnecter").click()
    page.wait_for_timeout(3000)
    assert page.locator("input[name=email]").count() == 1
