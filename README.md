# Plateforme de publipostage d'attestations

Application Streamlit (interface en français) pour importer des personnes depuis Excel/CSV, concevoir des modèles
d'attestation dans un **Template Studio** visuel, prévisualiser à l'identique, générer des PDF par lot (Chromium) et
émettre des attestations **vérifiables par QR code** (lien, photo ou caméra), avec comptes, rôles et journal d'audit.

## Fonctionnalités
- **Comptes et rôles** : Administrateur (tout) et Opérateur (import, modèles personnels, génération, historique). Connexion par cookie sécurisé, invitations à usage unique, changement de mot de passe, verrouillage après échecs.
- **Template Studio** : 24 modèles originaux, éditeur visuel GrapesJS (blocs, champs, logo, signature, cachet, QR, calques, règles), import HTML/ZIP assaini avec rapport d'analyse, versions et restauration, favoris.
- **Rendu fidèle** : un même document HTML pour l'aperçu et le PDF, rendu par Chromium headless, polices embarquées, aucun accès réseau pendant le rendu.
- **Génération par lot** : numéros uniques `ATT-AAAA-NNNNNN`, ZIP, PDF regroupé, rapport d'erreurs, historique.
- **Vérification publique** `/verify` sans connexion ni donnée personnelle ; registre et révocation motivée.
- **Exploitation** : migrations Alembic avec sauvegarde préalable, sauvegarde/restauration, Docker Compose + Caddy (HTTPS automatique).

## Développement local
Prérequis : Python 3.12.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m playwright install chromium                   # moteur PDF
python -m scripts.db_upgrade                            # crée/migre data/attestations.db
python -m scripts.bootstrap_admin --email vous@exemple.org   # mot de passe saisi de façon masquée
uvicorn asgi:app --port 8501                            # Streamlit + /auth sur la même origine
```
Ouvrez `http://localhost:8501`. Les données de démonstration (personnes fictives) se chargent depuis la page
Importation en développement uniquement, ou via `python scripts/init_demo.py`.

Ressources front (déjà construites dans `static/`) : `cd frontend && npm ci && npm run build`.

## Tests
```bash
python -m pytest -q              # unitaires + intégration + rendu Chromium (≈ 10 s)
./scripts/run_e2e.sh             # parcours navigateur complets sur une instance jetable
```

## Production
Voir [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (VPS, DNS, TLS, amorçage de l'administrateur, sauvegardes, mise à jour)
et [docs/TECHNICAL_AUDIT.md](docs/TECHNICAL_AUDIT.md) (sécurité, choix techniques, limites).

## Modèles et variables
Les champs s'écrivent `{{NOM}}`, `{{PRENOM}}`, `{{CIN}}`, `{{SPECIALITE}}`, `{{ANNEE_UNIVERSITAIRE}}`,
`{{DATE_GENERATION}}`… ; toute colonne du tableur peut être associée dans l'onglet **Configuration**, ou remplacée
par une valeur fixe. La règle « Masquer le paragraphe si une valeur est manquante » reste disponible.
Les signatures et cachets ne sont intégrés qu'après confirmation de l'autorisation d'usage.
