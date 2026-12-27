"""Rendu Chromium (Playwright) : PDF et aperçu PNG à partir du même document HTML.

* Réseau bloqué : seules les ressources locales validées sont servies via un hôte
  virtuel ``http://assets.local`` (polices embarquées, ressources de modèle).
* Nombre de navigateurs simultanés borné (``PDF_MAX_CONCURRENCY``).
* Chromium s'exécute avec son bac à sable (désactivable uniquement par
  ``CHROMIUM_NO_SANDBOX=1`` lorsque le noyau du conteneur ne le permet pas).
"""
from __future__ import annotations

import logging
import mimetypes
import os
import tempfile
import threading
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit

import config as app_config
from services.html_template_service import ALLOWED_ASSET_SUFFIXES, ASSET_HOST

logger = logging.getLogger("attestations.render")
_SEMAPHORE = threading.BoundedSemaphore(max(1, app_config.PDF_MAX_CONCURRENCY))
FONTS_DIR = app_config.BASE_DIR / "static" / "fonts"


class RenderError(RuntimeError):
    pass


def template_assets_root() -> Path:
    return app_config.DATA_DIR / "template_assets"


def asset_dir_for(asset_key: str) -> Path:
    if not asset_key or not all(c.isalnum() or c in "-_" for c in asset_key):
        raise ValueError("Clé de ressources invalide.")
    return template_assets_root() / asset_key / "files"


def _resolve_under(root: Path, relative: str) -> Path | None:
    root = root.resolve()
    candidate = (root / unquote(relative)).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    if candidate.is_symlink() or not candidate.is_file():
        return None
    return candidate


def chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except ImportError:
        return False
    return True


class ChromiumRenderer:
    """Contexte réutilisable pour un lot : un navigateur, des pages courtes."""

    def __init__(self) -> None:
        self._pw = None
        self._browser = None
        self._acquired = False
        self.blocked: list[str] = []  # requêtes refusées (journal de sécurité, tests)

    def __enter__(self) -> "ChromiumRenderer":
        from playwright.sync_api import sync_playwright

        _SEMAPHORE.acquire()
        self._acquired = True
        try:
            self._pw = sync_playwright().start()
            args = ["--disable-dev-shm-usage", "--disable-extensions", "--disable-background-networking",
                    "--no-first-run", "--disable-sync", "--mute-audio"]
            self._browser = self._pw.chromium.launch(headless=True, args=args,
                                                     chromium_sandbox=not app_config.CHROMIUM_NO_SANDBOX)
        except Exception as error:
            self.__exit__(None, None, None)
            raise RenderError(
                "Chromium est indisponible. Installez-le avec « python -m playwright install chromium »."
            ) from error
        return self

    def __exit__(self, *_exc) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
            if self._pw is not None:
                self._pw.stop()
        finally:
            self._browser = self._pw = None
            if self._acquired:
                _SEMAPHORE.release()
                self._acquired = False

    # ------------------------------------------------------------ internals
    def _page(self, document: str, asset_key: str | None, viewport: tuple[int, int] | None = None):
        context = self._browser.new_context(
            java_script_enabled=True,  # uniquement notre script d'ajustement : le HTML est assaini
            viewport={"width": viewport[0], "height": viewport[1]} if viewport else None,
            device_scale_factor=1, offline=False, accept_downloads=False, service_workers="block",
        )
        page = context.new_page()
        page.set_default_timeout(app_config.PDF_RENDER_TIMEOUT_MS)
        doc_path = f"/t/{asset_key or '_none'}/index.html"

        def handle(route):
            url = route.request.url
            parts = urlsplit(url)
            if f"{parts.scheme}://{parts.netloc}" != ASSET_HOST:
                self.blocked.append(url[:200])
                return route.abort("blockedbyclient")
            path = parts.path
            if path == doc_path:
                return route.fulfill(status=200, content_type="text/html; charset=utf-8", body=document)
            if path.startswith("/fonts/"):
                target = _resolve_under(FONTS_DIR, path[len("/fonts/"):])
            elif asset_key and path.startswith(f"/t/{asset_key}/"):
                target = _resolve_under(asset_dir_for(asset_key), path[len(f"/t/{asset_key}/"):])
            else:
                target = None
            if target is None or target.suffix.lower() not in ALLOWED_ASSET_SUFFIXES:
                return route.abort("blockedbyclient")
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if target.suffix.lower() == ".svg":
                ctype = "image/svg+xml"
            return route.fulfill(status=200, content_type=ctype, body=target.read_bytes())

        context.route("**/*", handle)
        page.goto(ASSET_HOST + doc_path, wait_until="load")
        page.wait_for_function("window.__attReady === true && document.fonts.status === 'loaded'")
        page.evaluate("Promise.all(Array.from(document.images).map(i => i.complete ? 1 : new Promise(r => {i.onload = i.onerror = r})))")
        return context, page

    def pdf(self, document: str, *, asset_key: str | None = None, title: str = "Attestation") -> bytes:
        context, page = self._page(document, asset_key)
        try:
            page.emulate_media(media="print")
            data = page.pdf(print_background=True, prefer_css_page_size=True, display_header_footer=False,
                            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, tagged=True)
        finally:
            context.close()
        return _set_pdf_metadata(data, title)

    def png(self, document: str, *, asset_key: str | None = None, width_px: int = 1240,
            page_mm: tuple[float, float] = (210, 297)) -> bytes:
        scale = width_px / (page_mm[0] / 25.4 * 96)
        viewport = (int(page_mm[0] / 25.4 * 96) + 1, int(page_mm[1] / 25.4 * 96) + 1)
        context = None
        try:
            context, page = self._page(document, asset_key, viewport=viewport)
            page.emulate_media(media="print")
            element = page.locator(".att-page")
            # Mise à l'échelle par CSS zoom pour une vignette nette.
            page.evaluate(f"document.body.style.zoom = '{scale}'")
            return element.screenshot(type="png", animations="disabled")
        finally:
            if context is not None:
                context.close()

    def overflow_report(self, document: str, *, asset_key: str | None = None) -> list[str]:
        context, page = self._page(document, asset_key, viewport=(1400, 1400))
        try:
            return page.evaluate("""() => {
              const pageEl = document.querySelector('.att-page'); const box = pageEl.getBoundingClientRect();
              const out = [];
              for (const el of pageEl.querySelectorAll('*')) {
                const r = el.getBoundingClientRect();
                if (!r.width || !r.height || getComputedStyle(el).visibility === 'hidden') continue;
                if (r.right > box.right + 2 || r.bottom > box.bottom + 2 || r.left < box.left - 2 || r.top < box.top - 2) {
                  const label = el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : '');
                  out.push(label + ' dépasse la page imprimable');
                }
                if (el.scrollHeight > el.clientHeight + 4 && getComputedStyle(el).overflow === 'hidden' && el.textContent.trim()) {
                  out.push(el.tagName.toLowerCase() + ' : texte tronqué');
                }
                if (out.length > 12) break;
              }
              return [...new Set(out)];
            }""")
        finally:
            context.close()


def _set_pdf_metadata(data: bytes, title: str) -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(BytesIO(data))
    writer = PdfWriter(clone_from=reader)
    writer.add_metadata({"/Title": title, "/Creator": "Plateforme de publipostage d'attestations",
                         "/Producer": "Chromium (Playwright)"})
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def validate_pdf(data: bytes) -> None:
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise RenderError("Le PDF généré est invalide.")
    if len(PdfReader(BytesIO(data)).pages) < 1:
        raise RenderError("Le PDF généré ne contient aucune page.")


def write_atomic(data: bytes, target: Path) -> Path:
    """Écrit dans un fichier temporaire du même dossier puis renomme atomiquement."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=target.suffix, dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise
    return target


def render_pdf(document: str, *, asset_key: str | None = None, title: str = "Attestation") -> bytes:
    with ChromiumRenderer() as renderer:
        data = renderer.pdf(document, asset_key=asset_key, title=title)
    validate_pdf(data)
    return data


def render_png(document: str, *, asset_key: str | None = None, width_px: int = 1240,
               page_mm: tuple[float, float] = (210, 297)) -> bytes:
    with ChromiumRenderer() as renderer:
        return renderer.png(document, asset_key=asset_key, width_px=width_px, page_mm=page_mm)
