# Déploiement en production (VPS Linux, p. ex. OVHcloud)

Architecture : **Caddy** (seuls ports publics 80/443, certificat TLS automatique) → `app` (Streamlit, 8501) et
`auth` (FastAPI, 8000) sur un réseau Docker interne ; base SQLite et PDF dans les volumes `app-data` (`/app/data`)
et `app-generated` (`/app/generated`). Un service `migrate` applique les migrations avant chaque démarrage.

## 1. Ce que vous devez fournir (non créé par l'application)
1. **Un VPS** Linux (Ubuntu 24.04 LTS ou Debian 12 conseillés ; 2 vCPU / 4 Go RAM recommandés pour Chromium).
2. **Un nom de domaine ou sous-domaine** (p. ex. `attestations.votre-etablissement.tn`) chez votre registrar.
3. **Un enregistrement DNS** `A` (et `AAAA` si IPv6) de ce nom vers l'IP publique du VPS.
4. **Pare-feu** : ouvrir 22 (SSH, idéalement restreint), 80 et 443 (TCP) et 443/UDP ; rien d'autre.
5. Une adresse e-mail de contact pour Let's Encrypt.

## 2. Installation
```bash
# Sur le VPS (Docker Engine + plugin Compose installés)
git clone <votre dépôt> attestations && cd attestations
cp .env.example .env && nano .env      # PUBLIC_DOMAIN, PUBLIC_BASE_URL, ACME_EMAIL
docker compose build
docker compose up -d
docker compose ps                      # app, auth et caddy « healthy »
```
Caddy obtient le certificat dès que le DNS pointe vers le serveur (vérifiez `docker compose logs caddy`).

## 3. Premier administrateur
Le mot de passe partagé précédemment en clair est **compromis** : choisissez-en un nouveau, uniquement au clavier.
```bash
docker compose run --rm -it app python -m scripts.bootstrap_admin --email sami.achour@gmail.com --name "Sami Achour"
```
La commande refuse de s'exécuter si un administrateur existe déjà. Récupération d'accès (impose un changement de
mot de passe et révoque les sessions) : ajouter `--recover`.

Ensuite, dans l'application : **Paramètres → Vérification** : saisir `https://<votre domaine>`, **Tester l'URL**, puis
**Activer les QR codes**. Inviter les opérateurs depuis **Utilisateurs** (lien à transmettre, valable 24 h).

## 4. Reprendre une ancienne base
```bash
docker compose run --rm -v "$PWD/attestations.db:/legacy/attestations.db:ro" migrate \
  python -m scripts.db_upgrade --import-legacy /legacy/attestations.db
```
Les QR déjà imprimés restent valides ; l'ancienne URL de vérification est conservée dans l'historique.

## 5. Sauvegardes
```bash
docker compose run --rm app python -m scripts.backup          # base + PDF, rétention BACKUP_RETENTION_DAYS
docker compose run --rm app python -m scripts.maintenance     # purge journaux/sessions/staging (quotidien)
```
Planifiez-les (cron de l'hôte), et copiez régulièrement le dossier `backups` hors du serveur.
Restauration : arrêter `app` et `auth`, puis `python -m scripts.restore <dossier> --force`, puis `scripts.db_upgrade`.

## 6. Mise à jour
```bash
git pull && docker compose build && docker compose up -d       # migrate s'exécute avant app/auth
```
Une sauvegarde SQLite est créée automatiquement avant chaque migration.

## 7. Options non activées
- **SMTP** : non implémenté ; les liens d'invitation sont copiés depuis l'interface.
- **PostgreSQL** : non pris en charge pour l'instant (SQLite, instance unique).
- **Bac à sable Chromium** : désactivé dans le conteneur (voir `.env.example` et l'audit technique).
