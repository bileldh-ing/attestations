# Audit technique — Publipostage d'attestations

Date : 27/12/2026 · Base auditée : commit `baseline` (archive `Publipostage-attestations-main`), 24 tests verts.
L'audit a été conduit au début de la mise à niveau ; ce document consigne les constats initiaux puis, pour chacun,
la correction livrée et la façon dont elle est vérifiée.

## 1. État initial

| Domaine | Constat initial | Gravité |
|---|---|---|
| Accès | Aucune authentification : toute personne atteignant le port 8501 pouvait importer des données, générer et modifier les paramètres. | Critique |
| Vérification | `issued_attestations.verification_token` stocké **en clair** ; une fuite de la base permettait de forger des URL valides. | Élevée |
| Base de données | SQLite créé à la racine de l'application par `CREATE TABLE IF NOT EXISTS`, sans migrations ni sauvegarde ; connexions ouvertes/fermées à chaque appel. | Élevée |
| Déploiement | `Dockerfile` exécutait `scripts/init_demo.py` (données de démonstration en production), conteneur root, port 8501 exposé directement, pas de TLS. | Élevée |
| Rendu | Aperçu HTML (Streamlit) et PDF ReportLab produits par deux moteurs différents → écarts de mise en page ; pas de polices embarquées cohérentes. | Moyenne |
| Modèles | Assainissement HTML par expressions régulières ; pas d'import ZIP, pas de versions, 3 modèles de démonstration. | Moyenne |
| Vérification publique | Saisie d'URL seulement ; pas de lecture de QR par photo ni caméra ; URL de base non testée avant activation. | Moyenne |
| Concurrence | Numéros de série calculés par `MAX()+1` sans transaction exclusive. | Moyenne |
| Tests | `pytest` nécessitait `PYTHONPATH` ; aucun test d'intégration, de sécurité ou navigateur. | Faible |
| Secrets | Un mot de passe administrateur partagé en clair dans les échanges : considéré **compromis**. | Critique |

## 2. Corrections livrées

### Données et migrations
- SQLAlchemy 2.x (`database/models.py`, `database/engine.py`) : PRAGMA `foreign_keys`, `busy_timeout`, WAL ; écritures sensibles en `BEGIN IMMEDIATE`.
- Alembic (`database/migrations`) : `0001_legacy_baseline` (schéma d'origine) puis `0002_production_upgrade` (reconstruction des tables, ajout utilisateurs/sessions/audit/versions). Le jeton en clair est converti en **empreinte SHA-256** (`token_hash`) puis la colonne est supprimée : les QR déjà imprimés restent valides, la base ne contient plus de jeton exploitable.
- Sauvegarde SQLite en ligne automatique avant toute migration (`data/backups/`). Migration idempotente ; `downgrade` testé.
- Reprise d'une ancienne base : `python -m scripts.db_upgrade --import-legacy ./attestations.db` (copie, jamais d'écrasement).
- Numéros `ATT-AAAA-NNNNNN` réservés en transaction exclusive avec contrainte d'unicité et nouvel essai.

### Authentification et autorisations
- Service FastAPI (`auth_api/main.py`) monté sous `/auth` : login, logout, activation d'invitation, changement de mot de passe, `/auth/me`, `/auth/health`.
- Argon2id (m = 19 MiB, t = 2, p = 1 ; `scripts/benchmark_argon2.py`), politique : 12 caractères min., 3 classes, pas d'adresse e-mail dans le mot de passe.
- Jetons de session opaques de 32 octets, seule l'empreinte SHA-256 est stockée ; cookie `HttpOnly`, `SameSite=Lax`, `Secure` en production, durée 8 h ; revalidation à chaque exécution Streamlit (rôle relu en base).
- CSRF : double soumission (cookie `att_csrf` SameSite=Strict + en-tête) **et** contrôle de l'origine ; messages d'erreur génériques ; verrouillage par compte et limitation par IP.
- Rôles Administrateur / Opérateur ; matrice `services/permissions.py` appliquée **dans les services** (pas seulement dans la navigation). Garde « dernier administrateur ». Journal d'audit sans secret.
- Invitations à usage unique (24 h, empreinte seulement), réinitialisation forcée, révocation des sessions à la désactivation, au changement de rôle et de mot de passe.
- Amorçage : `python -m scripts.bootstrap_admin --email …` avec saisie masquée (`getpass`) ; aucun mot de passe dans le code, la configuration ou les journaux. Le mot de passe partagé auparavant **ne doit pas** être réutilisé.

### Vérification
- Page publique `/verify` (sans connexion, sans donnée personnelle) : lien du QR, photo importée (zxing-cpp avec prétraitements : niveaux de gris, contraste, rotations, recadrage), scanner caméra en direct (@zxing/browser via composant Streamlit v2, arrêt de la caméra après lecture).
- Le contenu du QR est accepté uniquement s'il pointe vers une URL de vérification connue (même schéma, hôte, chemin) ; les liens étrangers ne sont jamais ouverts.
- Activation des QR seulement après un test réussi de l'URL publique (`/_stcore/health` et `/auth/health`, sans redirection) ; historique des bases utilisées pour garder valides les anciens QR.
- Statuts : authentique, révoquée (date + motif), non reconnue, en attente/échouée (jamais présentée comme authentique). Journal des vérifications purgé après 90 jours.

### Template Studio et rendu
- Éditeur visuel GrapesJS (composant v2, ressources servies localement), blocs (texte, champs, logo, signature, cachet, QR), calques, règles, grille, source assainie, aperçu isolé, versions et restauration, favoris, doublons.
- 24 modèles originaux (`templates/`, métadonnées, licence, vignettes, `THIRD_PARTY_NOTICES.md`), polices SIL OFL embarquées (`static/fonts`).
- Import HTML/ZIP : assainissement nh3 + tinycss2, rapport d'analyse (format, polices, images, ressources manquantes, éléments retirés), refus des chemins `..`, absolus, liens symboliques, archives trop volumineuses ou suspectes (taux de compression).
- Un seul document HTML (`build_document`) pour l'aperçu et le PDF, rendu par Chromium headless (Playwright) : CSP stricte, interception réseau n'autorisant que `http://assets.local` (aucun accès Internet ni réseau interne), concurrence bornée, délai maximal, écriture atomique, validation du PDF.
- Génération par lot : échec isolé par ligne (statut pending → issued/failed), ZIP, PDF regroupé optionnel, rapport CSV des erreurs, historique par propriétaire, téléchargement confiné au dossier de la génération.

### Exploitation
- `docker-compose.yml` : services `migrate` (unique), `app` (Streamlit), `auth` (FastAPI), `caddy` (TLS automatique, en-têtes de sécurité, seuls ports publics 80/443). Conteneurs non root, système de fichiers en lecture seule, `no-new-privileges`, `cap_drop: ALL`, volumes `/app/data` et `/app/generated`, sondes de santé.
- Aucune donnée de démonstration dans l'image ; `scripts/init_demo.py` refuse `APP_ENV=production`.
- Sauvegarde/restauration avec empreintes (`scripts/backup.py`, `scripts/restore.py`), maintenance quotidienne (`scripts/maintenance.py`).

## 3. Risques résiduels et limites connues
- Chromium tourne sans son bac à sable interne dans le conteneur (`CHROMIUM_NO_SANDBOX=true`) : atténué par l'assainissement, la CSP, le blocage réseau, l'utilisateur non root et le système de fichiers en lecture seule. Pour le réactiver : profil seccomp autorisant les user namespaces.
- SQLite convient à une instance unique ; PostgreSQL n'est pas encore pris en charge (les migrations Alembic sont écrites pour le permettre).
- Pas d'envoi d'e-mail : les liens d'invitation sont copiés par l'administrateur (SMTP optionnel non implémenté).
- La limitation de débit s'appuie sur la base (pas de cache partagé) ; suffisant pour une instance.
- L'image Docker et la configuration Caddy n'ont pas pu être construites dans l'environnement de développement (Docker indisponible) ; Caddyfile validé avec `caddy validate` et la topologie (Caddy → app + auth) testée localement hors conteneurs.
