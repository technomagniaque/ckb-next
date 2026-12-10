# Construire le nouveau ckb-next (profils matériels Bragi) — tout ce qu'on sait au 2026-12-10

Fiche de référence pour la suite du chantier `feat/bragi-hwprofiles` (PR brouillon n° 1 de
`technomagniaque/ckb-next`). Le protocole lui-même est dans `LISEZMOI.md` ; les essais sur la
souris dans `ESSAIS-MATERIEL.md` ; le journal complet dans apart-lab
`docs/journal-2026-12-08-ckb-next-profils-materiels.md` et le point de reprise
`docs/reprise-2026-12-10-coordination-pixel-souris.md`.

## 1. But (demande d'Étienne)

Une version de ckb-next qui **crée, modifie, efface, active et sauvegarde les 5 profils matériels**
de la Corsair Scimitar Elite Wireless SE (stockés dans la souris), au lieu de seulement piloter la
souris depuis l'hôte. Usage immédiat : boutons programmés dans la souris pour qu'elle marche pareil
partout, y compris en Bluetooth sur l'etituxedo (table au §6).

## 2. Matériel et identifiants

| Élément | Valeur |
|---|---|
| Récepteur | `1b1c:2b00` « CORSAIR SLIPSTREAM WIRELESS USB Receiver », firmware 7.6.59 |
| Souris | `1b1c:2b22` (sous-appareil du récepteur), firmware 7.8.11 |
| Interface Bragi | hidraw de la page vendeur `0xFF42` usage 1 (descripteur `06 42 ff 09 01`), `HID_ID=0003:00001B1C:00002B00` ; `/dev/hidraw3` sur le Z640 le 2026-12-09 (à revérifier : le numéro change) |
| Points d'accès USB | `0x04` (OUT) / `0x84` (IN), paquets de 64 octets |
| Adressage | octet 0 = `0x08` récepteur, `0x09` souris ; réponse = index d'appareil (0/1) ; sous hidraw, préfixe numéro de rapport `0x00` |
| Stockage | TotalStorage `0x3d`, FreeStorage `0x3e` ; fichiers libres `0x6d60`-`0x7fff` |
| Boutons | 16 physiques (12 latéraux, 2 clics, molette = bouton, 16 derrière la molette = paliers DPI). **Pas de bouton « sniper »** |
| Profil 1 d'usine (après purge) | « HW Profile 1 », fichiers `0x6d60`-`0x6d68`, DPI 2000/3000/5000/8000/20000, précision 400 ; seules affectations : bouton 3 → DPI (fonction 6, au relâchement), bouton 4 → profil suivant (fonction 8, à l'appui) |

## 3. Ce qui est prouvé sur la souris (outils Python, `outils/`)

- Lecture : propriétés (`bragi_get.py`), fichiers (`bragi_lire_fichier.py`), profils
  (`bragi_hwprofile.py lister|afficher|sauvegarder`).
- Écriture : `modifier` (DPI, couleurs), `restaurer`, `creer` (CreateFile n'accepte que
  max(FileListing)+1 ; taille u32 dans WriteBufferBegin), `effacer` (RemoveFile `[0c, id u16]`,
  ProfilesList réécrite par l'hôte), `activer` (`SET 0x6e` — **seulement en mode logiciel**,
  `InvalidState` en mode matériel ; on repasse ensuite au mode 1).
- Essai 4 : profil 2 créé, activé (Étienne a vu bleu + lent), retour au profil 1, profil 2 effacé ;
  empreintes SHA-256 et espace libre identiques à avant. 31 tests hors ligne (`test_bragi_hwprofile.py`).
- Affectations : format établi (`LISEZMOI.md` § « Affectations des boutons ») ; `bragi_affectations.py
  afficher|affecter` écrit (48 tests hors ligne avec `test_bragi_affectations.py`), **jamais lancé en
  écriture sur la souris**.
- `KeyMappings` (fichier 2, type `0x0baf`) lu : 17 entrées, toutes à 1 (ReportOnStd) → aucun bouton muet
  à ce niveau.

## 4. Ce qui n'est pas établi

- **Index matériels des 16 boutons** dans la table `0xac3d` : seuls 3 et 4 sont connus. Essai 5 prévu
  (`ESSAIS-MATERIEL.md`) : profil 2 « Essai index », index 5-15 → F13-F23, écoute pendant les appuis,
  retour à l'identique.
- **Boutons latéraux muets** : écoute du 2026-12-10 18:13-18:16 (180 s, entrées du seul récepteur
  Corsair, `bragi_ecoute_slipstream.py`) : **seuls des `BTN_LEFT` (usage `0x90001`) reçus**, aucun autre
  bouton, aucune touche clavier sur les interfaces « Keyboard » (`event5`, `event6`). À confirmer avec
  Étienne qu'il a bien appuyé sur 1-12 et 16 pendant l'écoute. Si oui : les boutons sans affectation
  n'envoient rien → la table `0xac3d` doit affecter **explicitement** chaque bouton (y compris les
  « défauts ») ; aucune valeur par défaut implicite à espérer du firmware.
- **Valeurs par défaut Corsair** : iCUE 4.33 n'a pas de fiche pour `0x2b22`/`0x2b00`
  (`DeviceSpecificDefaultActions` absent). Proposition à faire valider : latéraux 1-8 = touches 1-8
  (puis 9-12 selon la table d'Étienne), clic gauche/droit/milieu = boutons souris, 16 = paliers DPI.
- Le **blob `0x0bb1`** (XML cereal compressé zlib) est propre à iCUE ; le firmware ne semble pas s'en
  servir. Le garder intact à la copie ; ne pas le générer.

## 5. Interdits (sécurité du matériel)

- Ne jamais écrire ni effacer : Firmware 3, Bootloader 4, PairingId 5, WirelessEncryptionKey 6
  (et PairingIdV2 0x35). Ne jamais envoyer ApplyFirmware `0x10`, PairingControl `0x11`, ResetDefault `0x0f`.
- Toujours : sauvegarde complète (`bragi_hwprofile.py sauvegarder`) avant écriture ; simulation (`--simuler`)
  puis écriture ; relecture et comparaison des empreintes ; arrêt au premier résultat inattendu.
- Un seul programme à la fois sur l'interface : **aucun ckb-next-daemon ni iCUE** pendant les essais
  (le démon prend le récepteur et le nœud hidraw disparaît ; il faut l'arrêter et rebrancher le récepteur).
- Écoute des entrées : **seulement les nœuds du récepteur Corsair** (`bragi_ecoute_slipstream.py`),
  jamais le clavier d'Étienne.

## 6. Table de boutons demandée par Étienne (2026-12-09, la même dans les 5 profils)

| Bouton | Action | Octets de l'action `0x076e` (type 1 clavier) |
|---|---|---|
| 9 | F12 (Yakuake) | `6e 07 01 00 00 00 00 00 01 45` |
| 10 | Méta+Ctrl+Gauche (bureau de gauche) | `6e 07 01 00 00 00 00 00 03 e0 e3 50` |
| 11 | Méta+G | `6e 07 01 00 00 00 00 00 02 e3 0a` |
| 12 | Méta+Ctrl+Droite (bureau de droite) | `6e 07 01 00 00 00 00 00 03 e0 e3 4f` |
| autres | valeurs par défaut (à faire valider, §4) | |

ExecutionOption : `0x61` (tant que pressé) pour les touches ; `0x21` à l'appui, `0x02` au relâchement,
`0x29` bascule. Combinaison = une seule action clavier à plusieurs codes HID (modificateurs Ctrl G `0xe0`,
Méta G `0xe3`), pas de macro.

## 7. Compilation (ce qui a marché)

- **Règle d'Étienne** : compiler dans Docker sur l'etituxedo (prioritaire, 32 cœurs) ou le Z640, jamais
  sur une machine critique.
- Par le bus MQTT depuis le CT 100 : serveurs `tools/etituxedo/docker` (images `debian:trixie`,
  `agent-build/*`, montage `~/Projets/agent-builds`) et `tools/debian13z640eti/docker`
  (`ckb-next-deb-builder:trixie`) ; client autorisé `agent-agy-cli` (E8e). Outil côté CT 100 :
  apart-lab `outils/coordination/mcp_appel.py`.
- `image_build` est coupé à 30 s par la passerelle → conteneur durable `claude-ckb-next-build`
  (`debian:trixie`) : `apt-get build-dep ckb-next` une fois (marqueur `/opt/.deps-ok`), puis
  `/w/build-ckb-next.sh` (cmake + make `-j32`) lancé en arrière-plan et suivi par `container_exec`.
- Résultat : dépendances 1 min 28, compilation 7 s, `[100%] Built target ckb-next`,
  `ckb-next-daemon 0.6.2` démarre. Binaires : `~/Projets/agent-builds/ckb-next/build/bin/` (Tuxedo et Z640).
- Pour lancer le démon compilé sur le Z640 : bibliothèques `libquazip5-1t64`, `libxcb-ewmh2`,
  `libxcb-screensaver0` ; `sudo …/ckb-next-daemon --gid=996`.

## 8. État du démon C (commit `a24fc6f`)

- Ajouts : `P_SLIPSTREAM_DONGLE_2B00` (récepteur, `IS_DONGLE`, `USES_BRAGI`, `IS_WIRELESS`) et
  `P_SCIMITAR_ELITE_WL_SE 0x2b22` (comme la Scimitar Elite Bragi filaire : carte des touches, 5 zones,
  33000 DPI) dans `usb.h`, `usb.c`, `bragi_common.c`, `led_bragi.c` (zones « à vérifier »), `keymap.c`,
  `keymap_patch.c`. Pas `USES_BRAGI_LARGE` (64 octets).
- **Problème ouvert** : le récepteur et la souris sont détectés, mais **toutes les lectures Bragi
  expirent** (points d'accès `0x04`/`0x84` corrects). Cause non cherchée (coût en jetons, voie mise de
  côté le 2026-12-09). Pistes : le démon parle par libusb/usbfs et non par hidraw — vérifier le préfixe
  de rapport, l'octet d'adresse `0x08`/`0x09` pour le sous-appareil, l'interface réclamée (page `0xFF42`),
  et comparer octet par octet avec les paquets des outils Python, qui marchent.

## 9. Plan d'intégration proposé (à valider par Étienne)

1. Terminer la preuve sur la souris avec les outils Python (essai 5, puis écriture de la table §6 dans
   les 5 profils, contrôle à la main, réappairage Bluetooth).
2. Corriger les expirations du démon (§8), sinon aucune fonction matérielle n'est utilisable dans ckb-next.
3. Porter en C dans `src/daemon/` (nouveau `bragi_hwprofile.c`) : lister, lire, sauvegarder, créer,
   effacer, activer, écrire les affectations — même séquence que `bragi_hwprofile.py` (mode logiciel →
   opérations → relecture → mode matériel), mêmes interdits (§5).
4. Commandes du démon (FIFO `cmd`) et interface Qt : onglet « Profils matériels » (5 emplacements,
   copier/effacer/activer, sauvegarde/restauration en fichiers `.bin`, éditeur de boutons).
5. Les tests hors ligne Python (`donnees-test/`) servent de vecteurs pour les tests du code C.
