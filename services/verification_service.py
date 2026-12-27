"""Vérification publique des attestations : URL canonique, QR, statuts, décodage.

Principes :
* le QR ne contient que ``<URL canonique>/verify?token=<jeton opaque>`` ;
* seule l'empreinte SHA-256 du jeton est stockée ;
* la réponse publique ne révèle aucune donnée personnelle ;
* un contenu décodé est analysé comme une donnée, jamais ouvert ni récupéré.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from datetime import timedelta
from io import BytesIO
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit

import qrcode

import config as app_config

# Clés de paramètres (app_settings)
SETTING_BASE_URL = "verification_base_url"
SETTING_QR_ENABLED = "verification_qr_enabled"
SETTING_TESTED_AT = "verification_url_tested_at"
SETTING_USED_URLS = "verification_used_base_urls"

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,200}$")
MAX_QR_PAYLOAD = 2048
VERIFICATION_EVENT_RETENTION_DAYS = 90


def normalize_verification_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    if not value:
        return ""
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Saisissez une URL de base HTTP(S), sans identifiants ni paramètres.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Une URL publique doit utiliser HTTPS.")
    hostname = parsed.hostname or ""
    if parsed.scheme == "https" and not _valid_hostname(hostname):
        raise ValueError("Nom d'hôte invalide.")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))


def _valid_hostname(hostname: str) -> bool:
    if not hostname or len(hostname) > 253:
        return False
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    labels = hostname.split(".")
    return len(labels) >= 2 and all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", l) for l in labels)


def build_verification_url(base_url: str, verification_token: str) -> str | None:
    base_url = normalize_verification_base_url(base_url)
    if not base_url:
        return None
    return f"{base_url}/verify?token={quote(verification_token, safe='')}"


def create_qr_png(url: str) -> bytes:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


# ---------------------------------------------------------------- settings

@dataclass
class VerificationConfig:
    base_url: str
    qr_enabled: bool
    tested_at: str
    used_urls: list[str]

    @property
    def active(self) -> bool:
        return bool(self.base_url) and self.qr_enabled


def get_config() -> VerificationConfig:
    from database import db

    used = db.get_app_setting(SETTING_USED_URLS, "[]")
    try:
        used_urls = json.loads(used) if used else []
    except json.JSONDecodeError:
        used_urls = []
    base = db.get_app_setting(SETTING_BASE_URL) or ""
    return VerificationConfig(
        base_url=base,
        qr_enabled=db.get_app_setting(SETTING_QR_ENABLED) == "1",
        tested_at=db.get_app_setting(SETTING_TESTED_AT),
        used_urls=used_urls,
    )


def active_base_url() -> str:
    """URL utilisée pour les QR — vide si non configurée ou non activée."""
    cfg = get_config()
    return cfg.base_url if cfg.active else ""


def _is_private_host(hostname: str) -> bool:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            return True
    return False


def test_public_url(base_url: str, *, timeout: float = 8.0) -> tuple[bool, str]:
    """Teste ``<base>/_stcore/health`` et ``<base>/auth/health`` (aucune redirection suivie)."""
    import urllib.error
    import urllib.request

    try:
        base_url = normalize_verification_base_url(base_url)
    except ValueError as error:
        return False, str(error)
    if not base_url:
        return False, "Saisissez d'abord une URL."
    hostname = urlsplit(base_url).hostname or ""
    if app_config.IS_PRODUCTION and _is_private_host(hostname):
        return False, "Cette adresse pointe vers un réseau privé : elle ne sera pas accessible publiquement."

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    # Pas de proxy d'environnement : on teste l'accès direct au domaine public.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    results = []
    for path, label in (("/_stcore/health", "application"), ("/auth/health", "authentification")):
        try:
            with opener.open(urllib.request.Request(base_url + path, headers={"User-Agent": "attestations-healthcheck"}),
                             timeout=timeout) as response:
                ok = response.status == 200
        except urllib.error.HTTPError as error:
            ok = False
            results.append(f"{label} : HTTP {error.code}")
            continue
        except (urllib.error.URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            return False, f"Impossible de joindre {base_url} ({reason}). Vérifiez le DNS, Caddy et HTTPS."
        results.append(f"{label} : {'OK' if ok else 'réponse inattendue'}")
        if not ok:
            return False, " · ".join(results)
    return all("OK" in r for r in results), " · ".join(results)


def save_base_url(actor, base_url: str) -> str:
    """Enregistre l'URL (sans activer les QR). Désactive les QR si l'URL change."""
    from database import db
    from services import audit_service
    from services.permissions import require

    require(actor, "settings.manage")
    normalized = normalize_verification_base_url(base_url)
    cfg = get_config()
    with db.session_scope() as s:
        from database.repositories import settings as repo

        repo.set(s, SETTING_BASE_URL, normalized)
        if normalized != cfg.base_url:
            repo.set(s, SETTING_QR_ENABLED, "0")
            repo.set(s, SETTING_TESTED_AT, "")
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email, action="settings.verification_url_saved",
                             target_type="setting", target_id=SETTING_BASE_URL, metadata={"url": normalized})
    return normalized


def mark_tested(actor, base_url: str) -> None:
    from database import db
    from database.models import utcnow
    from services.permissions import require

    require(actor, "settings.manage")
    if normalize_verification_base_url(base_url) == get_config().base_url:
        db.set_app_setting(SETTING_TESTED_AT, utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"))


def set_qr_enabled(actor, enabled: bool, *, allow_untested: bool = False) -> None:
    from database import db
    from services import audit_service
    from services.permissions import require

    require(actor, "settings.manage")
    cfg = get_config()
    if enabled:
        if not cfg.base_url:
            raise ValueError("Enregistrez d'abord l'URL publique.")
        if not cfg.tested_at and not allow_untested:
            raise ValueError("Testez l'URL avec succès avant d'activer les QR codes.")
    with db.session_scope() as s:
        from database.repositories import settings as repo

        repo.set(s, SETTING_QR_ENABLED, "1" if enabled else "0")
        if enabled and cfg.base_url not in cfg.used_urls:
            repo.set(s, SETTING_USED_URLS, json.dumps([*cfg.used_urls, cfg.base_url]))
        audit_service.record(s, actor_id=actor.id, actor_email=actor.email,
                             action="settings.qr_enabled" if enabled else "settings.qr_disabled",
                             target_type="setting", target_id=SETTING_QR_ENABLED, metadata={"url": cfg.base_url})


# ---------------------------------------------------------- public lookup

@dataclass
class VerificationResult:
    outcome: str  # verified | revoked | invalid | failed | pending
    serial_number: str = ""
    template_name: str = ""
    issued_at: str = ""
    revoked_at: str = ""
    revocation_reason: str = ""

    def public_fields(self) -> dict[str, str]:
        """Champs affichables publiquement — jamais de donnée personnelle."""
        fields = {"Numéro": self.serial_number, "Type d'attestation": self.template_name, "Émise le": self.issued_at}
        if self.outcome == "revoked":
            fields["Révoquée le"] = self.revoked_at
            if self.revocation_reason:
                fields["Motif"] = self.revocation_reason
        return {k: v for k, v in fields.items() if v}


def verify_token(raw_token: str, *, channel: str = "url") -> VerificationResult:
    from database import db
    from database.models import VerificationEvent
    from database.repositories import attestations as repo

    token = (raw_token or "").strip()
    with db.session_scope() as s:
        record = repo.find_by_token(s, token) if TOKEN_RE.match(token) else None
        if record is None:
            result = VerificationResult("invalid")
        elif record.status == "issued":
            result = VerificationResult("verified", record.serial_number, record.template_name, record.issued_at or "")
        elif record.status == "revoked":
            result = VerificationResult("revoked", record.serial_number, record.template_name, record.issued_at or "",
                                        record.revoked_at or "", record.revocation_reason or "")
        else:
            # pending / failed / void : jamais présenté comme authentique.
            result = VerificationResult("failed" if record.status in {"failed", "void"} else "pending")
        s.add(VerificationEvent(channel=channel[:20], outcome=result.outcome,
                                attestation_id=record.id if record is not None else None))
    return result


def purge_verification_events(days: int = VERIFICATION_EVENT_RETENTION_DAYS) -> int:
    from sqlalchemy import delete

    from database import db
    from database.models import VerificationEvent, utcnow

    with db.session_scope() as s:
        result = s.execute(delete(VerificationEvent).where(VerificationEvent.created_at < utcnow() - timedelta(days=days)))
        return int(result.rowcount or 0)


# ------------------------------------------------------ QR content parsing

class QRContentError(ValueError):
    pass


def extract_token_from_qr(payload: str, *, allowed_bases: list[str]) -> str:
    """Valide un contenu de QR décodé et en extrait le jeton.

    Acceptés : une URL dont l'origine et le chemin correspondent exactement à une
    URL de vérification configurée (``…/verify?token=…``), ou un jeton brut.
    """
    text = (payload or "").strip()
    if not text:
        raise QRContentError("QR vide.")
    if len(text) > MAX_QR_PAYLOAD or any(ord(c) < 32 for c in text):
        raise QRContentError("Contenu de QR suspect ou trop long.")
    if TOKEN_RE.match(text):
        return text
    parsed = urlsplit(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise QRContentError("Le QR ne contient pas une URL de vérification prise en charge.")
    if parsed.username or parsed.password:
        raise QRContentError("URL refusée : elle contient des identifiants.")
    if parsed.fragment:
        raise QRContentError("URL de vérification mal formée.")
    candidate_origin = f"{parsed.scheme}://{parsed.netloc}".lower()
    path = parsed.path.rstrip("/")
    for base in allowed_bases:
        if not base:
            continue
        b = urlsplit(base)
        if candidate_origin == f"{b.scheme}://{b.netloc}".lower() and path == (b.path.rstrip("/") + "/verify"):
            query = parse_qs(parsed.query, keep_blank_values=False, max_num_fields=3)
            tokens = query.get("token", [])
            if len(tokens) != 1 or not TOKEN_RE.match(tokens[0]):
                raise QRContentError("Jeton de vérification absent ou mal formé.")
            return tokens[0]
    raise QRContentError("Ce QR provient d'un autre site : il n'a pas été ouvert.")


def allowed_verification_bases() -> list[str]:
    cfg = get_config()
    bases = [*cfg.used_urls]
    if cfg.base_url:
        bases.append(cfg.base_url)
    if app_config.PUBLIC_BASE_URL:
        bases.append(app_config.PUBLIC_BASE_URL.rstrip("/"))
    return list(dict.fromkeys(bases))


# --------------------------------------------------------- image decoding

class ImageDecodeError(ValueError):
    pass


def _load_image(data: bytes, filename: str = ""):
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not data:
        raise ImageDecodeError("Fichier vide.")
    if len(data) > app_config.VERIFY_IMAGE_MAX_BYTES:
        raise ImageDecodeError("Le fichier dépasse la taille maximale autorisée.")
    if data[:5] == b"%PDF-" or filename.lower().endswith(".pdf"):
        return _rasterize_pdf_first_page(data)
    Image.MAX_IMAGE_PIXELS = app_config.VERIFY_IMAGE_MAX_PIXELS
    try:
        with Image.open(BytesIO(data)) as probe:
            if probe.format not in {"PNG", "JPEG", "WEBP"}:
                raise ImageDecodeError("Formats acceptés : PNG, JPG, WEBP ou PDF.")
            if probe.width * probe.height > app_config.VERIFY_IMAGE_MAX_PIXELS:
                raise ImageDecodeError("Image trop grande.")
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)
        return image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ImageDecodeError("Le fichier n'est pas une image lisible.") from error


def _rasterize_pdf_first_page(data: bytes):
    from PIL import Image

    try:
        import pypdfium2 as pdfium  # optionnel
    except ImportError:
        pdfium = None
    if pdfium is not None:
        pdf = pdfium.PdfDocument(data)
        if len(pdf) < 1:
            raise ImageDecodeError("PDF vide.")
        return pdf[0].render(scale=2.5).to_pil().convert("RGB")
    # Repli : images intégrées à la première page (QR insérés en image).
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    if not reader.pages:
        raise ImageDecodeError("PDF vide.")
    images = [img.image for img in reader.pages[0].images]
    if not images:
        raise ImageDecodeError("Aucune image trouvée dans la première page du PDF.")
    return max(images, key=lambda im: im.width * im.height).convert("RGB")


def _decode(image) -> list[str]:
    import zxingcpp

    results = zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode)
    return [r.text for r in results if r.valid and r.text]


def decode_qr_image(data: bytes, filename: str = "") -> list[str]:
    """Décode un ou plusieurs QR (pipeline de prétraitement borné). L'image n'est jamais stockée."""
    from PIL import ImageFilter, ImageOps

    image = _load_image(data, filename)
    if max(image.size) > 3000:
        image.thumbnail((3000, 3000))
    attempts = [lambda im: im, lambda im: ImageOps.grayscale(im),
                lambda im: ImageOps.autocontrast(ImageOps.grayscale(im), cutoff=2)]
    for prepare in attempts:
        texts = _decode(prepare(image))
        if texts:
            return list(dict.fromkeys(texts))
    gray = ImageOps.autocontrast(ImageOps.grayscale(image), cutoff=2)
    # Agrandissement des petites images + binarisation adaptative approchée.
    if max(gray.size) < 1200:
        scale = 1200 / max(gray.size)
        gray = gray.resize((int(gray.width * scale), int(gray.height * scale)))
    blurred = gray.filter(ImageFilter.GaussianBlur(radius=max(gray.size) / 60))
    from PIL import ImageChops

    binarized = ImageChops.subtract(gray, blurred, scale=1.0, offset=128).point(lambda p: 255 if p > 120 else 0)
    for candidate in (binarized, gray.filter(ImageFilter.SHARPEN)):
        for angle in (0, 90, 180, 270, 15, -15, 30, -30, 45):
            rotated = candidate.rotate(angle, expand=True, fillcolor=255) if angle else candidate
            texts = _decode(rotated)
            if texts:
                return list(dict.fromkeys(texts))
    return []


def verify_from_image(data: bytes, filename: str = "") -> tuple[str, VerificationResult | None, str]:
    """Retourne (état, résultat, message) pour l'interface."""
    try:
        texts = decode_qr_image(data, filename)
    except ImageDecodeError as error:
        return "error", None, str(error)
    if not texts:
        return "no_qr", None, "Aucun QR code détecté. Reprenez la photo plus près, bien éclairée et nette."
    if len(texts) > 1:
        return "multiple", None, "Plusieurs QR codes détectés : cadrez uniquement le QR de l'attestation."
    try:
        token = extract_token_from_qr(texts[0], allowed_bases=allowed_verification_bases())
    except QRContentError as error:
        return "unsupported", None, str(error)
    return "ok", verify_token(token, channel="upload"), ""
