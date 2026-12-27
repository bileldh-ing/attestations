"""Template Studio : bibliothèque, éditeur visuel, import HTML/ZIP, configuration, versions."""
from __future__ import annotations

import html as html_module
import json
from datetime import date

import streamlit as st

from components.grapes_editor import grapes_editor
from components.theme import empty_state, hero
from services import template_studio_service as studio
from services.assets import normalize_image, resolve_asset_path, save_normalized_image, template_asset_path
from services.data_service import get_data_for_template
from services.html_template_service import (
    RenderAssets,
    build_document,
    page_dimensions,
    template_source,
    variables_for,
)
from services.library_service import SAMPLE_VALUES, categories, get_library_template, list_library
from services.permissions import PermissionDenied, can
from services.render_service import RenderError, render_pdf, render_png
from services.session import require_page
from services.template_service import HIDE_MISSING_PARAGRAPHS_RULE, find_auto_mapping

principal = require_page("template.use")
is_admin = can(principal, "template.manage")

notice = st.session_state.pop("studio_notice", None)
if notice:
    st.success(notice, icon=":material/check_circle:")

hero("Des attestations à votre image", "Choisissez un modèle, personnalisez-le visuellement puis associez ses champs à vos données.",
     badge="Administrateur" if is_admin else "Opérateur")

all_templates = studio.list_templates(principal)
by_id = {t["id"]: t for t in all_templates}
selected_id = st.session_state.get("selected_template_id")
if selected_id not in by_id:
    selected_id = None
    st.session_state.selected_template_id = None
selected = by_id.get(selected_id)


def select_template(template_id: int) -> None:
    st.session_state.selected_template_id = template_id
    studio.mark_used(principal, template_id)


def run_action(fn, *args, success: str | None = None, **kwargs):
    try:
        result = fn(*args, **kwargs)
    except PermissionDenied as error:
        st.error(str(error), icon=":material/block:")
        return None
    except (ValueError, RenderError, FileNotFoundError) as error:
        st.error(str(error))
        return None
    if success:
        st.session_state.studio_notice = success
    return result


@st.dialog("Aperçu plein écran", width="large")
def fullscreen_preview(title: str, image_bytes: bytes | None = None, image_path=None) -> None:
    st.markdown(f"**{html_module.escape(title)}**")
    if image_path is not None:
        st.image(str(image_path), width="stretch")
    elif image_bytes:
        st.image(image_bytes, width="stretch")


@st.dialog("Supprimer le modèle")
def confirm_delete(template: dict) -> None:
    st.warning(f"Supprimer définitivement « {template['name']} » et ses versions ? Les attestations déjà émises restent vérifiables.")
    if st.button("Supprimer définitivement", type="primary", icon=":material/delete_forever:"):
        run_action(studio.delete_template, principal, template["id"], success="Modèle supprimé.")
        st.session_state.selected_template_id = None
        st.rerun()


if selected:
    st.info(f"Modèle actif : **{selected['name']}** · version {selected['version']} · "
            f"{'Studio' if selected['html'] else 'historique (texte riche)'}", icon=":material/check:")

tab_names = ["Bibliothèque", "Éditeur visuel", "Importer HTML / ZIP", "Configuration", "Versions"]
if st.session_state.pop("studio_goto_editor", False):
    st.session_state.studio_tab = "Éditeur visuel"
gallery_tab, editor_tab, import_tab, config_tab, versions_tab = st.tabs(tab_names, key="studio_tab", on_change="rerun")

# ===================================================================== gallery
if gallery_tab.open:
  with gallery_tab:
      f1, f2, f3 = st.columns([3, 2, 3])
      search = f1.text_input("Rechercher un modèle", icon=":material/search:", key="studio_search", placeholder="Nom, catégorie, mot-clé…")
      cat_options = ["Toutes", *sorted(set(categories()) | {t["category"] for t in all_templates if t["category"]})]
      category = f2.selectbox("Catégorie", cat_options, key="studio_category")
      view = f3.segmented_control("Afficher", ["Mes modèles", "Favoris", "Récents", "Bibliothèque"],
                                  default="Mes modèles" if all_templates else "Bibliothèque", required=True,
                                  key="studio_view")
      needle = search.strip().casefold()
      cat_filter = "" if category == "Toutes" else category

      if view == "Bibliothèque":
          items = [t for t in list_library()
                   if (not needle or needle in (t.name + " " + t.description + " " + " ".join(t.tags)).casefold())
                   and (not cat_filter or t.category == cat_filter)]
          st.caption(f"{len(items)} modèle(s) prêts à l'emploi — créations originales, imprimables en A4.")
          if not items:
              empty_state("Aucun modèle trouvé", "Modifiez la recherche ou la catégorie.")
          cols = st.columns(3)
          for index, item in enumerate(items):
              with cols[index % 3].container(border=True):
                  if item.thumbnail.exists():
                      st.image(str(item.thumbnail), width="stretch")
                  st.markdown(f"**{item.name}**")
                  st.caption(f"{item.category} · {'Paysage' if item.orientation == 'landscape' else 'Portrait'} · {item.description}")
                  b1, b2 = st.columns(2)
                  if b1.button("Aperçu", key=f"lib_prev_{item.slug}", icon=":material/fullscreen:", width="stretch"):
                      fullscreen_preview(item.name, image_path=item.thumbnail)
                  if is_admin and b2.button("Utiliser", key=f"lib_use_{item.slug}", type="primary", icon=":material/add:", width="stretch"):
                      new_id = run_action(studio.use_library_template, principal, item.slug,
                                          success=f"« {item.name} » ajouté à vos modèles. Personnalisez-le dans l'éditeur.")
                      if new_id:
                          select_template(new_id)
                          st.session_state.studio_goto_editor = True
                          st.rerun()
          if not is_admin:
              st.caption("Seul un administrateur peut ajouter un modèle de la bibliothèque aux modèles approuvés.")
      else:
          items = [t for t in all_templates
                   if (not needle or needle in (t["name"] + " " + (t["description"] or "") + " " + (t["category"] or "")).casefold())
                   and (not cat_filter or t["category"] == cat_filter)]
          if view == "Favoris":
              items = [t for t in items if t["favorite"]]
          elif view == "Récents":
              items = sorted([t for t in items if t["last_used_at"]], key=lambda t: t["last_used_at"], reverse=True)[:9]
          if not items:
              empty_state("Aucun modèle ici pour l'instant",
                          "Ouvrez l'onglet « Bibliothèque » pour partir d'un des 24 modèles professionnels." if is_admin
                          else "Demandez à un administrateur d'approuver un modèle.")
          cols = st.columns(3)
          for index, template in enumerate(items):
              with cols[index % 3].container(border=True):
                  thumb = studio.template_thumbnail(template)
                  if thumb:
                      st.image(str(thumb), width="stretch")
                  star = "★ " if template["favorite"] else ""
                  active = " · ✓ actif" if template["id"] == selected_id else ""
                  st.markdown(f"**{star}{html_module.escape(template['name'])}**")
                  st.caption(f"{template['category'] or 'Sans catégorie'} · v{template['version']}{active}")
                  a, b, c = st.columns(3)
                  if a.button("Choisir", key=f"sel_{template['id']}", type="primary", width="stretch"):
                      select_template(template["id"])
                      st.rerun()
                  if b.button("☆" if not template["favorite"] else "★", key=f"fav_{template['id']}", width="stretch",
                              help="Ajouter / retirer des favoris"):
                      studio.toggle_favorite(principal, template["id"])
                      st.rerun()
                  if thumb and c.button("⤢", key=f"full_{template['id']}", width="stretch", help="Aperçu plein écran"):
                      fullscreen_preview(template["name"], image_path=thumb)
                  if is_admin:
                      d1, d2 = st.columns(2)
                      if d1.button("Dupliquer", key=f"dup_{template['id']}", icon=":material/content_copy:", width="stretch"):
                          new_id = run_action(studio.duplicate_template, principal, template["id"], success="Copie créée.")
                          if new_id:
                              select_template(new_id)
                              st.rerun()
                      if d2.button("Supprimer", key=f"del_{template['id']}", icon=":material/delete:", width="stretch"):
                          confirm_delete(template)

# ====================================================================== editor
if editor_tab.open:
  with editor_tab:
      if not is_admin:
          st.info("L'édition des modèles est réservée aux administrateurs. Vous pouvez prévisualiser et configurer les modèles approuvés.")
      else:
          mode = st.radio("Point de départ", ["Modèle sélectionné", "Page vierge"], horizontal=True,
                          key=f"editor_mode_{selected_id}", index=0 if selected else 1)
          if mode == "Modèle sélectionné" and not selected:
              empty_state("Aucun modèle sélectionné", "Choisissez un modèle dans la bibliothèque ou partez d'une page vierge.")
          else:
              if mode == "Modèle sélectionné":
                  markup, css, page = template_source(selected)
                  if selected.get("draft_json"):
                      draft = json.loads(selected["draft_json"])
                      if st.toggle("Reprendre le brouillon enregistré automatiquement", value=True, key=f"use_draft_{selected_id}"):
                          markup, css, page = draft.get("html", markup), draft.get("css", css), draft.get("page", page)
                  name_default, editor_key = selected["name"], f"t{selected_id}-v{selected['version']}"
                  meta_c1, meta_c2 = st.columns(2)
                  name = meta_c1.text_input("Nom du modèle", value=name_default, key=f"ed_name_{selected_id}")
                  category_value = meta_c2.text_input("Catégorie", value=selected["category"] or "", key=f"ed_cat_{selected_id}")
              else:
                  markup, css, page = "", "", {"size": "A4", "orientation": "portrait"}
                  editor_key = "blank"
                  meta_c1, meta_c2 = st.columns(2)
                  name = meta_c1.text_input("Nom du nouveau modèle", value="Nouveau modèle", key="ed_name_blank")
                  category_value = meta_c2.text_input("Catégorie", value="Personnalisé", key="ed_cat_blank")
              df_for_vars = None
              data_sheets = st.session_state.get("data_sheets", {})
              if data_sheets:
                  df_for_vars = next(iter(data_sheets.values()))
              columns = [str(c).strip().upper().replace(" ", "_") for c in (df_for_vars.columns if df_for_vars is not None else [])]
              variables = list(dict.fromkeys([*variables_for(markup, css), *SAMPLE_VALUES.keys(), *columns]))
              sample = dict(SAMPLE_VALUES)
              if df_for_vars is not None and len(df_for_vars):
                  first = df_for_vars.iloc[0]
                  for col in df_for_vars.columns:
                      sample[str(col).strip().upper().replace(" ", "_")] = "" if first[col] is None else str(first[col])

              def handle_save(as_new: bool = False) -> None:
                  state = st.session_state.get("studio_editor", {})
                  payload = state.get("save_as" if as_new else "save")
                  if not payload:
                      return
                  target_id = None if (as_new or mode == "Page vierge") else selected_id
                  new_name = payload.get("name") if as_new else name
                  new_id = run_action(studio.save_studio_template, principal, template_id=target_id, name=new_name or "Modèle",
                                      html=payload["html"], css=payload["css"], page=payload["page"],
                                      category=category_value, description=(selected or {}).get("description", ""),
                                      note="Enregistré depuis l'éditeur visuel",
                                      success="Modèle enregistré (nouvelle version créée).")
                  if new_id:
                      st.session_state.selected_template_id = new_id

              def handle_draft() -> None:
                  payload = st.session_state.get("studio_editor", {}).get("draft")
                  if payload and mode == "Modèle sélectionné" and selected_id:
                      try:
                          studio.autosave_draft(principal, selected_id, payload)
                      except PermissionDenied:
                          pass

              grapes_editor(key="studio_editor", editor_key=editor_key, html=markup, css=css, page=page,
                            variables=variables, sample=sample, template_name=name,
                            autosave=mode == "Modèle sélectionné", on_save=lambda: handle_save(False),
                            on_save_as=lambda: handle_save(True), on_draft=handle_draft)
              st.caption("Astuce : glissez les blocs sur la page, déplacez-les librement (grille 5 mm optionnelle). "
                         "Ctrl+Z / Ctrl+Maj+Z pour annuler/rétablir, Ctrl+S pour enregistrer. Le brouillon est enregistré automatiquement.")
              if selected and mode == "Modèle sélectionné":
                  with st.expander("Rendu final Chromium (identique au PDF)", icon=":material/picture_as_pdf:"):
                      if st.button("Générer l'aperçu fidèle", key="studio_render_preview"):
                          document = build_document(markup, css, page, values=sample, row=sample, assets=RenderAssets(),
                                                    placeholders=True, title=selected["name"])
                          key = studio.asset_key_for(selected_id)
                          has = (studio.template_assets_root() / key / "files").is_dir()
                          try:
                              with st.spinner("Rendu Chromium…"):
                                  png = render_png(document, asset_key=key if has else None, width_px=1100,
                                                   page_mm=page_dimensions(page))
                                  pdf = render_pdf(document, asset_key=key if has else None, title=selected["name"])
                              left, right = st.columns(2)
                              left.image(png, caption="Aperçu navigateur (Chromium)", width="stretch")
                              with right:
                                  st.pdf(pdf, height=620)
                          except RenderError as error:
                              st.error(str(error))
                  st.download_button("Exporter le paquet du modèle (.zip)", data=studio.export_template_package(principal, selected_id),
                                     file_name=f"modele-{selected_id}.zip", mime="application/zip", icon=":material/download:")

# ====================================================================== import
if import_tab.open:
  with import_tab:
      if not is_admin:
          st.info("L'import de modèles est réservé aux administrateurs.")
      else:
          st.caption("Importez une attestation HTML existante (.html, .htm) ou un paquet .zip (HTML + CSS + images + polices). "
                     "Le document est analysé, assaini puis rendu par Chromium — exactement comme le PDF final.")
          upload = st.file_uploader("Fichier HTML ou ZIP", type=["html", "htm", "zip"], key="studio_import_upload")
          if upload is not None:
              cache_key = f"{upload.name}:{upload.size}"
              if st.session_state.get("import_cache_key") != cache_key:
                  try:
                      parsed, staging = studio.import_template_file(upload.getvalue(), upload.name)
                  except ValueError as error:
                      st.error(str(error))
                      st.stop()
                  st.session_state.import_cache_key = cache_key
                  st.session_state.import_result = (parsed, staging)
              parsed, staging = st.session_state.import_result
              report = parsed.report
              m1, m2, m3, m4 = st.columns(4)
              m1.metric("Format détecté", report.page_size or "A4", border=True)
              m2.metric("Orientation", "Paysage" if report.orientation == "landscape" else "Portrait", border=True)
              m3.metric("Variables", len(report.placeholders), border=True)
              m4.metric("Ressources", len(parsed.assets), border=True)
              with st.container(border=True):
                  st.markdown("**Rapport d'analyse**")
                  st.write(f"Titre : {report.title or '—'} · Styles intégrés : {report.inline_styles} · "
                           f"Feuilles liées : {', '.join(report.linked_styles) or 'aucune'}")
                  if report.page_rules:
                      st.write("Règles @page : " + " ; ".join(report.page_rules))
                  st.write("Variables détectées : " + (", ".join(f"`{{{{{v}}}}}`" for v in report.placeholders) or "aucune"))
                  if report.images:
                      st.write("Images référencées : " + ", ".join(report.images[:12]))
                  if report.fonts:
                      st.write("Polices locales : " + ", ".join(report.fonts))
                  if report.missing_assets:
                      st.warning("Ressources manquantes : " + ", ".join(report.missing_assets))
                  if report.external:
                      st.warning("Dépendances externes bloquées (non chargées au rendu) : " + ", ".join(report.external[:10]))
                  if report.removed:
                      st.error("Contenu dangereux ou non pris en charge retiré : " + ", ".join(dict.fromkeys(report.removed)))
                  if report.is_clean:
                      st.success("Aucun problème bloquant détecté.")
              if report.missing_assets:
                  with st.expander("Importer manuellement les ressources manquantes"):
                      missing = st.selectbox("Ressource", [a for a in report.missing_assets if not a.lower().startswith(("http", "//"))])
                      asset_file = st.file_uploader("Fichier correspondant", type=["png", "jpg", "jpeg", "webp", "gif", "svg", "woff", "woff2", "ttf", "otf"], key="missing_asset")
                      if missing and asset_file and st.button("Associer cette ressource"):
                          try:
                              studio.add_staging_asset(staging, missing, asset_file.getvalue())
                              report.missing_assets.remove(missing)
                              st.success("Ressource associée.")
                          except ValueError as error:
                              st.error(str(error))
              document = build_document(parsed.html, parsed.css, parsed.page, assets=RenderAssets(), placeholders=True,
                                        title=report.title or "Import")
              from services.render_service import ChromiumRenderer

              try:
                  with st.spinner("Rendu fidèle par Chromium (réseau bloqué)…"):
                      with ChromiumRenderer() as renderer:
                          png = renderer.png(document, asset_key=staging, width_px=1000, page_mm=page_dimensions(parsed.page))
                          pdf = renderer.pdf(document, asset_key=staging, title=report.title or "Import")
                          overflow = renderer.overflow_report(document, asset_key=staging)
                  if overflow:
                      st.warning("Débordements détectés : " + " · ".join(overflow))
                  left, right = st.columns(2)
                  left.image(png, caption="Aperçu navigateur (Chromium)", width="stretch")
                  with right:
                      st.pdf(pdf, height=600)
              except RenderError as error:
                  st.error(str(error))
              name = st.text_input("Nom du modèle importé", value=report.title or upload.name.rsplit(".", 1)[0], key="import_name")
              if st.button("Enregistrer comme nouveau modèle", type="primary", icon=":material/save:"):
                  new_id = run_action(studio.save_studio_template, principal, template_id=None, name=name, html=parsed.html,
                                      css=parsed.css, page=parsed.page, category="Importé",
                                      description=f"Importé depuis {upload.name}", staging_key=staging,
                                      source={"origin": "import", "filename": upload.name, "license": "à vérifier par l'importateur"},
                                      note="Import HTML", success="Modèle importé. Vous pouvez l'affiner dans l'éditeur visuel.")
                  if new_id:
                      st.session_state.selected_template_id = new_id
                      st.session_state.pop("import_cache_key", None)
                      st.rerun()

# =============================================================== configuration
if config_tab.open:
  with config_tab:
      if selected is None:
          empty_state("Aucun modèle sélectionné", "Choisissez un modèle pour associer ses variables à vos données.")
      else:
          template = selected
          settings = json.loads(template["settings_json"] or "{}")
          st.subheader(f"Configuration de « {template['name']} »", anchor=False)
          if is_admin:
              with st.expander("Code qualité, signature et cachet officiels", icon=":material/verified_user:"):
                  quality_code = st.text_input("Code qualité (affiché verticalement en bas à droite du PDF)",
                                               value=settings.get("quality_code", ""), key=f"quality_{selected_id}")
                  authorized = st.checkbox("Je confirme être autorisé à utiliser la signature et le cachet officiels de ce modèle.",
                                           value=bool(settings.get("authorized_assets", False)), key=f"auth_{selected_id}")
                  sig_up = stamp_up = None
                  if authorized:
                      c1, c2 = st.columns(2)
                      for column, kind, label in ((c1, "signature", "Signature scannée"), (c2, "stamp", "Cachet officiel")):
                          current = resolve_asset_path(settings.get(f"{kind}_path"))
                          if current and current.is_file():
                              column.image(str(current), width=170)
                      sig_up = c1.file_uploader("Signature scannée (PNG/JPG, 5 Mo max.)", type=["png", "jpg", "jpeg"], key=f"sig_{selected_id}")
                      stamp_up = c2.file_uploader("Cachet officiel (PNG/JPG, 5 Mo max.)", type=["png", "jpg", "jpeg"], key=f"stamp_{selected_id}")
                  if st.button("Enregistrer ces réglages", key=f"save_assets_{selected_id}", icon=":material/save:"):
                      updates = {"quality_code": quality_code.strip(), "authorized_assets": authorized}
                      try:
                          for kind, upload in (("signature", sig_up), ("stamp", stamp_up)):
                              if upload is not None:
                                  path = template_asset_path(selected_id, kind)
                                  save_normalized_image(normalize_image(upload.getvalue()), path)
                                  updates[f"{kind}_path"] = str(path)
                          if not authorized:
                              updates.update({"signature_path": None, "stamp_path": None})
                      except ValueError as error:
                          st.error(str(error))
                      else:
                          run_action(studio.save_template_settings, principal, selected_id, updates,
                                     success="Réglages officiels enregistrés.")
                          st.rerun()
          try:
              df = get_data_for_template(st.session_state.get("data_sheets", {}), template["name"], st.session_state.get("data_df"))
          except ValueError as error:
              st.error(str(error))
              df = None
          markup, css, _page = template_source(template)
          variables = [v for v in variables_for(markup, css) if v not in {"NUMERO_ATTESTATION", "CODE_QUALITE"}]
          if df is None:
              sheet_names = ", ".join(st.session_state.get("data_sheets", {}))
              st.warning(f"Importez les données avant d'associer les variables. Feuilles disponibles : {sheet_names or 'aucune'}.")
              if st.button("Aller à l'importation", icon=":material/upload_file:"):
                  st.switch_page("app_pages/import_data.py")
          else:
              st.caption("Associez chaque variable à une colonne ou à une valeur fixe. Les variables sont détectées dans le HTML et le CSS du modèle.")
              columns = list(df.columns)
              saved_mappings = settings.get("mappings", {})
              saved_fixed = settings.get("fixed_values", {})
              mappings, fixed_values = {}, {}
              for variable in variables:
                  left, right = st.columns([1, 2])
                  left.markdown(f"`{{{{{variable}}}}}`")
                  options = ["Valeur fixe", "Non associé", *columns]
                  previous = ("Valeur fixe" if variable in saved_fixed
                              else saved_mappings.get(variable) if saved_mappings.get(variable) in columns
                              else find_auto_mapping(variable, columns))
                  if previous not in options:
                      previous = "Non associé"
                  choice = right.selectbox(f"Source de {variable}", options, index=options.index(previous),
                                           key=f"mapping_{selected_id}_{variable}", label_visibility="collapsed")
                  if choice == "Valeur fixe":
                      fixed_values[variable] = right.text_input(f"Valeur fixe pour {variable}", value=saved_fixed.get(variable, ""),
                                                                key=f"fixed_{selected_id}_{variable}", label_visibility="collapsed")
                  elif choice != "Non associé":
                      mappings[variable] = choice
              st.subheader("Règles", anchor=False)
              rule_options = [HIDE_MISSING_PARAGRAPHS_RULE, "Conserver vide", "Afficher « Non renseigné »", "Afficher « — »"]
              saved_rule = settings.get("missing_rule", HIDE_MISSING_PARAGRAPHS_RULE)
              missing_rule = st.selectbox("Valeur manquante", rule_options,
                                          index=rule_options.index(saved_rule) if saved_rule in rule_options else 0,
                                          key=f"mapping_missing_rule_{selected_id}")
              r1, r2 = st.columns(2)
              generation_date = r1.date_input("Date de génération", value=date.today(), key=f"mapping_generation_date_{selected_id}",
                                              format="DD/MM/YYYY")
              place = r2.text_input("Lieu", value=saved_fixed.get("LIEU", "Sousse"), key=f"mapping_generation_place_{selected_id}")
              fixed_values.setdefault("DATE_GENERATION", generation_date.strftime("%d/%m/%Y"))
              fixed_values.setdefault("LIEU", place)
              unmapped = [v for v in variables if v not in mappings and v not in fixed_values]
              if unmapped:
                  st.warning("Variables non associées : " + ", ".join(f"`{{{{{v}}}}}`" for v in unmapped))
              else:
                  st.success("Toutes les variables sont associées.")
              if st.button("Sauvegarder la configuration", icon=":material/save:", type="primary", key=f"save_configuration_{selected_id}"):
                  try:
                      studio.save_template_settings(principal, selected_id, {"mappings": mappings, "fixed_values": fixed_values,
                                                                             "missing_rule": missing_rule})
                      st.success("Configuration adaptée aux données enregistrée.")
                  except (PermissionDenied, ValueError) as error:
                      st.error(str(error))
              st.session_state.field_mappings = mappings
              st.session_state.fixed_values = fixed_values
              st.session_state.missing_rule = missing_rule

# ==================================================================== versions
if versions_tab.open:
  with versions_tab:
      if selected is None:
          empty_state("Aucun modèle sélectionné", "L'historique des versions apparaît ici.")
      else:
          versions = studio.list_versions(principal, selected_id)
          st.caption("Chaque enregistrement du contenu crée une version. Restaurer crée une nouvelle version (rien n'est perdu).")
          for version in versions:
              with st.container(border=True):
                  c1, c2, c3 = st.columns([1, 4, 2])
                  c1.markdown(f"**v{version['version']}**")
                  c2.markdown(f"{html_module.escape(version['name'])}  \n:gray[{version['note'] or '—'} · {version['created_at']:%d/%m/%Y %H:%M}]")
                  if is_admin and version["version"] != selected["version"]:
                      if c3.button("Restaurer", key=f"restore_{version['version']}", icon=":material/history:"):
                          if run_action(studio.restore_version, principal, selected_id, version["version"],
                                        success=f"Version {version['version']} restaurée.") is not None:
                              st.rerun()
                  elif version["version"] == selected["version"]:
                      c3.markdown(":blue-badge[Version actuelle]")
