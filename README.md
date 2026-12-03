# Veille TUNEPS — drapeaux, banderoles, oriflammes, guirlandes

Surveille automatiquement le portail des marchés publics tunisiens
[tuneps.tn](https://www.tuneps.tn/portail) et envoie un e-mail dès qu'un
appel d'offres ou une consultation correspond au métier : drapeaux,
oriflammes, banderoles, guirlandes, fanions, kakémonos, impression sur tissu.

---

## Installation (Linux)

```bash
cd tuneps-scrapper
./install.sh --timer
```

Le script crée un environnement virtuel `.venv`, installe les trois
dépendances (`requests`, `PyYAML`, `python-dotenv`), lance les tests, puis
installe un minuteur `systemd` **utilisateur** — pas besoin d'être root.

Sans `--timer`, l'installation se fait sans planification et la veille se
lance à la main.

> **Le PC a redémarré ?** Il n'y a rien à refaire pour les e-mails — voir
> [Après un redémarrage du PC](#après-un-redémarrage-du-pc).

### Configurer l'e-mail

Ouvrez `.env` (créé automatiquement) :

```ini
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=votre.adresse@gmail.com
SMTP_PASSWORD=xxxxxxxxxxxxxxxx      # mot de passe d'application, 16 caractères
MAIL_TO=papa@example.com,vous@example.com
```

Avec Gmail, il faut un **mot de passe d'application** : activez la validation
en deux étapes sur le compte, puis créez-en un sur
<https://myaccount.google.com/apppasswords>. Le mot de passe habituel du
compte est refusé par Google depuis 2022.

Vérifiez :

```bash
./veille test-email
```

---

## Utilisation

```bash
./veille run                 # analyse + e-mail (mode nominal)
./veille run --no-email      # analyse, écrit seulement le rapport HTML
./veille run --months-back 6 # remonter 6 mois en arrière
./veille run --mode keywords # recherche serveur sur tout l'historique
./veille status              # état de la base, dernières exécutions
./veille check "…"           # tester le dictionnaire sur un intitulé
./veille doctor              # diagnostiquer le réseau et réparer la chaîne TLS
./veille web                 # interface locale de suivi (tableau + onglets)
./veille web --lan           # ... accessible aussi depuis les autres PC du réseau
```

Chaque exécution écrit `reports/dernier_rapport.html` (ouvrable dans un
navigateur) en plus de l'e-mail. La base `data/tuneps.db` mémorise ce qui a
déjà été signalé : **un avis n'est jamais notifié deux fois**.

Le premier lancement remonte tout le mois courant et le mois précédent —
c'est normal, ensuite seules les nouveautés arrivent.

### L'interface de suivi

```bash
./veille web
```

Ouvre `http://127.0.0.1:8765` dans le navigateur : un tableau de tous les avis
retenus, avec trois onglets.

| Onglet | Contenu |
|---|---|
| **En cours** | tout ce qui n'a pas encore été traité, **trié par échéance la plus proche** |
| **Soumis** | les avis pour lesquels l'offre a été déposée |
| **Écartés** | les faux positifs |

Chaque ligne porte deux boutons : **Soumis** et **Écarter**. Ne rien cliquer
laisse l'avis en cours — c'est le comportement par défaut, il n'y a rien à
faire pour qu'un dossier reste dans la liste principale. Un avis déplacé par
erreur se récupère depuis son onglet avec « Remettre en cours », ou
immédiatement avec « Annuler » dans le bandeau qui apparaît en bas.

Le compte à rebours (J-14, J-3, dépassé) se calcule à l'ouverture ; en dessous
de 7 jours il passe en orange, en dessous de 3 en rouge. La barre d'outils
filtre par texte, par niveau de correspondance et par source, et peut masquer
les délais dépassés. Chaque en-tête de colonne trie.

Le bouton « Actualiser depuis TUNEPS » relance une analyse sans quitter la
page — pratique pour vérifier tout de suite après avoir vu passer un e-mail.

Les décisions sont enregistrées dans `data/tuneps.db`, la même base que la
veille : elles survivent à la fermeture du navigateur et un avis écarté ne
remonte jamais, même si TUNEPS le republie. Par défaut la page n'est servie
que sur `127.0.0.1` — rien n'est exposé au réseau, rien n'est hébergé
ailleurs ; voir ci-dessous pour l'ouvrir aux autres postes. L'interface ne
tourne que tant que la commande est ouverte — Ctrl-C l'arrête.

### Voir qui a emporté le marché

TUNEPS ne publie les résultats d'un avis qu'**une fois le délai de dépôt
passé**. L'onglet **Soumis** porte donc une colonne « Résultat » — elle
n'apparaît que là, puisque c'est le seul endroit où la question se pose.

- **Vérifier** interroge le portail pour ce dossier. Si rien n'est publié, la
  ligne affiche « pas encore publié » et un bouton **Revérifier**.
- Dès que des résultats existent, le bouton devient **Voir le résultat** et
  déplie un tableau sous la ligne : rang, soumissionnaire, montant, statut.
  L'attributaire est en vert avec une coche, les offres écartées en gris avec
  leur motif (dossier incomplet, hors délai…).
- **Vérifier tous les résultats**, dans la barre d'outils, passe en revue tous
  les dossiers déposés dont le délai est passé et qui n'ont pas encore de
  résultat publié. Le bouton disparaît quand il n'y a plus rien à interroger.

Chaque vérification est enregistrée dans la base : rouvrir la page ne
redemande rien à TUNEPS. « actualiser », au bas du panneau déplié, force une
nouvelle interrogation — utile quand l'ouverture est publiée mais pas encore
l'attribution.

Ce que chaque source publie, mesuré sur le portail :

- les **appels d'offres** exposent le tableau chiffré complet — société,
  matricule fiscal, montant, rang, motif d'écartement — dans environ deux cas
  sur trois ;
- les **consultations** donnent presque toujours la liste des soumissionnaires,
  mais le plus souvent **sans les montants**. La version chiffrée existe et
  reste rare ;
- un marché à plusieurs lots donne une ligne par *(société, lot)* : ce sont des
  offres distinctes, elles ne sont pas fusionnées ;
- un lot déclaré infructueux est signalé sous le tableau.

### Le dossier de l'avis : cahier des charges et détail

Chaque ligne porte un bouton **Dossier ▾** qui déplie, sous la ligne :

- la **fiche** de l'avis — mode de passation, nature des prix, méthode
  d'évaluation, dates de dépôt et d'ouverture, validité de l'offre, lieu
  d'exécution, adresse de réception, prix du cahier des charges ;
- les **lots**, avec le **budget estimé** de l'acheteur et la caution
  provisoire de chacun (et leur total) ;
- pour un appel d'offres, les **produits** : quantité, unité, délai ;
- les **pièces** : cahier des charges, annexes, chacune téléchargeable. Un PDF
  s'affiche dans la page, le texte d'un `.docx` aussi (arabe compris).

Une fois le dossier lu, la ligne elle-même affiche un résumé sous le titre :
« budget estimé 450 000 TND · 2 pièces ».

**Aucune clé USB, aucune connexion, aucun « TUNEPS Local Server ».** Tout
cela est public sur TUNEPS : le portail télécharge ces fichiers lui-même par
un simple lien, sans s'identifier. La clé ne sert qu'à ce qui engage la
société — se connecter, signer et déposer une offre, questionner
l'acheteur — et rien de cela ne passe par la veille. Revers à connaître : un
téléchargement anonyme n'apparaît pas dans l'« état de téléchargement » que
l'acheteur consulte.

Quand les pièces sont récupérées :

- **après chaque analyse** (`./veille run` comme « Actualiser depuis
  TUNEPS »), pour les avis non écartés dont le délai court encore — les plus
  urgents d'abord, dans une limite de temps (4 min en ligne de commande,
  1 min depuis la page) ; le reste passe à l'analyse suivante.
  `./veille run --no-dossiers` saute cette étape ;
- tant que le délai court, le dossier est **relu une fois par jour** : un
  additif ajouté par l'acheteur arrive tout seul, sans retélécharger les
  pièces déjà là. Une pièce retirée par l'acheteur disparaît aussi ;
- **au clic** sur « Dossier » pour tout le reste (délai passé, onglet Soumis
  ou Écartés) ; « actualiser », au bas du panneau, force une relecture.

Les fichiers sont rangés dans `data/dossiers/<avis>/` — `data/` n'est jamais
versionné. Une pièce de plus de 60 Mo n'est pas rapatriée : un lien renvoie
vers TUNEPS.

**Écartés : nettoyage automatique.** Le dossier d'un avis écarté — fichiers et
détail — est effacé **une semaine après sa date limite** (une semaine après
l'écart s'il n'a pas de date limite) ; le panneau annonce la date. L'avis
lui-même reste dans l'onglet Écartés : le supprimer le ferait revenir comme
une nouveauté à l'analyse suivante, e-mail compris. « Remettre en cours »
avant la date garde tout ; après, le dossier est simplement relu au clic.

### Y accéder depuis un autre PC du réseau

Par défaut la page n'écoute que sur cette machine. Pour l'ouvrir aux autres
postes du bureau :

```bash
./veille web --lan
```

Le programme affiche alors l'adresse à taper sur les autres machines :

```
Interface : http://127.0.0.1:8765/     (cette machine)
            http://192.168.1.24:8765/  (depuis les autres postes)
```

Pour que ce soit permanent, mettez-le dans `config.yaml` — c'est aussi ce que
lit le service systemd, donc l'interface repart ouverte après un redémarrage :

```yaml
web:
  host: 0.0.0.0
  port: 8765
```

#### Mettez un mot de passe

Dès que le service est ouvert au réseau, **n'importe quel appareil connecté au
même Wi-Fi** — un téléphone d'invité, l'ordinateur d'un visiteur — peut lire la
liste et cocher « soumis » ou « écarté ». Dans `.env` :

```ini
WEB_PASSWORD=choisissez-quelque-chose
```

Le navigateur demande alors les identifiants à la première ouverture, puis les
retient. L'identifiant n'est pas vérifié, seul le mot de passe compte : mettez
ce que vous voulez dans le premier champ. Le programme prévient au démarrage
quand il est ouvert sans mot de passe.

#### Ouvrir le port dans le pare-feu

Si la page ne répond pas depuis l'autre poste alors qu'elle marche en local,
c'est presque toujours le pare-feu :

```bash
# ufw (Ubuntu, Debian)
sudo ufw allow from 192.168.1.0/24 to any port 8765 proto tcp

# firewalld (Fedora, RHEL)
sudo firewall-cmd --permanent --add-port=8765/tcp --zone=home
sudo firewall-cmd --reload
```

Adaptez `192.168.1.0/24` à votre réseau — `ip -4 addr` vous donne le vôtre.
Restreindre à votre sous-réseau vaut mieux qu'ouvrir le port à tout le monde.

#### Ce qu'il ne faut pas faire

**Ne redirigez pas ce port depuis votre box Internet.** Le service parle en
HTTP simple, sans chiffrement : le mot de passe circulerait en clair et la
page serait exposée à tout Internet. Pour y accéder de l'extérieur, deux
solutions propres : un VPN (WireGuard, Tailscale), ou un tunnel Cloudflare
— voir « [Publier l'interface sur un sous-domaine](#publier-linterface-sur-un-sous-domaine-tunnel-cloudflare) »
plus bas. Dans les deux cas aucun port n'est ouvert sur la box.

#### Dépannage

| Symptôme depuis l'autre PC | Cause probable |
|---|---|
| la page ne charge pas du tout | pare-feu, ou `host` resté à `127.0.0.1` |
| la page s'affiche mais les boutons ne font rien | vous n'avez pas rechargé après la mise à jour (Ctrl-Shift-R) |
| `403 requête refusée` | vous avez ouvert la page par une adresse et le navigateur en annonce une autre — utilisez l'URL exacte affichée au démarrage |
| le navigateur redemande le mot de passe en boucle | `WEB_PASSWORD` a changé côté serveur ; videz les identifiants enregistrés |

### Publier l'interface sur un sous-domaine (tunnel Cloudflare)

Le Pi publie déjà la boutique `texbanner.com` par un tunnel Cloudflare. Un
tunnel porte autant de sous-domaines qu'on veut : on ajoute
`tuneps.texbanner.com` au tunnel existant, sans second tunnel ni second démon,
et sans toucher à la boutique.

Le principe : `cloudflared` ouvre une connexion **sortante** vers Cloudflare et
la garde ouverte. Les visiteurs arrivent chez Cloudflare, qui pousse la requête
dans ce tuyau. Aucun port n'est ouvert sur la box, l'adresse IP de la maison
n'est jamais publiée, et le certificat HTTPS est géré par Cloudflare.

Notes détaillées sur l'installation réelle du Pi :
[`deploy/publication-cloudflare.md`](deploy/publication-cloudflare.md).

#### Comment le tunnel du Pi est configuré

Le tunnel est **géré à distance** : le conteneur `cloudflared` de la pile
`/home/pi/texbanner/docker-compose.pi.yml` démarre sur `tunnel --no-autoupdate
run` avec un `TUNNEL_TOKEN`. Il n'existe donc **aucun `config.yml`** à modifier,
le binaire `cloudflared` n'est pas installé sur le Pi, et `cloudflared tunnel
route dns` n'a pas lieu d'être : tout se règle dans le tableau de bord Zero
Trust, qui crée aussi l'enregistrement DNS.

Pour vérifier l'état des lieux :

```bash
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Ports}}'
docker inspect texbanner-cloudflared-1 --format 'net={{.HostConfig.NetworkMode}} mounts={{json .Mounts}}'
```

`mounts=[]` confirme le mode « géré à distance ». Si un montage apparaît un
jour, le tunnel est repassé en mode fichier et c'est
[`deploy/cloudflared-ingress.example.yml`](deploy/cloudflared-ingress.example.yml)
qui s'applique.

#### 1. Rendre le Pi joignable depuis le conteneur

L'interface tourne **en natif** sur le Pi ; `cloudflared` tourne dans un
conteneur, sur le réseau `texbanner_default`. Depuis ce conteneur,
`127.0.0.1:8765` désigne sa propre boucle locale, où il n'y a rien — c'est
l'erreur naturelle, et elle produit un `502 Bad Gateway`.

Ajouter au service `cloudflared` de `docker-compose.pi.yml` :

```yaml
  cloudflared:
    image: cloudflare/cloudflared:latest
    # ... ce qui existe déjà ...
    extra_hosts:
      - "host.docker.internal:host-gateway"
```

```bash
cd /home/pi/texbanner
docker compose -f docker-compose.pi.yml up -d cloudflared
```

Seul ce conteneur est recréé ; la boutique et la base ne bougent pas.

`host.docker.internal` désigne alors le Pi lui-même, quel que soit son réseau
Docker et son adresse LAN. `192.168.1.201:8765` marcherait aussi, mais code en
dur une adresse qui changera au prochain bail DHCP.

> Si `docker-compose.pi.yml` vient du dépôt `texbanner-shop`, faites la
> modification **dans le dépôt** : sinon la prochaine mise à jour de la pile
> l'écrase et le sous-domaine tombe en 502 sans raison apparente.

Vérifier la route sans deviner — l'image `cloudflared` n'a pas de shell, on
passe par un conteneur jetable sur le même réseau :

```bash
docker run --rm --network texbanner_default \
  --add-host host.docker.internal:host-gateway \
  alpine wget -qS -O /dev/null http://host.docker.internal:8765/ 2>&1 | head -3
```

**`401 Unauthorized` = succès** : la route est bonne, c'est le mot de passe de
l'application qui répond. `can't connect` = la ligne `extra_hosts` manque, le
conteneur n'a pas été recréé, ou un pare-feu du Pi bloque le sous-réseau Docker.

#### 2. Côté application

Dans le `.env` **du Pi** (jamais dans `config.yaml`, suivi par Git — le hook de
pre-commit refuse d'ailleurs un mot de passe en clair) :

```ini
WEB_PASSWORD=un-mot-de-passe-solide
WEB_PUBLIC_HOST=tuneps.texbanner.com
```

`WEB_PUBLIC_HOST` sert à deux choses : accepter les écritures venant de la page
servie par le domaine, et **refuser de démarrer si `WEB_PASSWORD` est vide** —
un oubli de mot de passe arrête le service au lieu d'exposer la base.

`web.host` doit rester à `0.0.0.0` : l'accès par le tunnel comme l'accès réseau
local en dépendent.

```bash
systemctl --user restart tuneps-web.service
systemctl --user status tuneps-web.service --no-pager
```

Au démarrage le service affiche :

```
Interface publiée : https://tuneps.texbanner.com/
                    (tunnel Cloudflare -> 127.0.0.1:8765)
Mot de passe demandé à l'ouverture (WEB_PASSWORD).
            http://192.168.1.201:8765/   (depuis les autres postes)
```

#### 3. Déclarer le sous-domaine chez Cloudflare

Tableau de bord Zero Trust → **Networks** → **Tunnels** → le tunnel de la
boutique → onglet **Public Hostname** → *Add a public hostname* :

| Champ | Valeur |
|---|---|
| Subdomain | `tuneps` |
| Domain | `texbanner.com` |
| Path | *(vide)* |
| Type | `HTTP` |
| URL | `host.docker.internal:8765` |

`HTTP` et non `HTTPS` : le trajet conteneur → Pi est en clair sur la machine, le
chiffrement public est assuré par Cloudflare. L'enregistrement DNS proxifié est
créé automatiquement — rien à faire dans l'onglet DNS.

Ces règles ne sont pas versionnées : la liste des hôtes publics est tenue à jour
dans [`deploy/publication-cloudflare.md`](deploy/publication-cloudflare.md).

#### 4. Mettre Cloudflare Access devant (fortement conseillé)

Sans cette étape, n'importe qui sur Internet atteint le serveur Python et n'a
plus que le mot de passe à franchir — or c'est un serveur de la bibliothèque
standard, pas un frontal durci. Avec Access, Cloudflare exige une identité
**avant** que la requête n'entre dans le tunnel : robots et scanners n'atteignent
jamais le Pi. Gratuit jusqu'à 50 utilisateurs.

Zero Trust → **Access** → **Applications** → *Add an application* →
**Self-hosted** :

| Champ | Valeur |
|---|---|
| Application name | `Veille TUNEPS` |
| Session duration | 1 semaine (ou 24 h) |
| Public hostname | subdomain `tuneps`, domain `texbanner.com` |

Puis une politique : *Action* **Allow**, *Include* → **Emails** → votre adresse
et celle de votre père. Cloudflare envoie un code à usage unique par e-mail à la
première visite ; la session est ensuite mémorisée.

Le mot de passe de l'application reste actif derrière : c'est voulu. Deux
serrures indépendantes, au cas où une politique Access serait un jour mal
reconfigurée.

#### La limite à connaître : 100 secondes

Cloudflare coupe toute requête dont la réponse tarde plus de ~100 secondes
(erreur **524**). Ce n'est pas réglable : la limite est au bord du réseau
Cloudflare, pas dans le tunnel.

Conséquence : **« Importer depuis TUNEPS » en mode profond (2 h 30) ne peut pas
aboutir à travers le domaine.** C'est précisément pourquoi l'accès réseau local
est conservé — lancez les imports longs depuis `http://192.168.1.201:8765`, ou en
ligne de commande sur le Pi dans un `tmux`. Tout le reste de l'interface répond
en quelques dizaines de millisecondes et n'est pas concerné.

#### Dépannage

| Symptôme | Cause probable |
|---|---|
| `502 Bad Gateway` | l'URL de l'hôte public pointe sur `127.0.0.1` (boucle locale du conteneur), ou la ligne `extra_hosts` manque, ou `tuneps-web.service` est arrêté |
| `404` de Cloudflare | le sous-domaine n'est pas déclaré dans l'onglet Public Hostname, ou une faute de frappe dans le nom |
| `524` au bout de ~100 s | requête trop longue (import profond) — voir ci-dessus |
| `403 requête refusée` sur les boutons | `WEB_PUBLIC_HOST` absent ou mal orthographié dans le `.env` du Pi |
| le service refuse de démarrer | `WEB_PUBLIC_HOST` est défini mais `WEB_PASSWORD` est vide — c'est le garde-fou, ajoutez le mot de passe |
| ça marchait, puis 502 après une mise à jour de la boutique | `extra_hosts` a été écrasé par un `docker compose pull` — la modification n'était pas dans le dépôt |
| la page demande deux fois une identité | normal : Access d'abord, puis le mot de passe de l'application |

```bash
# journal du tunnel
docker logs --tail 50 texbanner-cloudflared-1
# journal de l'interface
journalctl --user -u tuneps-web.service -n 30 --no-pager
```

### Planification

Le minuteur tourne à 07h30, 12h30 et 17h30.

```bash
systemctl --user list-timers tuneps-veille.timer   # prochain déclenchement
systemctl --user start tuneps-veille.service       # lancer tout de suite
journalctl --user -u tuneps-veille.service -n 50   # journal
```

Pour changer les horaires : éditez `OnCalendar=` dans
`~/.config/systemd/user/tuneps-veille.timer` puis
`systemctl --user daemon-reload && systemctl --user restart tuneps-veille.timer`.

Pour que la veille tourne même session fermée :
`sudo loginctl enable-linger $USER`.

---

## Après un redémarrage du PC

**Pour la veille par e-mail : rien à faire.** Le minuteur systemd a été activé
une fois pour toutes par `./install.sh --timer`. Il se relance à chaque
démarrage, et `Persistent=true` lui fait rattraper une exécution manquée si
le PC était éteint à l'heure prévue. Vous n'avez aucune commande à taper.

**Pour l'interface de suivi : une commande.**

```bash
cd ~/documents/personal_proj/tuneps-scrapper
./veille web
```

C'est un programme au premier plan : il s'arrête avec le terminal et ne
revient pas tout seul. (Pour l'ouvrir automatiquement au démarrage, voir
« Ouvrir l'interface au démarrage » plus bas.)

### Vérifier que tout est bien armé — 30 secondes

```bash
cd ~/documents/personal_proj/tuneps-scrapper

systemctl --user is-enabled tuneps-veille.timer    # attendu : enabled
systemctl --user list-timers tuneps-veille.timer   # attendu : une date dans NEXT
./veille status                                    # les dernières exécutions
```

| Ce que vous lisez | Ce que ça veut dire |
|---|---|
| `enabled` + une date dans `NEXT` | tout va bien, rien à faire |
| `disabled` ou `Failed to get unit file state` | le minuteur n'existe plus → relancez `./install.sh --timer` |
| `NEXT` vide ou `n/a` | le minuteur existe mais n'est pas démarré → `systemctl --user start tuneps-veille.timer` |
| `./veille status` sans exécution récente | lancez `./veille run` à la main et lisez le message d'erreur |

### Si le minuteur a disparu

```bash
./install.sh --timer
```

Le script est rejouable sans risque : il ne recrée `.env` que s'il est absent,
ne touche jamais `data/tuneps.db`, et vos avis « soumis » et « écartés » sont
conservés. Il réinstalle simplement l'environnement virtuel et le minuteur.

### Si rien ne tourne quand la session est fermée

Par défaut, systemd arrête les services d'un utilisateur dès qu'il se
déconnecte. Vérifiez :

```bash
loginctl show-user $USER --property=Linger    # attendu : Linger=yes
sudo loginctl enable-linger $USER             # si ce n'est pas le cas
```

### Le PC doit être allumé

Un minuteur ne réveille pas une machine éteinte ou en veille. Ce n'est pas
grave : chaque analyse balaie **le mois courant et le mois précédent**, pas
« depuis la dernière fois ». Un PC resté fermé une semaine ne fait rien
manquer — au réveil, la première exécution rattrape tout. Vous perdez de la
réactivité, pas des avis. Il faudrait rester éteint plus d'un mois pour
créer un trou, et dans ce cas `./veille run --months-back 3` le comble.

Sur un portable, fermer le capot déclenche la mise en veille. Pour que la
veille continue quand il est branché :

```bash
sudo nano /etc/systemd/logind.conf
# HandleLidSwitchExternalPower=ignore
sudo systemctl restart systemd-logind
```

### Ouvrir l'interface au démarrage (optionnel)

```bash
./install.sh --web-service
```

Installe un service utilisateur qui garde `./veille web` en fonctionnement en
permanence : l'adresse `http://127.0.0.1:8765` répond alors dès l'ouverture de
la session, sans terminal ouvert.

```bash
systemctl --user status tuneps-web.service    # état
systemctl --user stop tuneps-web.service      # arrêter
systemctl --user disable tuneps-web.service   # ne plus démarrer automatiquement
```

---

## Passer par GitHub (PC → Pi)

C'est la bonne façon de déployer sur le Pi : on pousse depuis le PC, on tire
sur le Pi, et les mises à jour suivantes sont un `git pull`.

### Avant le premier commit

**`.env` contient le mot de passe d'application Gmail.** Il est exclu par
`.gitignore`, mais si jamais il partait, le supprimer ensuite ne suffirait
pas : il resterait dans l'historique Git, et il faudrait révoquer le mot de
passe chez Google. Un garde-fou `pre-commit` est donc installé par
`./install.sh` — il refuse tout commit contenant `.env`, une base `.db`, un
certificat, ou un mot de passe écrit en clair dans `config.yaml`.

**Faites le dépôt privé.** Pas seulement à cause des secrets : `keywords.py`
est la liste des termes sur lesquels vous vous positionnez, et les exclusions
disent quels marchés vous laissez passer. Pour un concurrent, c'est de
l'information utile.

### Sur le PC

**1. Créez d'abord le dépôt sur GitHub**, avant toute commande git :
<https://github.com/new> → **Private**, et surtout **rien de coché** (ni
README, ni .gitignore, ni licence). Un dépôt pré-rempli créerait un commit
initial et le premier `push` serait rejeté.

**2. Vérifiez que GitHub vous reconnaît en SSH :**

```bash
ssh -T git@github.com
```

Vous devez lire `Hi <votre-pseudo>! You've successfully authenticated`. Si
c'est `Permission denied (publickey)`, aucune clé n'est enregistrée — voir
« La clé SSH » plus bas.

**3. Puis, seulement ensuite :**

```bash
cd ~/documents/personal_proj/tuneps-scrapper
git init && git branch -m main
./install.sh                       # (ré)installe le garde-fou pre-commit
git add -A
git status                         # VÉRIFIEZ : .env ne doit PAS apparaître
git commit -m "Veille TUNEPS"
git remote add origin git@github.com:<vous>/tuneps-scrapper.git
git push -u origin main
```

Si `git status` montre `.env`, arrêtez-vous : le `.gitignore` n'a pas été pris
en compte.

### « ERROR: Repository not found »

GitHub renvoie ce message **aussi bien quand le dépôt n'existe pas que quand
il ne sait pas qui vous êtes** — c'est volontaire, pour ne pas révéler
l'existence d'un dépôt privé à un inconnu. Une seule commande tranche :

```bash
ssh -T git@github.com
```

| Réponse | Cause | Correction |
|---|---|---|
| `Hi <pseudo>! You've successfully authenticated` | l'authentification marche : le dépôt n'existe pas, ou le nom est faux | créez-le sur <https://github.com/new>, puis vérifiez `git remote -v` (casse comprise : `Loorrca` ≠ `loorrca` pour le chemin) |
| `Permission denied (publickey)` | aucune clé SSH enregistrée sur votre compte | voir ci-dessous |

### La clé SSH

```bash
ls ~/.ssh/id_*.pub                                   # en avez-vous une ?
ssh-keygen -t ed25519 -C "pc-$(whoami)" -N ""        # sinon, créez-la
cat ~/.ssh/id_ed25519.pub
```

Collez le contenu dans <https://github.com/settings/keys> → *New SSH key*.
Attention : c'est ici une **clé de compte** (elle vous représente), à ne pas
confondre avec la *deploy key* du Pi, qui ne donne accès qu'à ce dépôt.

Vous pouvez aussi rester en HTTPS, sans clé — GitHub demandera alors un
*personal access token* en guise de mot de passe :

```bash
git remote set-url origin https://github.com/<vous>/tuneps-scrapper.git
```



Ce qui part dans le dépôt : le code, les tests, `config.yaml`, `.env.example`.
Ce qui reste sur chaque machine : `.env`, `data/`, `reports/`, `.venv/`.

### Sur le Raspberry Pi

Le dépôt étant privé, le Pi a besoin d'un accès en lecture. Une **clé de
déploiement** vaut mieux qu'un jeton personnel : elle ne donne accès qu'à ce
dépôt, en lecture seule, et se révoque en un clic.

```bash
ssh-keygen -t ed25519 -C "pi-veille" -f ~/.ssh/id_ed25519 -N ""
cat ~/.ssh/id_ed25519.pub
```

Collez la clé dans GitHub → votre dépôt → *Settings* → *Deploy keys* →
*Add deploy key* (laissez « Allow write access » décoché). Puis :

```bash
git clone git@github.com:<vous>/tuneps-scrapper.git
cd tuneps-scrapper
cp .env.example .env && nano .env   # identifiants — saisis ici, jamais copiés du dépôt
./install.sh --all
```

### Mises à jour ensuite

```bash
# sur le PC
git add -A && git commit -m "nouveaux mots-clés" && git push

# sur le Pi
cd ~/tuneps-scrapper && git pull
systemctl --user restart tuneps-web.service    # seulement si le code web a changé
```

Le minuteur relit le code à chaque exécution : rien à redémarrer pour lui.
`git pull` ne touche jamais `.env` ni `data/` — vos décisions « soumis » et
« écarté » sur le Pi survivent à toutes les mises à jour.

### Si un secret a fuité malgré tout

Ne vous contentez pas de supprimer le fichier et de recommiter : l'historique
le contient toujours, et un dépôt privé peut devenir public par erreur.

1. Révoquez le mot de passe d'application sur
   <https://myaccount.google.com/apppasswords> et créez-en un nouveau.
2. Changez `WEB_PASSWORD` s'il était concerné.
3. Ensuite seulement, nettoyez l'historique (`git filter-repo`) si vous y tenez.

L'ordre compte : la révocation est ce qui protège réellement, le nettoyage de
l'historique n'est que du rangement.

---

## L'installer sur un Raspberry Pi

C'est le meilleur endroit pour cette veille : allumé en permanence, silencieux,
et il consomme moins qu'une ampoule. **Installation normale, pas de conteneur.**
Docker n'apporterait rien ici — trois dépendances Python pures, aucune
bibliothèque système, aucune compilation — et coûterait de la mémoire, des
écritures sur la carte SD et des reconstructions d'image lentes en ARM à chaque
correction. Les unités systemd font déjà le travail d'isolation utile.

Mesuré : **36 Mo de mémoire au pic**, 300 Ko de base pour 400 avis, environ
200 Mo de trafic par mois. Un Pi 4 est très largement dimensionné.

Dans l'ordre — les deux premiers points ne se rattrapent pas après coup.

```bash
# 1. Paquets système
sudo apt update && sudo apt install -y python3-venv git sqlite3

# 2. Fuseau horaire — AVANT d'installer quoi que ce soit de planifié
sudo timedatectl set-timezone Africa/Tunis
timedatectl | grep "Time zone"

# 3. Linger : sans lui, rien ne tourne quand personne n'est connecté
sudo loginctl enable-linger $USER

# 4. Le code
git clone git@github.com:<vous>/tuneps-scrapper.git
cd tuneps-scrapper

# 5. Identifiants — saisis ici, jamais copiés depuis le dépôt
cp .env.example .env
nano .env            # SMTP_USERNAME, SMTP_PASSWORD, MAIL_TO, WEB_PASSWORD

# 6. Le Pi n'a pas d'écran : ouvrir la page au réseau
nano config.yaml     # dans la section « web » : host: 0.0.0.0

# 7. Installation des deux services
./install.sh --all
```

`--all` installe le minuteur (07h30, 12h30, 17h30) **et** le service de
l'interface web, et les démarre tout de suite.

### Vérifier

```bash
./veille doctor            # réseau + chaîne TLS de TUNEPS
./veille test-email        # un message doit arriver
./veille run --no-email    # première analyse
systemctl --user list-timers tuneps-veille.timer     # prochain déclenchement
systemctl --user status tuneps-web.service           # doit être « active (running) »
hostname -I                # l'adresse à taper sur les autres postes
```

Puis, depuis un autre PC : `http://<ip-du-pi>:8765`.

> Les tests lancés par `install.sh` sautent d'eux-mêmes la partie JavaScript
> des comptes à rebours quand ni Node ni Playwright n'est installé — c'est le
> cas sur un Pi, et c'est normal : la moitié Python est vérifiée, la moitié
> navigateur l'est sur votre poste de développement.

### Deux réglages à ne pas oublier

**1. Le fuseau horaire.** Un Pi fraîchement installé est souvent en UTC. Tous
les comptes à rebours (« J-2 », « dépassé ») et les horaires du minuteur sont
calculés en heure locale : sur un Pi en UTC, ils seraient décalés d'une heure
par rapport à la Tunisie.

```bash
timedatectl                                  # vérifier
sudo timedatectl set-timezone Africa/Tunis   # corriger
```

**2. Le linger.** Un Pi tourne sans session graphique ouverte. Sans cela,
systemd arrête les services utilisateur et **plus rien ne s'exécute** :

```bash
sudo loginctl enable-linger $USER
```

C'est l'oubli le plus courant : tout semble installé, et rien ne part.

### Accès depuis les autres postes

Le Pi n'ayant pas d'écran, c'est le mode réseau qui sert. Dans `config.yaml` :

```yaml
web:
  host: 0.0.0.0
  port: 8765
```

puis `WEB_PASSWORD=...` dans `.env`, et `systemctl --user restart tuneps-web`.
La page répond alors sur `http://<ip-du-pi>:8765`. Donnez une adresse fixe au
Pi dans votre box (bail DHCP réservé), sinon l'adresse changera un jour et le
marque-page de votre père ne marchera plus.

### Un nom sur le réseau local

Raspberry Pi OS annonce déjà son nom en mDNS, donc sans rien installer :

```
http://pi4.local:8765
```

Plus facile à retenir qu'une IP, et cela survit à un changement d'adresse.
Fonctionne depuis Linux, macOS, iPhone et Windows 10+ ; certains vieux
téléphones Android ne résolvent pas le `.local` — pour eux, l'IP reste
valable. Pour renommer le Pi : `sudo hostnamectl set-hostname veille`, et
l'adresse devient `http://veille.local:8765`.

### Y accéder depuis l'extérieur (redirection de port)

> **Ce n'est plus la méthode retenue.** L'interface est publiée sur
> `tuneps.texbanner.com` par le tunnel Cloudflare qui sert déjà la boutique :
> aucun port ouvert, aucun DNS dynamique, aucune histoire de CGNAT, et le
> certificat est géré par Cloudflare. Voir
> [Publier l'interface sur un sous-domaine](#publier-linterface-sur-un-sous-domaine-tunnel-cloudflare).
>
> Cette section est conservée pour mémoire, et pour le cas où le tunnel devrait
> être abandonné.

Le Pi ayant vocation à héberger d'autres services, on passe par une
redirection de port sur la box, avec un vrai nom de domaine et HTTPS. À faire
dans l'ordre — l'étape 0 conditionne tout le reste.

#### 0. Vérifier que c'est possible : êtes-vous derrière un CGNAT ?

Beaucoup d'abonnements grand public partagent une même adresse publique entre
plusieurs clients. Dans ce cas **aucune redirection de port ne peut
fonctionner**, quoi que vous fassiez sur la box.

```bash
curl -s https://api.ipify.org ; echo      # votre adresse publique vue d'Internet
```

Comparez-la avec l'adresse WAN affichée dans l'interface de votre box. Si
elles diffèrent, ou si l'adresse WAN commence par `100.64.` à `100.127.`, vous
êtes derrière un CGNAT : demandez une adresse publique à votre opérateur
(souvent gratuit sur demande), sinon seul un tunnel (VPN, Cloudflare Tunnel)
permettra l'accès distant.

#### 1. Un nom qui suit votre adresse

L'adresse publique d'une ligne résidentielle change. Il faut un DNS dynamique,
mis à jour par le Pi lui-même.

Le plus simple, gratuit : [DuckDNS](https://www.duckdns.org) → vous obtenez
`votrenom.duckdns.org` et un jeton.

```bash
mkdir -p ~/duckdns
cat > ~/duckdns/duck.sh <<'EOF'
#!/usr/bin/env bash
curl -fsS "https://www.duckdns.org/update?domains=VOTRENOM&token=VOTRE_JETON&ip=" -o ~/duckdns/duck.log
EOF
chmod 700 ~/duckdns/duck.sh
( crontab -l 2>/dev/null; echo "*/5 * * * * ~/duckdns/duck.sh >/dev/null 2>&1" ) | crontab -
~/duckdns/duck.sh && cat ~/duckdns/duck.log     # doit afficher : OK
```

Si vous possédez déjà un domaine, pointez un `CNAME` (par exemple
`veille.mondomaine.tn`) vers le nom DuckDNS : vous gardez votre nom, et la
mise à jour d'adresse reste automatique.

#### 2. Rediriger les ports 80 et 443 vers le Pi

Dans l'interface de la box : *NAT / Redirection de ports*.

| Port externe | Vers | Port interne | Protocole |
|---|---|---|---|
| 80 | 192.168.1.201 | 80 | TCP |
| 443 | 192.168.1.201 | 443 | TCP |

Les deux sont nécessaires : le 80 sert uniquement à Let's Encrypt pour
délivrer le certificat, le 443 porte le trafic. **Ne redirigez pas le 8765** —
il doit rester inaccessible depuis Internet, seul Caddy s'y adresse en local.

#### 3. Caddy en frontal, pour le HTTPS

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https curl
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
  | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
  | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

`/etc/caddy/Caddyfile`, en entier :

```
veille.mondomaine.tn {
    reverse_proxy 127.0.0.1:8765
}
```

```bash
sudo systemctl reload caddy
sudo journalctl -u caddy -n 20 --no-pager     # doit montrer le certificat obtenu
```

C'est tout : Caddy demande le certificat à Let's Encrypt, le renouvelle seul,
et redirige le HTTP vers le HTTPS.

**Pourquoi cette configuration marche telle quelle** : Caddy retransmet
l'en-tête `Host` d'origine sans le modifier. L'application compare l'`Origin`
annoncée par le navigateur à ce `Host` pour refuser les requêtes d'un site
tiers ; les deux valent `veille.mondomaine.tn`, la vérification passe, et les
boutons « Soumis » / « Écarter » fonctionnent. Vérifié en plaçant réellement
Caddy devant l'application : `POST /api/status` répond 200.

> Avec **nginx** ce serait différent : il remplace le `Host` par celui de
> l'amont, et toutes les écritures seraient refusées en 403. Il faudrait
> ajouter `proxy_set_header Host $host;` dans le bloc `location`.

#### 4. Durcir — le Pi est maintenant sur Internet

```bash
# le service ne doit plus écouter que sur la boucle locale : Caddy s'en charge
sed -i 's/^WEB_HOST=.*/WEB_HOST=127.0.0.1/' ~/Documents/tuneps-scrapper/.env
systemctl --user restart tuneps-web.service

# pare-feu : rien d'autre que le web et SSH
sudo apt install -y ufw fail2ban
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
sudo ufw enable

# SSH par clé uniquement, pas de mot de passe
sudo sed -i 's/^#*PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl restart ssh

# mises à jour de sécurité automatiques
sudo apt install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
```

Et un `WEB_PASSWORD` long et unique : c'est désormais la seule chose entre
Internet et vos données. Il circule chiffré grâce au HTTPS, mais il sera testé
par des robots — les scanners trouvent un nouveau domaine en quelques heures.

#### 5. Vérifier

```bash
ss -tlnp | grep 8765          # 127.0.0.1:8765 — PAS 0.0.0.0
sudo ufw status
curl -sI https://veille.mondomaine.tn | head -3
```

Puis, depuis un réseau extérieur (partage de connexion du téléphone, Wi-Fi
coupé) : `https://veille.mondomaine.tn`. Le cadenas doit être vert et le mot
de passe demandé.

#### Ce qui reste à surveiller

Un service exposé demande un peu d'entretien : `sudo apt upgrade` de temps en
temps, un coup d'œil à `sudo fail2ban-client status sshd` et à
`journalctl -u caddy | grep -i error`. Et gardez la sauvegarde hebdomadaire de
`data/tuneps.db` — c'est la seule chose qu'une réinstallation ne rendrait pas.

### Carte SD et sauvegarde

Les écritures sont minimes (quelques centaines de kilo-octets par jour) et le
journal est plafonné à 4 Mo par rotation, donc l'usure n'est pas un sujet. En
revanche `data/tuneps.db` contient tout l'historique et vos décisions
« soumis » / « écarté » : c'est la seule chose irremplaçable. Une copie
hebdomadaire suffit :

```bash
crontab -e
0 3 * * 0  sqlite3 ~/tuneps-scrapper/data/tuneps.db ".backup '/home/pi/sauvegardes/tuneps-$(date +\%F).db'"
```

(`.backup` de sqlite3 est sûr même si la veille écrit au même moment ; une
simple copie de fichier ne l'est pas.)

### Mettre à jour

```bash
cd ~/tuneps-scrapper && git pull
systemctl --user restart tuneps-web.service
```

Le minuteur relit le code à chaque exécution, il n'y a rien à redémarrer pour
lui. La base et le `.env` ne sont jamais touchés.

---

## Prix marché — reconstituer les prix des concurrents

Un onglet distinct, accessible par la bascule **Prix marché** en haut de page.
Il ne partage rien avec la veille sinon le fichier de base de données.

### Le problème

Un concurrent dépose **un seul montant** pour un marché qui contient plusieurs
de vos 16 articles. Chaque montant observé est donc une équation :

```
q₁·p₁ + q₂·p₂ + … + q₁₆·p₁₆ = montant déposé
```

Avec assez de marchés on pourrait résoudre le système. Sauf que les prix ne
sont pas constants : le même concurrent ne facture pas identiquement tous les
acheteurs. On ne cherche donc pas *la* solution, qui n'existe pas, mais
**l'ensemble des prix compatibles avec tout ce qui a été observé**, et on en
publie les bornes. Deux programmes linéaires par article.

Les bornes sont **déductives, pas statistiques** : sous l'hypothèse de
dispersion retenue, aucune valeur en dehors ne peut expliquer les montants
observés.

### Les cinq écrans

| Onglet | À quoi il sert |
|---|---|
| **Marchés** | saisir un marché : référence, acheteur, date, les quantités par article, puis une ligne par concurrent avec son montant |
| **Concurrents** | renommer, **fusionner** deux entrées qui désignent la même société, désigner la vôtre |
| **Articles** | renommer les 16 articles, et saisir **vos propres prix unitaires** |
| **Estimations** | les fourchettes par article et par concurrent |
| **Simulateur** | une composition → la fourchette de montant attendue de chaque concurrent |

### Remplir le jeu de données sans tout retaper

Le bouton **Importer depuis TUNEPS**, dans l'onglet Marchés, va chercher au
portail ce qu'il publie déjà : les soumissionnaires, leur **matricule fiscal**,
leurs montants, le rang, le lot. Vous indiquez le mois de départ, il vous montre
ce qu'il a trouvé, vous décochez ce que vous ne voulez pas, et il verse le reste.

Deux modes, et la différence de durée est considérable :

| Mode | Ce qu'il fait | Durée |
|---|---|---|
| **Importer depuis TUNEPS** | part des avis que la veille a **déjà retenus** en base : aucune requête pour cette phase | quelques dizaines de secondes |
| **Analyse approfondie du portail** | rebalaie le portail mois par mois — plusieurs milliers d'avis téléchargés par mois | plusieurs minutes |

Le mode rapide suffit pour la période couverte par la veille. L'analyse
approfondie sert à rattraper les mois **antérieurs à son installation** : à
lancer une fois, puis plus jamais.

Le bilan affiche le temps passé, découpé entre découverte et interrogation des
résultats. En cas de lenteur, on regarde ce chiffre au lieu de supposer.

Trois choses rendent l'interrogation rapide : **une seule requête par avis** (le
tableau chiffré, sans les drapeaux « oui/non » qui ne servent qu'à l'affichage),
les avis interrogés **en parallèle** avec une session HTTP par fil, et les avis
**déjà importés écartés avant tout appel réseau**. Un avis sans résultat publié,
lui, est réinterrogé à chaque fois : le portail publie au fil de l'eau.

**Il ne récupère pas les quantités par article** — le portail ne les publie pas
sous une forme exploitable, et le rapprochement avec vos articles demande votre
jugement. Les entrées importées arrivent donc marquées « à compléter » et
**n'entrent dans aucun calcul** tant que vous n'avez pas saisi leur composition.
La case « n à compléter » filtre la liste sur ce qui reste à faire.

Ce que chaque source publie réellement, mesuré sur le portail en septembre 2026 :

| Source | Ce qui est exposé | Proportion |
|---|---|---|
| Appels d'offres | tableau chiffré complet | environ 2 sur 3 |
| Consultations | les soumissionnaires, souvent **sans montant** | la version chiffrée est rare |

Les A.O. sont donc la source principale. Les avis sans montant ne sont pas
proposés à l'import — relancez plus tard, le portail publie au fil de l'eau.

**Un marché à plusieurs lots donne une entrée par lot.** Chaque lot a sa propre
composition et son propre montant par concurrent. Les additionner serait faux
dès qu'un concurrent n'a pas soumissionné sur tous les lots : son total ne
couvrirait pas la composition qu'on lui attribue, et l'écart irait fausser
l'estimation de tous ses autres marchés.

Sur les entrées importées, l'identité des concurrents repose sur le **matricule
fiscal** et non sur le nom : c'est exact, là où le rapprochement de graphies est
une heuristique. Le rapprochement par nom ne sert plus qu'aux saisies manuelles.

### Ajouter ou retirer des articles

L'onglet Articles n'est pas figé à 16 : le bouton **Ajouter un article** en crée
un, et la croix en supprime un — **à condition qu'il ne serve dans aucun
marché**, sinon la suppression viderait des observations sans prévenir. Le
calcul n'a jamais été câblé à 16 : il reçoit la liste des articles.

Un avertissement s'affiche sous le tableau, car chaque article est une inconnue
de plus. Ce qui compte est le rapport entre le nombre d'articles et le nombre de
marchés **exploitables** (ceux dont la composition est saisie) : à parts égales,
il y a autant d'inconnues que d'équations et les fourchettes n'ont plus aucune
valeur. Le calcul lui-même n'a jamais rien supposé du nombre d'articles —
`tests/test_market.py` le vérifie à 3, 8, 21 et 40 articles, et vérifie qu'un
article ajouté au catalogue ressort proprement « jamais observé » au lieu de
fausser quoi que ce soit.

### Ce qu'il faut comprendre pour s'en servir

**La largeur d'un intervalle est une information, pas un défaut.** Un article
vu dans deux marchés seulement ressortira avec une fourchette énorme. La
colonne « Marchés » dit combien d'observations contraignent chaque article :
c'est là qu'on lit ce qui manque.

**Deux articles toujours dans le même rapport de quantités ne sont jamais
séparables.** Si les articles 3 et 7 vont toujours par 1 pour 2, seule la
combinaison est identifiée ; leurs fourchettes individuelles resteront larges
quel que soit le nombre de marchés saisis. C'est une propriété de vos données,
pas une limite du calcul.

**La dispersion retenue n'est pas le plancher mesuré.** Le calcul mesure
d'abord le plus petit écart qui rend les montants cohérents, puis le corrige
vers le haut. La raison : les 16 prix libres absorbent une partie des écarts,
si bien que le plancher mesuré sous-estime la vraie dispersion. Sans cette
correction, mesuré sur données simulées dont les vrais prix étaient connus :

| Marchés | Dispersion réelle | Vrais prix dans l'intervalle |
|---|---|---|
| 40 | ±10 % | **4 %** |
| 60 | ±10 % | **15 %** |

Des fourchettes étroites, nettes, rassurantes — et fausses neuf fois sur dix.
Avec la correction la couverture remonte à 98–100 %. `tests/test_market.py`
verrouille ce comportement : un test témoin vérifie que le plancher brut
échoue, pour que personne ne « simplifie » le calcul plus tard.

**Les articles rares ne pénalisent plus les autres.** Un article vu dans un
seul marché est absorbé : cette équation-là peut être satisfaite exactement en
ajustant ce seul prix, elle n'apprend donc rien sur la dispersion. Le compter
gonflait la correction et élargissait les fourchettes de **tous** les articles.
Ces articles gardent leur propre fourchette — large, à juste titre — mais
sortent du décompte des inconnues. Mesuré à 21 articles / 26 marchés : les
articles fréquents se resserrent de 10 % à couverture inchangée. La carte
affiche « k inconnues pour n équations utiles » et liste les articles concernés.

**Le poids du temps.** Les prix dérivent. Une observation ancienne n'est pas
écartée, elle contraint moins : sa tolérance double à chaque demi-vie écoulée.
Réglable dans l'écran Estimations, 6 mois par défaut, 0 pour désactiver.

| Historique | Sans pondération | Demi-vie 6 mois |
|---|---|---|
| 5 mois | couverture 95 %, largeur 0,56 | 95 %, 0,55 |
| 24 mois | couverture **62 %**, largeur 0,84 | **92 %**, 0,64 |

Sur votre historique actuel, cela ne change presque rien — c'est mesuré. Sur
deux ans, sans cette pondération, deux tiers des prix sortiraient de leur
propre fourchette. Autant l'avoir en place avant d'en avoir besoin.

**Le simulateur n'additionne pas les fourchettes.** Sommer les intervalles
article par article ignorerait les liens entre les prix et donnerait un
résultat bien plus large que la réalité ; l'optimisation porte directement sur
le total.

### Vérifier avant de s'en servir

Cochez « c'est nous » sur votre société dans **Concurrents**, saisissez vos
prix unitaires réels dans **Articles**, et saisissez vos propres montants comme
ceux des autres. L'écran Estimations compare alors les fourchettes calculées à
vos vrais prix, article par article.

Si vos prix ne tombent pas dans les fourchettes, **le modèle est faux et il ne
faut pas se fier aux estimations des autres concurrents** : soit un montant est
mal saisi, soit vos prix ont changé sur la période couverte, soit la dispersion
retenue est trop basse. C'est le seul garde-fou honnête dont vous disposez.

### Le rapprochement des noms

TUNEPS publie les raisons sociales en texte libre : « STE ALPHA TEXTILE SARL »,
« Société Alpha-Textile » et « ALPHA TEXTILES » sont la même entreprise. Elles
sont rapprochées automatiquement (accents, casse, formes juridiques, distance
d'édition), et toutes les graphies rencontrées sont conservées comme alias.

Ce rapprochement se trompe parfois, **et un échec ne se voit pas** : un
concurrent scindé en deux garde la moitié de ses équations, sans rien
signaler. D'où l'écran Concurrents et son bouton de fusion — passez-le en revue
après une série de saisies. Une fusion ne s'annule pas ; si les deux entrées
ont un montant sur le même marché, celui de l'absorbé est perdu et la page le
dit.

### Installer scipy

C'est la seule dépendance externe du projet, et elle n'est requise que par cet
onglet : la veille, les e-mails et le suivi fonctionnent sans elle.

```bash
# Debian, Raspberry Pi OS — paquet précompilé, quelques secondes
sudo apt install -y python3-scipy
```

Si le venv du projet a été créé sans accès aux paquets système, il ne le verra
pas. Recréez-le :

```bash
cd ~/Documents/tuneps-scrapper
rm -rf .venv
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
systemctl --user restart tuneps-web.service
```

Évitez `pip install scipy` sur le Pi : sans roue précompilée, la compilation
peut durer une heure. Sans scipy, l'onglet répond `503` avec le message
d'installation ; le reste de l'application est intact.

## Comment ça marche

TUNEPS expose une API JSON publique, sans authentification, que le portail
Angular utilise lui-même :

| Ressource | Endpoint |
|---|---|
| Appels d'offres | `POST /api2/portail/bid/master/data` |
| Consultations | `POST /api2/portail/vSpShopMaster/data` |

Le corps de requête est l'objet de recherche de l'application :

```json
{"dataSearch": [{"key": "shopNmFr", "value": "%drapeau%", "specificSearch": "like"}],
 "listSort": [], "listCol": []}
```

> Piège : `"specificSearch": "LIKE"` en majuscules n'est **pas** un LIKE —
> c'est une égalité stricte, sensible à la casse. Seul `"like"` en minuscules
> accepte les jokers `%` et ignore la casse.

Il n'existe pas d'opérateur de comparaison de dates. En revanche le numéro
d'avis encode l'année et le mois (`20260900572`, `S20260900001`) : un `like`
sur `202609%` renvoie donc tout le mois en quelques centaines de lignes.
C'est ce qui permet une veille légère — environ 4 requêtes et moins de
2 Mo par exécution, au lieu des 150 Mo qu'imposerait le téléchargement
complet des 300 000 avis de l'historique.

Deux modes :

- **`sweep`** (défaut) — récupère le mois courant + les mois précédents, puis
  applique le dictionnaire **en local**, avec tolérance aux fautes. C'est le
  seul mode qui rattrape les intitulés mal orthographiés.
- **`keywords`** — interroge le serveur terme par terme sur tout l'historique.
  Plus rapide et exhaustif dans le temps, mais aveugle aux fautes de frappe.
  Utile pour un rattrapage initial.

### Le certificat de TUNEPS

`www.tuneps.tn` ne renvoie pas sa chaîne de certificats complète : il envoie
son certificat final sans l'intermédiaire qui le relie à une autorité racine
connue. Les navigateurs masquent le défaut — quand un maillon manque, Chrome
va le télécharger tout seul à l'adresse inscrite dans l'extension
*Authority Information Access* du certificat. Python, curl et OpenSSL ne le
font pas, d'où :

```
SSLError: certificate verify failed: unable to get local issuer certificate
```

`tuneps/tlsfix.py` fait ce que fait le navigateur : il lit le certificat
présenté, y trouve l'adresse de l'émetteur, télécharge les maillons
manquants et écrit un magasin de confiance local dans
`data/tuneps-ca.pem`. **La vérification TLS reste active** — on comble un
trou, on ne désactive pas le contrôle. C'est automatique et fait une seule
fois ; ensuite le magasin est réutilisé.

En dernier recours seulement, `verify_ssl: false` dans `config.yaml`
désactive complètement le contrôle. À éviter : plus rien ne garantit alors
que vous parlez bien à TUNEPS.

### Le dictionnaire

`tuneps/keywords.py`, en quatre niveaux :

| Niveau | Effet |
|---|---|
| `CORE_FR` / `CORE_AR` / `CORE_EN` | un seul terme suffit → **correspondance forte** |
| `SECONDARY` | métier de l'impression ; il en faut deux, ou un + un terme de contexte → **à vérifier** |
| `DEMOTE` | fait passer une correspondance forte en « à vérifier » (signalétique métallique, enseignes lumineuses, tampons) |
| `EXCLUSIONS` | annule complètement la détection |

Les intitulés sont normalisés avant comparaison : minuscules, accents latins
retirés, diacritiques arabes retirés, `أ إ آ → ا`, `ة → ه`, `ى → ي`.

### Pièges réels traités

Repérés en analysant les avis 2026 effectivement publiés :

- **`إعلامية` (informatique) contient `أعلام` (drapeaux).** « اقتناء معدات
  إعلامية » revient constamment sur TUNEPS. Résolu par un appariement au
  niveau du mot, avec gestion des préfixes arabes (`ال`, `بال`, `وال`…),
  plus une exclusion explicite.
- **`نباتات زينة` = plantes ornementales**, pas décoration textile. Exclu.
- **`خزينة` (trésorerie) contient `زينة` (décoration).** Résolu par la même
  frontière de mot.
- **`زينة ضوئية` / enseignes lumineuses** = travaux d'électricien →
  rétrogradé en « à vérifier », pas supprimé.
- **Tampons, cachets, panneaux de signalisation** → rétrogradés, sauf si
  l'avis mentionne du tissu (`tissu`, `bâche`, `قماش`, `خياطة`) : dans ce cas
  la correspondance forte est maintenue.
- **Fautes de frappe réelles** : `drapeux`, `drappeaux`, `Avquisition
  drapeaux`, `guirlands`, `BANDROLLES`, `Drapeaux Tunisiee` — toutes
  rattrapées par l'appariement flou.

### Réglages fins

Dans `config.yaml` :

```yaml
fuzzy_threshold: 0.86   # 0.90 = strict, 0.80 = tolérant (plus de bruit)
months_back: 1
extra_keywords: []      # vos propres termes, déclencheurs à eux seuls
extra_exclusions: []    # faux amis à écarter
```

Pour tester l'effet d'un réglage sans rien envoyer :

```bash
./veille check "acquisition de drapaux et guirelandes"
```

---

## Structure

```
tuneps-scrapper/
├── veille                  lanceur (utilise .venv automatiquement)
├── scripts/pre-commit      garde-fou Git : bloque .env et la base
├── install.sh              installation + minuteur systemd
├── run_tests.sh            toutes les suites de tests
├── config.yaml             réglages
├── .env                    identifiants e-mail (jamais partagé)
├── tuneps/
│   ├── client.py           API TUNEPS, fenêtrage mensuel
│   ├── keywords.py         le dictionnaire — c'est ici qu'on ajuste
│   ├── matcher.py          normalisation FR/AR/EN + appariement flou
│   ├── store.py            SQLite : mémoire des avis déjà signalés
│   ├── results.py          résultats publiés : soumissionnaires, attributaire
│   ├── dossier.py          dossier d'un avis : détail, pièces, aperçu, purge
│   ├── market.py           identité des concurrents : normalisation, rapprochement
│   ├── market_import.py    versement des résultats TUNEPS dans le jeu de données
│   ├── pricing.py          fourchettes de prix par programmation linéaire
│   ├── report.py           rendu HTML de l'e-mail et du rapport
│   ├── notify.py           envoi SMTP + notification de bureau
│   ├── webapp.py           serveur local de l'interface de suivi
│   ├── webui.html          la page (tableau, onglets, filtres)
│   ├── tlsfix.py           complète la chaîne de certificats tronquée de TUNEPS
│   └── cli.py              ligne de commande
├── tests/
│   ├── corpus.py           85 intitulés réels étiquetés à la main
│   ├── test_matcher.py     dictionnaire et fautes de frappe
│   ├── test_corpus.py      taux de détection sur données réelles
│   ├── test_pipeline.py    parsing → matching → base → HTML
│   ├── test_tls.py         rejoue la panne de certificat et sa réparation
│   ├── test_web.py         serveur local : onglets, persistance, refus tiers
│   ├── test_results.py     résultats : lecture du portail, cache, page
│   ├── test_dossier.py     dossiers : portail rejoué, disque, purge, HTTP, page
│   ├── test_market.py      prix marché : couverture des fourchettes, API, écran
│   └── test_deadlines.py   comptes à rebours : page et e-mail d'accord
├── data/                   base SQLite, journal, dossiers des avis
└── reports/                rapports HTML horodatés
```

## Dépannage

| Symptôme | Cause probable |
|---|---|
| `Authentification SMTP refusée` | mot de passe d'application manquant ou validation en deux étapes non activée |
| Aucun avis trouvé, exécution instantanée | TUNEPS injoignable — voir `data/tuneps.log` |
| `CERTIFICATE_VERIFY_FAILED` / `unable to get local issuer certificate` | chaîne TLS incomplète côté TUNEPS — réparée automatiquement, voir plus bas ; sinon `./veille doctor` |
| Trop de faux positifs | montez `fuzzy_threshold` à `0.90`, ou ajoutez le terme gênant dans `extra_exclusions` |
| Un avis a été manqué | `./veille check "l'intitulé"` montre ce que le moteur a vu ; ajoutez le terme dans `extra_keywords` |

Le portail est un service public : la veille reste volontairement légère
(quelques requêtes espacées, trois fois par jour). Inutile de la lancer
toutes les cinq minutes — les avis y sont publiés au fil de la journée
ouvrable et les délais de dépôt se comptent en semaines.
