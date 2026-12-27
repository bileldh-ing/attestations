"""Pipeline HTML/CSS des modèles : assainissement, analyse, assemblage du document final.

Source de vérité unique : ``build_document()`` produit le HTML complet utilisé à la
fois pour l'aperçu (capture PNG Chromium) et pour le PDF (Chromium ``page.pdf``).

Sécurité : le HTML importé est non fiable. Il est assaini par ``nh3`` (liste
blanche de balises/attributs), le CSS est traité séparément par ``tinycss2``
(liste blanche de règles @, URL locales uniquement, pas d'expressions).
"""
from __future__ import annotations

import base64
import html as html_module
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import nh3
import tinycss2

import config as app_config
from services.template_service import (
    HIDE_MISSING_PARAGRAPHS_RULE,
    apply_conditions,
    extract_variables,
    render_template,
    sanitize_template_html,
)

ASSET_HOST = "http://assets.local"
FONT_BASE_RENDER = f"{ASSET_HOST}/fonts"
FONT_BASE_EDITOR = "/app/static/fonts"
FONTS_TEMPLATE = app_config.BASE_DIR / "static" / "fonts" / "fonts.template.css"

PAGE_SIZES_MM = {
    "A4": (210, 297),
    "A5": (148, 210),
    "Letter": (215.9, 279.4),
}
SPECIAL_IMAGES = ("logo", "signature", "stamp", "qr")
SYSTEM_VARIABLES = {"NUMERO_ATTESTATION", "DATE_GENERATION", "CODE_QUALITE"}

ALLOWED_TAGS = {
    "a", "abbr", "article", "aside", "b", "blockquote", "br", "caption", "center", "cite", "code", "col",
    "colgroup", "dd", "del", "div", "dl", "dt", "em", "figcaption", "figure", "footer", "h1", "h2", "h3",
    "h4", "h5", "h6", "header", "hr", "i", "img", "ins", "li", "main", "mark", "ol", "p", "pre", "q", "s",
    "section", "small", "span", "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead",
    "time", "tr", "u", "ul",
}
GENERIC_ATTRS = {"class", "id", "style", "title", "dir", "lang", "role", "data-att", "data-fit", "data-lock",
                 "aria-label", "aria-hidden"}
ALLOWED_ATTRS = {
    "img": {"src", "alt", "width", "height", "loading"},
    "td": {"colspan", "rowspan", "align", "valign"},
    "th": {"colspan", "rowspan", "align", "valign", "scope"},
    "col": {"span", "width"}, "colgroup": {"span"},
    "table": {"cellpadding", "cellspacing", "border", "width"},
    "time": {"datetime"},
    "ol": {"start", "type"},
    "a": set(),  # liens neutralisés (aucun href conservé dans un document imprimé)
}
FORBIDDEN_CONTENT_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "select",
                          "textarea", "noscript", "template", "svg", "math", "video", "audio", "canvas",
                          "frame", "frameset", "applet", "base", "link", "meta", "title", "head"}
IMAGE_DATA_RE = re.compile(r"^data:image/(png|jpe?g|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=\s]+$", re.I)
FONT_DATA_RE = re.compile(r"^data:(font/(woff2?|ttf|otf)|application/(font-woff2?|x-font-ttf|octet-stream));base64,", re.I)
ALLOWED_AT_RULES = {"page", "media", "font-face", "supports", "keyframes"}
FORBIDDEN_PROPERTIES = {"behavior", "-moz-binding", "-ms-behavior"}
ALLOWED_ASSET_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".woff", ".woff2", ".ttf", ".otf", ".css"}


# ---------------------------------------------------------------- URL rules

def classify_url(url: str) -> str:
    """``data`` | ``local`` | ``external`` | ``dangerous``."""
    value = (url or "").strip().strip("'\"")
    lowered = value.lower().replace("\\", "/")
    if not value:
        return "local"
    if lowered.startswith(("javascript:", "vbscript:", "file:", "blob:")):
        return "dangerous"
    if lowered.startswith("data:"):
        return "data" if (IMAGE_DATA_RE.match(value) or FONT_DATA_RE.match(value)) else "dangerous"
    if re.match(r"^[a-z][a-z0-9+.-]*:", lowered) or lowered.startswith("//"):
        return "external"
    if lowered.startswith("/") or ".." in lowered.split("/") or lowered.startswith("~"):
        return "dangerous"
    return "local"


# ------------------------------------------------------------- CSS sanitize

@dataclass
class CSSReport:
    removed: list[str] = field(default_factory=list)
    external: list[str] = field(default_factory=list)
    local_urls: list[str] = field(default_factory=list)
    page_rules: list[str] = field(default_factory=list)


def _sanitize_tokens(tokens, report: CSSReport) -> tuple[list, bool]:
    """Filtre les valeurs : url() locales/data uniquement, aucune expression()."""
    out = []
    for token in tokens:
        if token.type in {"bad-url", "bad-string", "error"}:
            report.removed.append("url() invalide")
            return [], False
        if token.type == "url":
            kind = classify_url(token.value)
            if kind in {"local", "data"}:
                if kind == "local" and token.value:
                    report.local_urls.append(token.value)
                out.append(token)
            else:
                (report.external if kind == "external" else report.removed).append(f"url({token.value[:80]})")
                return [], False
        elif token.type == "function":
            name = token.lower_name
            if name in {"expression", "url", "image-set", "-webkit-image-set"}:
                if name == "url":
                    arg = tinycss2.serialize(token.arguments).strip().strip("'\"")
                    kind = classify_url(arg)
                    if kind in {"local", "data"}:
                        if kind == "local" and arg:
                            report.local_urls.append(arg)
                        out.append(token)
                        continue
                    (report.external if kind == "external" else report.removed).append(f"url({arg[:80]})")
                    return [], False
                report.removed.append(f"{name}()")
                return [], False
            args, ok = _sanitize_tokens(token.arguments, report)
            if not ok:
                return [], False
            out.append(token)
        else:
            out.append(token)
    return out, True


def _sanitize_declarations(content, report: CSSReport) -> str:
    parts = []
    for decl in tinycss2.parse_declaration_list(content, skip_whitespace=True, skip_comments=True):
        if decl.type != "declaration":
            continue
        name = decl.lower_name
        if name in FORBIDDEN_PROPERTIES or name.startswith("-o-link"):
            report.removed.append(name)
            continue
        value_tokens, ok = _sanitize_tokens(decl.value, report)
        if not ok:
            continue
        value = tinycss2.serialize(value_tokens).strip()
        if "javascript:" in value.lower() or "expression(" in value.lower():
            report.removed.append(name)
            continue
        parts.append(f"{decl.name}: {value}{' !important' if decl.important else ''}")
    return "; ".join(parts)


def sanitize_css(css: str, report: CSSReport | None = None) -> str:
    report = report if report is not None else CSSReport()
    rules = tinycss2.parse_stylesheet(css or "", skip_whitespace=True, skip_comments=True)
    return _serialize_rules(rules, report).strip()


def _serialize_rules(rules, report: CSSReport) -> str:
    output = []
    for rule in rules:
        if rule.type == "qualified-rule":
            prelude = tinycss2.serialize(rule.prelude).strip()
            if "<" in prelude or "\\" in prelude:
                report.removed.append("sélecteur suspect")
                continue
            body = _sanitize_declarations(rule.content, report)
            if body:
                output.append(f"{prelude} {{ {body}; }}")
        elif rule.type == "at-rule":
            name = rule.lower_at_keyword
            prelude = tinycss2.serialize(rule.prelude).strip()
            if name not in ALLOWED_AT_RULES:
                report.removed.append(f"@{name}")
                if name == "import":
                    report.external.append(f"@import {prelude[:80]}")
                continue
            if rule.content is None:
                continue
            if name == "page":
                body = _sanitize_declarations(rule.content, report)
                report.page_rules.append(f"@page {prelude} {{ {body} }}".replace("  ", " "))
                output.append(f"@page {prelude} {{ {body}; }}")
            elif name in {"font-face"}:
                body = _sanitize_declarations(rule.content, report)
                if "src" in body:
                    output.append(f"@font-face {{ {body}; }}")
            elif name == "keyframes":
                continue  # animations inutiles à l'impression
            else:
                inner = tinycss2.parse_rule_list(rule.content, skip_whitespace=True, skip_comments=True)
                output.append(f"@{name} {prelude} {{\n{_serialize_rules(inner, report)}\n}}")
    return "\n".join(output)


# ------------------------------------------------------------ HTML sanitize

def _attribute_filter(css_report: CSSReport):
    def _filter(tag: str, attr: str, value: str) -> str | None:
        if attr == "style":
            cleaned = _sanitize_declarations(value, css_report)
            return cleaned or None
        if attr == "src":
            kind = classify_url(value)
            if kind == "local" or (kind == "data" and IMAGE_DATA_RE.match(value.strip())):
                return value
            (css_report.external if kind == "external" else css_report.removed).append(f"src={value[:80]}")
            return None
        if attr == "data-att" and value not in SPECIAL_IMAGES + ("quality", "serial"):
            return None
        return value

    return _filter


def sanitize_html(markup: str, css_report: CSSReport | None = None) -> str:
    css_report = css_report if css_report is not None else CSSReport()
    attributes = {tag: set(attrs) | GENERIC_ATTRS for tag, attrs in ALLOWED_ATTRS.items()}
    attributes["*"] = GENERIC_ATTRS
    return nh3.clean(
        markup or "",
        tags=ALLOWED_TAGS,
        clean_content_tags=FORBIDDEN_CONTENT_TAGS - {"head"},
        attributes=attributes,
        attribute_filter=_attribute_filter(css_report),
        url_schemes={"data"},
        link_rel=None,
        strip_comments=True,
        generic_attribute_prefixes=set(),
    ).strip()


# --------------------------------------------------------------- page setup

def page_dimensions(page: dict[str, Any] | None) -> tuple[float, float]:
    page = page or {}
    if page.get("size") == "custom":
        width, height = float(page.get("width_mm", 210)), float(page.get("height_mm", 297))
    else:
        width, height = PAGE_SIZES_MM.get(page.get("size", "A4"), PAGE_SIZES_MM["A4"])
    if page.get("orientation") == "landscape" and width < height:
        width, height = height, width
    width = min(max(width, 50.0), 1000.0)
    height = min(max(height, 50.0), 1000.0)
    return width, height


def fonts_css(base: str) -> str:
    if not FONTS_TEMPLATE.exists():
        return ""
    return FONTS_TEMPLATE.read_text(encoding="utf-8").replace("__FONT_BASE__", base)


# ------------------------------------------------------------ legacy layout

LEGACY_CSS = """
.att-legacy { position:relative; width:100%; height:100%; box-sizing:border-box; padding:50mm 20mm 42mm;
  font-family:'Source Sans 3', 'DejaVu Sans', sans-serif; font-size:11pt; line-height:1.45; color:#111; }
.att-legacy h1 { font-size:18pt; text-align:center; margin:0 0 6mm; letter-spacing:.02em; }
.att-legacy h2 { font-size:15pt; } .att-legacy h3 { font-size:13pt; }
.att-legacy p { margin:0 0 3mm; text-align:justify; }
.att-legacy .att-logo { position:absolute; left:20mm; top:14mm; width:45mm; height:20mm; object-fit:contain; object-position:left center; }
.att-legacy .att-serial { position:absolute; right:20mm; top:14mm; font-size:8pt; }
.att-legacy .att-qr { position:absolute; left:20mm; bottom:10mm; width:24mm; height:24mm; }
.att-legacy .att-signature { position:absolute; left:88mm; bottom:12mm; width:42mm; height:26mm; object-fit:contain; }
.att-legacy .att-stamp { position:absolute; left:145mm; bottom:12mm; width:26mm; height:26mm; object-fit:contain; }
"""


def legacy_to_studio(content: str) -> tuple[str, str]:
    """Convertit un modèle historique (texte riche) en HTML/CSS Studio éditable."""
    body = sanitize_template_html(content)
    markup = (
        '<div class="att-legacy">'
        '<img data-att="logo" class="att-logo" alt="Logo">'
        '<div class="att-serial">N° {{NUMERO_ATTESTATION}}</div>'
        f'<div class="att-body">{body}</div>'
        '<img data-att="qr" class="att-qr" alt="QR de vérification">'
        '<img data-att="signature" class="att-signature" alt="Signature">'
        '<img data-att="stamp" class="att-stamp" alt="Cachet">'
        "</div>"
    )
    return markup, LEGACY_CSS.strip()


def template_source(template: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """(html, css, page) d'un modèle, en convertissant au besoin un modèle historique."""
    page = json.loads(template.get("page_json") or "{}") or {"size": "A4", "orientation": "portrait"}
    if template.get("html"):
        return template["html"], template.get("css") or "", page
    markup, css = legacy_to_studio(template.get("content") or "")
    return markup, css, page


# --------------------------------------------------------- document builder

PLACEHOLDER_SVG = {
    "logo": "Logo", "signature": "Signature", "stamp": "Cachet", "qr": "QR",
}


def placeholder_image(kind: str) -> str:
    label = PLACEHOLDER_SVG.get(kind, kind)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="120" viewBox="0 0 240 120">'
           f'<rect x="1" y="1" width="238" height="118" rx="10" fill="#edf3f8" stroke="#1769aa" stroke-dasharray="6 4"/>'
           f'<text x="120" y="68" font-family="sans-serif" font-size="22" fill="#1769aa" text-anchor="middle">{label}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def image_data_uri(path: Path | None = None, png: bytes | None = None) -> str | None:
    if png is None and path is not None and path.is_file():
        png = path.read_bytes()
    if not png:
        return None
    mime = "image/png"
    if png[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(png).decode()


_SPECIAL_IMG_RE = re.compile(r"<img\b([^>]*?)\bdata-att=\"(logo|signature|stamp|qr)\"([^>]*)>", re.I)
_SRC_RE = re.compile(r"\ssrc=\"[^\"]*\"", re.I)


def _inject_special_images(markup: str, images: dict[str, str | None], *, placeholders: bool) -> str:
    def replace(match: re.Match) -> str:
        before, kind, after = match.group(1), match.group(2).lower(), match.group(3)
        attrs = _SRC_RE.sub("", before + after)
        src = images.get(kind) or (placeholder_image(kind) if placeholders else None)
        if not src:
            # Emplacement conservé (mise en page stable) mais invisible.
            return f'<img{attrs.rstrip("/")} data-att="{kind}" style="visibility:hidden" alt="">'
        return f'<img{attrs.rstrip("/")} data-att="{kind}" src="{src}">'

    return _SPECIAL_IMG_RE.sub(replace, markup)


def strip_special_image_sources(markup: str) -> str:
    """Retire l'attribut src des emplacements spéciaux (remplis au rendu)."""
    def replace(match: re.Match) -> str:
        attrs = _SRC_RE.sub("", match.group(1) + match.group(3))
        return f'<img{attrs.rstrip("/")} data-att="{match.group(2).lower()}">'

    return _SPECIAL_IMG_RE.sub(replace, markup)


FIT_SCRIPT = """
(() => {
  const fit = (el) => {
    const min = parseFloat(el.dataset.fitMin || '8');
    let size = parseFloat(getComputedStyle(el).fontSize);
    let guard = 60;
    while (guard-- > 0 && size > min && (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1)) {
      size -= 0.5; el.style.fontSize = size + 'px';
    }
  };
  document.querySelectorAll('[data-fit]').forEach(fit);
  window.__attReady = true;
})();
"""


@dataclass
class RenderAssets:
    logo: Path | None = None
    signature: Path | None = None
    stamp: Path | None = None
    qr_png: bytes | None = None
    quality_code: str = ""


def _csp(font_base: str) -> str:
    """Politique stricte : aucune requête réseau hors ressources locales (défense en profondeur)."""
    sources = "'self' data: " + ASSET_HOST
    return (f"default-src 'none'; img-src {sources}; font-src {sources}; style-src 'unsafe-inline' {sources}; "
            "script-src 'unsafe-inline'; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'")


def build_document(markup: str, css: str, page: dict[str, Any] | None, *, values: dict[str, str] | None = None,
                   row: dict[str, Any] | None = None, assets: RenderAssets | None = None,
                   missing_rule: str = "", placeholders: bool = False, font_base: str = FONT_BASE_RENDER,
                   title: str = "Attestation") -> str:
    """Assemble le document final (HTML complet) — identique pour aperçu et PDF."""
    assets = assets or RenderAssets()
    values = dict(values or {})
    css_report = CSSReport()
    safe_markup = sanitize_html(markup, css_report)
    safe_css = sanitize_css(css, css_report)
    if row is not None:
        safe_markup = apply_conditions(safe_markup, row)
    if assets.quality_code and "CODE_QUALITE" not in values:
        values["CODE_QUALITE"] = assets.quality_code
    if values or row is not None:
        safe_markup = render_template(safe_markup, values,
                                      hide_missing_paragraphs=missing_rule == HIDE_MISSING_PARAGRAPHS_RULE)
    images = {
        "logo": image_data_uri(assets.logo), "signature": image_data_uri(assets.signature),
        "stamp": image_data_uri(assets.stamp), "qr": image_data_uri(png=assets.qr_png),
    }
    safe_markup = _inject_special_images(safe_markup, images, placeholders=placeholders)
    width, height = page_dimensions(page)
    quality = ""
    if assets.quality_code and 'data-att="quality"' not in safe_markup:
        quality = (f'<div data-att="quality" style="position:absolute; right:6mm; bottom:12mm; '
                   f'transform-origin:right bottom; transform:rotate(-90deg) translateX(100%); font-size:7pt; '
                   f'color:#333; white-space:nowrap;">{html_module.escape(assets.quality_code)}</div>')
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{_csp(font_base)}"><title>{html_module.escape(title)}</title>
<style>{fonts_css(font_base)}</style>
<style>
@page {{ size: {width}mm {height}mm; margin: 0; }}
html, body {{ margin:0; padding:0; }}
body {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.att-page {{ position:relative; width:{width}mm; height:{height}mm; overflow:hidden; box-sizing:border-box; }}
.att-page *, .att-page *::before, .att-page *::after {{ box-sizing:border-box; }}
.att-page img {{ max-width:100%; }}
[data-fit] {{ overflow:hidden; overflow-wrap:anywhere; }}
</style>
<style>{safe_css}</style>
</head><body><div class="att-page">{safe_markup}{quality}</div>
<script>{FIT_SCRIPT}</script>
</body></html>"""


# ------------------------------------------------------------- analysis

@dataclass
class AnalysisReport:
    title: str = ""
    page_size: str = ""
    orientation: str = ""
    page_rules: list[str] = field(default_factory=list)
    inline_styles: int = 0
    linked_styles: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    fonts: list[str] = field(default_factory=list)
    placeholders: list[str] = field(default_factory=list)
    missing_assets: list[str] = field(default_factory=list)
    external: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    overflow: list[str] = field(default_factory=list)

    @property
    def is_clean(self) -> bool:
        return not (self.missing_assets or self.external or self.removed)


_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.I | re.S)
_LINK_RE = re.compile(r"<link\b[^>]*>", re.I)
_HREF_RE = re.compile(r"href\s*=\s*([\"'])(.*?)\1", re.I)
_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title\s*>", re.I | re.S)
_BODY_RE = re.compile(r"<body\b([^>]*)>(.*?)</body\s*>", re.I | re.S)
_IMG_SRC_RE = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*([\"'])(.*?)\1", re.I | re.S)
_DANGER_PATTERNS = [
    (re.compile(r"<script\b", re.I), "balise <script>"),
    (re.compile(r"\son[a-z]+\s*=", re.I), "gestionnaire d'événement inline (onclick…)"),
    (re.compile(r"javascript:", re.I), "URL javascript:"),
    (re.compile(r"<iframe\b", re.I), "balise <iframe>"),
    (re.compile(r"<(object|embed)\b", re.I), "balise <object>/<embed>"),
    (re.compile(r"<form\b", re.I), "formulaire"),
    (re.compile(r"<svg\b", re.I), "SVG inline (retiré ; utilisez une image .svg)"),
    (re.compile(r"<base\b", re.I), "balise <base>"),
]


@dataclass
class ParsedTemplate:
    html: str
    css: str
    page: dict[str, Any]
    report: AnalysisReport
    assets: dict[str, bytes] = field(default_factory=dict)


def _detect_page(css: str) -> tuple[dict[str, Any], str, str]:
    match = re.search(r"@page[^{]*\{[^}]*size\s*:\s*([^;}]+)", css or "", re.I)
    page: dict[str, Any] = {"size": "A4", "orientation": "portrait"}
    label = "A4 (par défaut)"
    if match:
        value = match.group(1).strip().lower()
        label = value
        tokens = value.split()
        if "landscape" in tokens:
            page["orientation"] = "landscape"
        for name in PAGE_SIZES_MM:
            if name.lower() in tokens:
                page["size"] = name
        dims = re.findall(r"([\d.]+)\s*(mm|cm|in)", value)
        if len(dims) == 2:
            factor = {"mm": 1, "cm": 10, "in": 25.4}
            w, h = (float(n) * factor[u] for n, u in dims)
            page = {"size": "custom", "width_mm": round(w, 1), "height_mm": round(h, 1),
                    "orientation": "landscape" if w > h else "portrait"}
    return page, label, page["orientation"]


def parse_html_document(source: str, *, available_files: dict[str, bytes] | None = None) -> ParsedTemplate:
    """Analyse et assainit un document HTML importé (fichier seul ou extrait d'un ZIP)."""
    available_files = available_files or {}
    report = AnalysisReport()
    title_match = _TITLE_RE.search(source)
    report.title = html_module.unescape(title_match.group(1).strip()) if title_match else ""
    for pattern, label in _DANGER_PATTERNS:
        if pattern.search(source):
            report.removed.append(label)

    css_chunks = []
    for match in _STYLE_BLOCK_RE.finditer(source):
        report.inline_styles += 1
        css_chunks.append(match.group(1))
    for link in _LINK_RE.findall(source):
        if "stylesheet" not in link.lower():
            continue
        href_match = _HREF_RE.search(link)
        if not href_match:
            continue
        href = href_match.group(2).strip()
        report.linked_styles.append(href)
        kind = classify_url(href)
        if kind == "external":
            report.external.append(href)
        elif kind == "local":
            key = _normalize_rel(href)
            if key in available_files:
                css_chunks.append(available_files[key].decode("utf-8", errors="replace"))
            else:
                report.missing_assets.append(href)
        else:
            report.removed.append(f"feuille de style {href[:60]}")

    body_match = _BODY_RE.search(source)
    body = body_match.group(2) if body_match else source
    # Retire head/style du corps éventuellement fournis sans <body>
    body = _STYLE_BLOCK_RE.sub("", body)
    raw_css = "\n".join(css_chunks)

    css_report = CSSReport()
    safe_css = sanitize_css(raw_css, css_report)
    safe_html = sanitize_html(body, css_report)

    page, label, orientation = _detect_page(raw_css)
    report.page_size, report.orientation = label, orientation
    report.page_rules = css_report.page_rules
    report.external += css_report.external
    report.removed += [r for r in css_report.removed if r not in report.removed]
    report.placeholders = extract_variables(safe_html + safe_css)

    referenced = set(css_report.local_urls)
    for _q, src in _IMG_SRC_RE.findall(body):
        report.images.append(src[:120])
        kind = classify_url(src)
        if kind == "local" and src:
            referenced.add(src)
        elif kind == "external":
            report.external.append(src[:200])
    assets: dict[str, bytes] = {}
    for ref in sorted(referenced):
        key = _normalize_rel(ref)
        suffix = Path(key).suffix.lower()
        if suffix in {".woff", ".woff2", ".ttf", ".otf"}:
            report.fonts.append(ref)
        if key in available_files and suffix in ALLOWED_ASSET_SUFFIXES - {".css"}:
            assets[key] = available_files[key]
        elif key not in available_files:
            report.missing_assets.append(ref)
    report.missing_assets = sorted(set(report.missing_assets))
    report.external = sorted(set(report.external))
    if report.external:
        # Les ressources distantes ne sont jamais chargées : on les retire du balisage.
        safe_html = _strip_external_sources(safe_html)
    return ParsedTemplate(html=safe_html, css=safe_css, page=page, report=report, assets=assets)


def _strip_external_sources(markup: str) -> str:
    def replace(match: re.Match) -> str:
        return match.group(0) if classify_url(match.group(3)) != "external" else f"{match.group(1)}{match.group(2)}{match.group(2)}"
    return re.sub(r"""(\bsrc\s*=\s*)(["'])(.*?)\2""", replace, markup, flags=re.I | re.S)


def _normalize_rel(path: str) -> str:
    path = path.split("#", 1)[0].split("?", 1)[0].strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def variables_for(markup: str, css: str = "") -> list[str]:
    return [v for v in extract_variables(markup + css)]
