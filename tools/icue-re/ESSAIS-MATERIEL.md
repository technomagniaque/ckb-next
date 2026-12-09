# Essais sur la souris — à lancer par Antigravity (Z640)

Préparés par Claude le 2026-12-09 (Étienne : « les essais sur le matériel sont lancés par
Antigravity »). Outils : `tools/icue-re/outils/` de la branche `feat/bragi-hwprofiles`
(`technomagniaque/ckb-next`). Tests hors ligne : `python3 -m unittest test_bragi_hwprofile` → 16 OK.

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

## Essai 2 — modification réversible du DPI sniper (simulation puis réel)

```bash
python3 bragi_hwprofile.py --peripherique $H modifier 1 --dpi sniper=800            # simulation : n'écrit rien
python3 bragi_hwprofile.py --peripherique $H modifier 1 --dpi sniper=800 --ecrire   # réel
python3 bragi_hwprofile.py --peripherique $H afficher 1                              # sniper doit valoir 800
```
Contrôle physique : maintenir le bouton « sniper » de la souris → le pointeur doit ralentir à 800
au lieu de 400 (mode matériel). Puis **retour à l'état d'origine** depuis la sauvegarde automatique
affichée (`sauvegarde automatique : …avant-modification-profil-1`) :
```bash
python3 bragi_hwprofile.py --peripherique $H restaurer <dossier de la sauvegarde automatique>          # simulation
python3 bragi_hwprofile.py --peripherique $H restaurer <dossier de la sauvegarde automatique> --ecrire
python3 bragi_hwprofile.py --peripherique $H afficher 1                              # sniper = 400
```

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
