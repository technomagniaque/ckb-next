#!/usr/bin/env python3
"""Écoute des touches envoyées par le récepteur Corsair SLIPSTREAM, et rien d'autre.

Usage : bragi_ecoute_slipstream.py [--duree SECONDES] [--journal FICHIER]

Confidentialité : seules les interfaces /dev/input/eventN dont le nom contient « CORSAIR SLIPSTREAM »
ET dont l'identifiant USB est 1b1c:2b00 sont ouvertes (lecture seule, sans exclusivité). Les autres
claviers ne sont jamais ouverts. Si aucune interface ne correspond, le script s'arrête sans rien lire.
Droits : groupe « input » (sans sudo). Affiche l'heure, l'interface, le code MSC_SCAN (usage HID)
et la touche Linux de chaque appui/relâchement.
"""
import argparse
import os
import select
import struct
import sys
import time
from pathlib import Path

NOM_REQUIS = "CORSAIR SLIPSTREAM"
VENDEUR, PRODUIT = "1b1c", "2b00"
EV_KEY, EV_MSC, MSC_SCAN = 0x01, 0x04, 0x04
FORMAT_EVENEMENT = "llHHi"                     # struct input_event (64 bits) : timeval, type, code, valeur
TAILLE_EVENEMENT = struct.calcsize(FORMAT_EVENEMENT)
NOMS_CODES = {272: "BTN_LEFT", 273: "BTN_RIGHT", 274: "BTN_MIDDLE", 275: "BTN_SIDE", 276: "BTN_EXTRA",
              277: "BTN_FORWARD", 278: "BTN_BACK", 279: "BTN_TASK"}
NOMS_CODES.update({183 + i: f"KEY_F{13 + i}" for i in range(12)})       # KEY_F13 = 183 … KEY_F24 = 194
NOMS_CODES.update({2 + i: f"KEY_{(i + 1) % 10}" for i in range(10)})   # KEY_1 = 2 … KEY_0 = 11
NOMS_CODES.update({12: "KEY_MINUS", 13: "KEY_EQUAL"})
NOMS_CODES.update({59 + i: f"KEY_F{1 + i}" for i in range(10)})        # KEY_F1 = 59 … KEY_F10 = 68
NOMS_CODES.update({87: "KEY_F11", 88: "KEY_F12"})
ETATS = {0: "relâché", 1: "appuyé", 2: "répété"}


def choisir_interfaces(racine_sysfs: Path = Path("/sys/class/input")) -> list[tuple[str, str]]:
    """[(chemin /dev/input/eventN, nom)] des seules interfaces du récepteur Corsair."""
    trouvees = []
    for ev in sorted(racine_sysfs.glob("event*"), key=lambda p: int(p.name[5:]) if p.name[5:].isdigit() else 0):
        dev = ev / "device"
        try:
            nom = (dev / "name").read_text().strip()
            vendeur = (dev / "id" / "vendor").read_text().strip().lower()
            produit = (dev / "id" / "product").read_text().strip().lower()
        except OSError:
            continue
        if NOM_REQUIS in nom.upper() and (vendeur, produit) == (VENDEUR, PRODUIT):
            trouvees.append((f"/dev/input/{ev.name}", nom))
    return trouvees


def decoder(brut: bytes) -> list[tuple[float, int, int, int]]:
    """Événements (temps, type, code, valeur) d'un bloc lu sur /dev/input/eventN."""
    sortie = []
    for i in range(0, len(brut) - TAILLE_EVENEMENT + 1, TAILLE_EVENEMENT):
        sec, usec, typ, code, val = struct.unpack_from(FORMAT_EVENEMENT, brut, i)
        sortie.append((sec + usec / 1e6, typ, code, val))
    return sortie


def formater(nom: str, evenements: list[tuple[float, int, int, int]], scan: dict) -> list[str]:
    lignes = []
    for t, typ, code, val in evenements:
        if typ == EV_MSC and code == MSC_SCAN:
            scan[nom] = val
        elif typ == EV_KEY and val in (0, 1):
            us = scan.pop(nom, None)
            usage = f"usage {us:#x}" if us is not None else "usage ?"
            lignes.append(f"{time.strftime('%H:%M:%S', time.localtime(t))} {nom} : "
                          f"{NOMS_CODES.get(code, f'code {code}')} {ETATS[val]} ({usage})")
    return lignes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--duree", type=float, default=300, help="durée d'écoute en secondes (défaut 300)")
    ap.add_argument("--journal", help="copie des lignes dans ce fichier")
    a = ap.parse_args(argv)
    interfaces = choisir_interfaces()
    if not interfaces:
        print(f"aucune interface « {NOM_REQUIS} » {VENDEUR}:{PRODUIT} : rien n'est écouté", file=sys.stderr)
        return 1
    fds = {}
    for chemin, nom in interfaces:
        fds[os.open(chemin, os.O_RDONLY | os.O_NONBLOCK)] = f"{Path(chemin).name} ({nom})"
        print(f"écoute : {chemin} — {nom}")
    journal = open(a.journal, "a", encoding="utf-8") if a.journal else None
    fin, scan = time.monotonic() + a.duree, {}
    try:
        while time.monotonic() < fin:
            prets, _, _ = select.select(list(fds), [], [], 0.5)
            for fd in prets:
                for ligne in formater(fds[fd], decoder(os.read(fd, TAILLE_EVENEMENT * 64)), scan):
                    print(ligne, flush=True)
                    if journal:
                        journal.write(ligne + "\n")
    except KeyboardInterrupt:
        pass
    finally:
        for fd in fds:
            os.close(fd)
        if journal:
            journal.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
