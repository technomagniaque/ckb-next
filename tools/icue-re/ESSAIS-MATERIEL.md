# Essais sur la souris — à lancer par Antigravity (Z640)

Préparés par Claude le 2026-12-09 (Étienne : « les essais sur le matériel sont lancés par
Antigravity »). Outils : `tools/icue-re/outils/` de la branche `feat/bragi-hwprofiles`
(`technomagniaque/ckb-next`). Tests hors ligne : `python3 -m unittest test_bragi_hwprofile` → 28 OK.

Matériel : récepteur `1b1c:2b00` sur le Z640, interface Bragi = `hidraw` page `0xFF42` usage 1
(`/dev/hidraw3` le 2026-12-08 — **vérifier avant** : le numéro change si on rebranche) :

```bash
for h in /sys/class/hidraw/hidraw*; do echo "$(basename $h) $(grep -h HID_ID $h/device/uevent) $(od -An -tx1 -N4 $h/device/report_descriptor)"; done
# la bonne ligne : HID_ID=0003:00001B1C:00002B00 et descripteur « 06 42 ff 09 01 »
```

Règles : un essai à la fois, dans l'ordre ; **s'arrêter au premier résultat inattendu** et envoyer la
sortie complète à Claude (fil MQTT `ckb-next-hwprofiles` ou à Étienne). Rien d'autre que ces
commandes. Aucun iCUE, aucun ckb-next lancé pendant les essais (accès concurrent au récepteur).

```bash
cd ~/Projets/ckb-next && git fetch origin feat/bragi-hwprofiles && git checkout feat/bragi-hwprofiles
cd tools/icue-re/outils && python3 -m unittest test_bragi_hwprofile   # doit afficher OK
H=/dev/hidraw3   # à corriger selon la vérification ci-dessus
```

## Essai 1 — lecture seule (aucun risque)

```bash
python3 bragi_hwprofile.py --peripherique $H lister
python3 bragi_hwprofile.py --peripherique $H afficher 1
python3 bragi_hwprofile.py --peripherique $H sauvegarder ~/Projets/icue-re/sauvegardes/$(date +%F_%H-%M-%S)_essai1
```
Attendu : 5 emplacements, profil 1 « HW Profile 1 » (9 fichiers), DPI 2000/3000/5000/8000/20000,
sniper 400 ; `sauvegarde écrite dans …`. La souris doit fonctionner normalement après.

## Essai 2 — écriture réversible et contrôle physique

La Scimitar Elite Wireless SE **n'a pas de bouton « sniper »** : le palier sniper existe dans le
fichier `0x6d68` mais aucun bouton ne l'active par défaut. Le contrôle physique se fait donc sur
un palier 1-5, que le bouton central (16) fait défiler (le voyant prend la couleur du palier :
palier 1 = rouge `#ff0000`).

2a — écriture et relecture (fait le 2026-12-08 19:26 EST : sniper 400 → 800, relu à l'identique) :
```bash
python3 bragi_hwprofile.py --peripherique $H modifier 1 --dpi sniper=800            # simulation
python3 bragi_hwprofile.py --peripherique $H modifier 1 --dpi sniper=800 --ecrire   # réel
```
2b — retour à l'état d'origine depuis la sauvegarde automatique affichée :
```bash
python3 bragi_hwprofile.py --peripherique $H restaurer <dossier …avant-modification-profil-1> --ecrire
python3 bragi_hwprofile.py --peripherique $H afficher 1                              # sniper = 400
```
2c — contrôle physique : palier 1 de 2000 à 400 DPI.
```bash
python3 bragi_hwprofile.py --peripherique $H modifier 1 --dpi 1=400 --ecrire
```
Faire défiler les paliers avec le bouton central jusqu'au voyant rouge (palier 1) : le pointeur
doit être nettement plus lent qu'avant (Étienne vérifie). Puis restaurer depuis la nouvelle
sauvegarde automatique et vérifier `afficher 1` (palier 1 = 2000).

## Essai 3 — format de CreateFile / RemoveFile (seulement si 1 et 2 sont bons)

```bash
python3 bragi_essais_fichiers.py --peripherique $H --journal ~/Projets/icue-re/sauvegardes/$(date +%F_%H-%M-%S)_essai3.json
echo "code de sortie : $?"
```
Ce que fait l'essai : sauvegarde, puis création d'un fichier d'essai `0x7f7f` (zone libre inutilisée)
selon deux formats possibles, écriture/relecture de 14 octets, suppression, contrôle que
`FileListing` et `ProfilesList` reviennent à l'identique. Les identifiants sont choisis pour qu'une
mauvaise interprétation des octets ne vise jamais un fichier système. Codes de sortie :
0 = création et suppression confirmées ; 4 = aucun format de création accepté (rien n'a changé) ;
5 = fichier créé mais suppression non confirmée (le fichier d'essai reste, sans effet sur le
profil) ; 1, 2, 3 = arrêt de sécurité. **Envoyer le fichier journal `.json` à Claude dans tous les
cas.** Ne jamais essayer d'autre format de suppression sans accord.

## Essai 3b — nouvelles hypothèses pour CreateFile (après l'essai 3 du 2026-12-08)

Résultat de l'essai 3 : `[0b 7f 7f]` et `[0b 01 7f 7f]` → statut 1 (`InvalidArgument`) : la
commande existe (sinon statut 4) mais les arguments ne conviennent pas. Rien n'a été créé ; état intact.
Hypothèses essayées dans l'ordre par la même commande (le script s'arrête au premier succès) :

- C `[0b 69 6d]` : identifiant libre **suivant** (0x6d69, après 0x6d68) ;
- D `[0b 69 6d 0e 00 00 00]` : identifiant suivant **+ taille sur 32 bits** (14 octets) ;
- E `[0b 7f 7f 0e 00 00 00]` : 0x7f7f + taille.

Toute autre lecture de ces octets vise un handle invalide (0x69, 0x7f) ou un fichier libre inutilisé.
En cas de succès : écriture/relecture de 14 octets, suppression `[0c lo hi]`, contrôle du retour à
l'identique. Mêmes codes de sortie ; envoyer le journal `.json` à Claude.

```bash
cd ~/Projets/ckb-next && git pull && cd tools/icue-re/outils && python3 -m unittest test_bragi_hwprofile
python3 bragi_essais_fichiers.py --peripherique $H --journal ~/Projets/icue-re/sauvegardes/$(date +%F_%H-%M-%S)_essai3b.json
echo "code de sortie : $?"
```

**Résultat de l'essai 3b (2026-12-08 21:50 EST, Claude du Z640, code de sortie 0)** : CreateFile =
`[0b <FileId u16 LE>]` sans taille, accepté pour l'identifiant suivant (`0x6d69`), 16 octets réservés,
fichier ajouté à `FileListing` ; RemoveFile = `[0c <FileId u16 LE>]` ; `ProfilesList` jamais modifiée ;
état revenu à l'identique.

## Essai 4 — créer, activer et effacer un profil (à lancer seulement sur ordre du coordinateur)

Code : `bragi_hwprofile.py` (`creer`, `activer`, `effacer`). La copie suit **seulement** les champs de
référence connus (racine `1e f1` : 12 u16 à l'offset 6 ; affectation `3d ac` : champ fichier de chaque
entrée de 8 octets ; conteneur `0b b1 01` : offset 9) ; le blob zlib `0b b1 02`, les propriétés `3d d4`,
les actions `6e 07`, les indicateurs `af 0b` et les éclairages vides `69 6c` sont copiés tels quels.
Une couche inconnue fait refuser la copie. Ordre : CreateFile des 9 fichiers un par un (identifiant
suivant), écriture et relecture de chacun, **ProfilesList en dernier** ; en cas d'erreur, ProfilesList
rétablie puis RemoveFile des fichiers créés dans l'ordre inverse. Effacement : ProfilesList d'abord
(emplacement à 0), puis RemoveFile ; refusé pour le profil actif et pour le dernier profil.

Inconnues que l'essai doit lever : la souris accepte-t-elle une ProfilesList écrite par l'hôte sans
mise à jour du journal `FileChangesJournal` (0x25) ? Le changement de profil actif (0x6e) est-il
accepté en mode matériel et appliqué tout de suite ?

```bash
S=~/Projets/icue-re/sauvegardes
python3 bragi_hwprofile.py --peripherique $H sauvegarder $S/$(date +%F_%H-%M-%S)_avant-essai4
python3 bragi_hwprofile.py --peripherique $H creer 2 --depuis 1 --nom "Essai 2"            # simulation
python3 bragi_hwprofile.py --peripherique $H creer 2 --depuis 1 --nom "Essai 2" --ecrire   # 4a
python3 bragi_hwprofile.py --peripherique $H lister                                        # 1 et 2 occupés
python3 bragi_hwprofile.py --peripherique $H afficher 2                                    # mêmes DPI que 1
python3 bragi_hwprofile.py --peripherique $H activer 2 --ecrire                            # 4b
python3 bragi_hwprofile.py --peripherique $H lister                                        # actif = 2
python3 bragi_hwprofile.py --peripherique $H activer 1 --ecrire                            # 4c
python3 bragi_hwprofile.py --peripherique $H effacer 2                                     # simulation
python3 bragi_hwprofile.py --peripherique $H effacer 2 --ecrire                            # 4d
python3 bragi_hwprofile.py --peripherique $H sauvegarder $S/$(date +%F_%H-%M-%S)_apres-essai4
```

Contrôle du retour à l'identique (les fichiers `.bin` et leurs empreintes doivent être égaux,
seule la date de `index.json` change) :

```bash
cd $S && A=$(ls -d *_avant-essai4 | tail -1) && B=$(ls -d *_apres-essai4 | tail -1) \
  && (cd $A && sha256sum *.bin) > /tmp/a.sha && (cd $B && sha256sum *.bin) > /tmp/b.sha \
  && diff /tmp/a.sha /tmp/b.sha && echo "IDENTIQUE"
```

Arrêt au premier résultat inattendu (statut non nul, relecture différente, `lister` incohérent) ;
envoyer toute la sortie au coordinateur. Retour arrière manuel si un fichier d'essai reste :
`effacer 2 --ecrire` (si le profil 1 est actif) ou, pour un fichier orphelin, ordre explicite du
coordinateur (RemoveFile n'est pas exposé seul en ligne de commande).

## Essai 5 — index matériel des boutons (préparé le 2026-12-09, NON EXÉCUTÉ, sur ordre du coordinateur)

But : trouver l'index matériel u8 (0 à 16) de chaque bouton. La souris en a **17** : le fichier global
`KeyMappings` (FileId 2), lu le 2026-12-09 (`sauvegardes/2026-12-09_21-51-56_keymappings`), fait 17
octets, tous à `01` (ReportOnStdWhenKeyPressed).

Méthode : le profil 2 « Essai index » est créé par copie du profil 1. On affecte aux index 5 à 15 une
touche distincte sans effet, F13 à F23 (HID 0x68 à 0x72), en RemapWhilePressed (0x61). Leur
rapport natif est mis à 0 dans la couche `af 0b` du profil, comme iCUE l'a fait pour les boutons 3
et 4 du profil 1. Les index 0 à 4 restent intacts (clics, DPI, profil). L'index 16 n'est pas
affecté : il est repéré par élimination (il garde son rapport natif). On active le profil 2,
Étienne appuie sur chaque bouton, et l'écoute note quelle touche F sort.

Confidentialité : l'écoute (`bragi_ecoute_slipstream.py`) n'ouvre **que** les interfaces dont le
nom contient « CORSAIR SLIPSTREAM » **et** d'identifiant 1b1c:2b00 (event4 à event7 le 2026-12-09).
Aucun autre clavier n'est ouvert. Pas de `sudo` : `eti` est dans le groupe `input`.

```bash
cd ~/Projets/ckb-next/tools/icue-re/outils
# 0) conditions : aucun ckb-next ni iCUE ; trouver l'interface Bragi (page 0xFF42 usage 1)
pgrep -a -i 'ckb|icue' || echo OK
for h in /sys/class/hidraw/hidraw*; do echo "$(basename $h) $(grep HID_ID $h/device/uevent) $(od -An -tx1 -N5 $h/device/report_descriptor)"; done
H=/dev/hidraw3            # celui qui affiche 1B1C:2B00 et « 06 42 ff 09 01 »
S=~/Projets/icue-re/sauvegardes
python3 -m unittest test_bragi_hwprofile test_bragi_affectations       # 48 tests OK
# 1) sauvegarde de référence
python3 bragi_hwprofile.py --peripherique $H sauvegarder $S/$(date +%F_%H-%M-%S)_avant-essai5
# 2) profil 2 par copie (simulation puis écriture)
python3 bragi_hwprofile.py --peripherique $H creer 2 --depuis 1 --nom "Essai index"
python3 bragi_hwprofile.py --peripherique $H creer 2 --depuis 1 --nom "Essai index" --ecrire
# 3) affectations 5→F13 … 15→F23 (simulation, relire le plan, puis écriture)
B=""; for i in $(seq 5 15); do B="$B --bouton $i=F$((i + 8))"; done
python3 bragi_affectations.py --peripherique $H affecter 2 $B
python3 bragi_affectations.py --peripherique $H affecter 2 $B --ecrire
python3 bragi_affectations.py --peripherique $H afficher 2               # 13 entrées, rapports 3-15 à 0
# 4) activer le profil 2, puis écouter pendant qu'Étienne appuie sur chaque bouton, un par un
python3 bragi_hwprofile.py --peripherique $H activer 2 --ecrire
python3 bragi_ecoute_slipstream.py --duree 300 --journal $S/$(date +%F_%H-%M-%S)_essai5-ecoute.txt
# 5) retour : profil 1, effacement du 2, sauvegarde finale
python3 bragi_hwprofile.py --peripherique $H activer 1 --ecrire
python3 bragi_hwprofile.py --peripherique $H effacer 2
python3 bragi_hwprofile.py --peripherique $H effacer 2 --ecrire
python3 bragi_hwprofile.py --peripherique $H sauvegarder $S/$(date +%F_%H-%M-%S)_apres-essai5
# 6) comparaison : mêmes .bin, mêmes empreintes, même espace libre
cd $S && A=$(ls -d *_avant-essai5 | tail -1) && B=$(ls -d *_apres-essai5 | tail -1) \
  && diff <(cd $A && ls) <(cd $B && ls) && diff <(cd $A && sha256sum *.bin) <(cd $B && sha256sum *.bin) && echo IDENTIQUE
```

Plan attendu (vérifié hors ligne sur la fausse souris, `test_essai5_complet_retour_identique`) :
- le profil 2 occupe 0x6d69 à 0x6d71, les 11 actions 0x6d72 (index 5, F13) à 0x6d7c (index 15, F23) ;
- l'effacement supprime 20 fichiers (0x6d69 à 0x6d7c) et rend l'état d'avant, octet pour octet.

Relevé à faire pendant l'étape 4, bouton par bouton (Étienne nomme le bouton, l'écoute donne la
touche) : touche F13+k ⇒ index 5+k. Le clic gauche, le clic droit et la molette doivent rester
normaux, le bouton DPI doit changer le palier, le bouton de profil doit passer au profil suivant.
Attention : si on appuie sur le bouton de profil pendant l'étape 4, le profil actif change ; il faut
alors revenir au profil 2 avant de continuer, et refaire `activer 1` à la fin dans tous les cas.

Inconnues levées par l'essai : la souris accepte-t-elle une table `0xac3d` plus longue que
l'originale (réécriture à une autre taille) ? une couche `af 0b` modifiée ? des actions clavier
ajoutées par l'hôte ? Arrêt au premier résultat inattendu ; retour arrière : `activer 1 --ecrire`,
puis `effacer 2 --ecrire`.

### Résultat de l'essai 5 (2026-12-10, Z640, Claude du CT 100 par SSH, Étienne aux boutons)

- Premier passage F13-F23 : les appuis arrivent sur `hidraw6` (interface clavier « bitmap » du récepteur)
  mais **paquets vides** : le descripteur de `hidraw6` ne couvre que les codes `0x00`-`0x67` (+ `0x87`-`0x8e`) ;
  F13-F23 (`0x68`-`0x72`) ne peuvent pas y être rapportés. **Toute affectation clavier doit rester dans
  `0x00`-`0x67`, `0x87`-`0x8e`, ou les modificateurs `0xe0`-`0xe7`.**
- Second passage, lettres A-L sur les index 5-16 (profil 2 « Essai index ») : **boutons latéraux 1 à 12 =
  index 5 à 16** (1→5, 2→6 … 12→16), confirmé par Étienne, par blocs de 3 (abc, def, ghi, jkl).
- Index 0 à 4 = boutons du dessus (3 = DPI, 4 = profil suivant dans le profil 1 ; 0-2 supposés clics
  gauche/droit/molette, non touchés).
- Les boutons latéraux sans affectation n'envoient rien d'exploitable sur les interfaces standard (rapport
  natif = canal vendeur) : en mode matériel, **chaque bouton latéral doit être affecté explicitement**.
- Retour : profil 1 actif, profil 2 effacé, sauvegardes `2026-12-10_18-20-47_avant-essai5` et
  `2026-12-10_18-27-09_apres-essai5` : **IDENTIQUE** (mêmes fichiers, mêmes SHA-256).

### Table d'Étienne écrite dans les 5 profils (2026-12-10 18:37-18:38, Z640)

- Essai sur un profil 2 d'abord (consumer type 3 vérifié : rapports `02 cd 00`, `02 b5 00`, `02 b6 00` sur
  `hidraw6`), validé par Étienne bouton par bouton ; 7 changé de Méta+T à Méta+D à sa demande.
- Table (index = bouton latéral + 4) : 1 précédent, 2 lecture/pause, 3 suivant (consumer `0xb6`/`0xcd`/`0xb5`) ;
  4-6 libres (réservés) ; 7 Méta+D ; 8 Méta+W ; 9 F12 ; 10 Ctrl+Méta+Gauche ; 11 Méta+G ;
  12 Ctrl+Méta+Droite ; dessus inchangé (3 = DPI cycle, 4 = profil suivant).
- Profil 1 modifié (profil 2 actif pendant l'écriture), profils 3-5 créés par copie du 1, profil 2 = même
  table ; 11 entrées dans chacun ; profil 1 actif. Sauvegardes `2026-12-10_18-37-45_avant-table-5-profils`
  et `2026-12-10_18-38-27_table-5-profils-ecrite`.

### Correction : boutons 8 et 11 échangés (2026-12-10 18:43, demande d'Étienne)

- 8 = Méta+G (vue en grille, index 12), 11 = Méta+W (aperçu, index 15), dans les 5 profils.
- Réécriture en place des deux fichiers d'action de chaque profil (contenu contrôlé avant, relu après, aucun
  fichier créé ni effacé) : `outils/bragi_echanger_8_11.py` (profil actif refusé : profil 2 activé le temps
  d'écrire le 1). Sauvegardes automatiques `2026-12-10_18-43-01_avant-echange-8-11` (profils 2-5) et
  `2026-12-10_18-43-04_avant-echange-8-11` (profil 1) ; état final `2026-12-10_18-43-36_etat-final-8-11-echanges`.
