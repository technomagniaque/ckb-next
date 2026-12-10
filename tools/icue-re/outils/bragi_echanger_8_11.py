"""Échange les actions des boutons latéraux 8 (index 12) et 11 (index 15) dans les profils donnés.
Réécrit en place deux fichiers d'action par profil, après contrôle de leur contenu actuel."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path.home() / "Projets/ckb-next/tools/icue-re/outils"))
import bragi_hwprofile as bh
W = bytes.fromhex("6e07010000000000" "02e31a")
G = bytes.fromhex("6e07010000000000" "02e30a")
CIBLES = {1: (0x6d7f, 0x6d82), 2: (0x6d76, 0x6d79), 3: (0x6d91, 0x6d94), 4: (0x6da3, 0x6da6), 5: (0x6db5, 0x6db8)}
profils = [int(x) for x in sys.argv[1].split(",")]
ecrire = "--ecrire" in sys.argv
t = bh.TransportHidraw("/dev/hidraw3")
b = bh.Bragi(t, 0x09)
try:
    actif = b.lire_propriete(bh.PROP_PROFIL_ACTIF)
    if actif + 1 in profils:
        raise SystemExit(f"profil {actif + 1} actif : refus")
    with bh.ModeLogiciel(b):
        ecritures = {}
        for n in profils:
            f12, f15 = CIBLES[n]
            a12, a15 = b.lire_fichier(f12), b.lire_fichier(f15)
            if (a12, a15) == (G, W):
                print(f"profil {n} : déjà corrigé"); continue
            if (a12, a15) != (W, G):
                raise SystemExit(f"profil {n} : contenu inattendu {a12.hex(' ')} / {a15.hex(' ')}")
            ecritures[f12], ecritures[f15] = G, W
            print(f"profil {n} : {f12:#06x} META+W → META+G ; {f15:#06x} META+G → META+W")
        if not ecrire:
            print("SIMULATION"); raise SystemExit(0)
        if ecritures:
            d = Path.home() / "Projets/icue-re/sauvegardes" / time.strftime("%Y-%m-%d_%H-%M-%S_avant-echange-8-11")
            bh._ecrire_avec_controle(b, ecritures, set(ecritures), d)
finally:
    t.fermer()
