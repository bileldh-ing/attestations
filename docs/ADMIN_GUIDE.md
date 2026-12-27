# Guide de l'administrateur

## Rôles
| Action | Administrateur | Opérateur |
|---|:-:|:-:|
| Importer des données, prévisualiser, générer | ✓ | ✓ |
| Configurer l'association des champs d'un modèle | ✓ | ✓ |
| Créer, importer, modifier, supprimer des modèles | ✓ | — |
| Voir son historique / l'historique de tous | ✓ / ✓ | ✓ / — |
| Registre complet et révocation d'attestations | ✓ | — |
| Paramètres (logo, URL de vérification, QR) | ✓ | — |
| Utilisateurs, invitations, journal d'audit | ✓ | — |

Les droits sont contrôlés côté serveur dans chaque service, pas seulement dans le menu.

## 1. Amorçage (une seule fois)
`docker compose run --rm -it app python -m scripts.bootstrap_admin --email <adresse>` — le mot de passe est saisi
de façon masquée (12 caractères minimum, trois types de caractères, sans l'adresse e-mail). Il n'est jamais stocké
en clair ni affiché. Récupération : même commande avec `--recover`.

## 2. Inviter un utilisateur
**Utilisateurs → Inviter un utilisateur** : adresse, nom, rôle (Opérateur par défaut). Un lien à usage unique valable
24 h s'affiche **une seule fois** : transmettez-le par un canal de confiance. La personne choisit son mot de passe et
est connectée. Depuis la même page : renvoyer (nouveau lien, l'ancien est invalidé) ou révoquer une invitation.

## 3. Gérer les comptes
Changer de rôle, désactiver/réactiver, forcer une réinitialisation (lien à transmettre), révoquer les sessions.
Désactivation, changement de rôle et réinitialisation coupent immédiatement les sessions ouvertes. Le dernier
administrateur actif ne peut être ni désactivé ni rétrogradé. Chacun change son mot de passe dans **Mon compte**.

## 4. Activer la vérification par QR
**Paramètres → Vérification des attestations** :
1. Saisir l'URL publique HTTPS (p. ex. `https://attestations.votre-etablissement.tn`) puis **Enregistrer**.
2. **Tester l'URL** : l'application vérifie qu'elle répond depuis Internet (application et authentification).
3. **Activer les QR codes**. Scannez le QR d'essai avec un téléphone avant de lancer une vraie génération.

Si l'URL change plus tard, les anciennes restent acceptées pour les QR déjà imprimés.

## 5. Vérification publique
`https://<domaine>/verify` est accessible sans compte : scan caméra (HTTPS requis), photo importée ou lien du QR.
Seuls le numéro, le type d'attestation, la date d'émission (et, si révoquée, la date et le motif) sont affichés.

## 6. Révoquer une attestation
**Registre des attestations** : rechercher le numéro, saisir un motif (visible publiquement, sans donnée
personnelle), cocher la confirmation, **Révoquer**. Irréversible ; journalisé.

## 7. Journal d'audit
Connexions, invitations, changements de rôle, modèles, générations, révocations, paramètres. Il ne contient jamais
de mot de passe ni de jeton.

## 8. Sauvegarde et restauration
- Sauvegarde : `docker compose run --rm app python -m scripts.backup` (base + PDF + manifeste SHA-256).
- Restauration : `docker compose stop app auth`, puis
  `docker compose run --rm app python -m scripts.restore /app/data/backups/backup-AAAAMMJJ-HHMMSS --force`,
  puis `docker compose up -d` (les migrations s'appliquent automatiquement).
- Une sauvegarde est aussi créée automatiquement avant chaque migration.
