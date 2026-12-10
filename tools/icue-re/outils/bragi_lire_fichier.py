#!/usr/bin/env python3
"""Lecteur de fichiers Bragi en LECTURE SEULE (OPEN, PROBE, READ, CLOSE uniquement).

Usage : bragi_lire_fichier.py /dev/hidrawN cible fichier [fichier ...] [--sortie DOSSIER]
  cible   : 0x08 récepteur, 0x09 souris
  fichier : identifiant FileId (ex. 0x0f ProfilesList, 0x11 FileListing)
Les commandes d'écriture (SET 0x01, WRITE 0x06, CONTINUE_WRITE 0x07) sont refusées par construction.
"""
import os, select, sys

AUTORISEES = {0x0D: "OPEN", 0x09: "PROBE", 0x08: "READ", 0x05: "CLOSE", 0x02: "GET"}
HANDLE = 0x01
TAILLE = 64

def envoyer(fd, cible, cmd, *args):
    # Seule exception d'écriture : SET de la propriété MODE (0x03) à 1 (matériel) ou 2 (logiciel),
    # réversible et nécessaire pour ouvrir un fichier (même séquence que ckb-next).
    mode_set = cmd == 0x01 and len(args) >= 3 and args[0] == 0x03 and args[1] == 0 and args[2] in (1, 2)
    if cmd not in AUTORISEES and not mode_set:
        raise SystemExit(f"commande {cmd:#04x} refusée (lecture seule)")
    pkt = bytes([cible, cmd, *args]).ljust(TAILLE, b"\x00")
    os.write(fd, b"\x00" + pkt)  # hidraw : numéro de rapport 0
    for _ in range(10):
        r, _, _ = select.select([fd], [], [], 0.5)
        if not r:
            break
        resp = os.read(fd, TAILLE)
        if resp[0] == (cible & 0x07) and resp[1] == cmd:
            return resp
    raise RuntimeError(f"pas de réponse à {AUTORISEES[cmd]}")

def lire(fd, cible, fid):
    r = envoyer(fd, cible, 0x0D, HANDLE, fid & 0xFF, fid >> 8)
    if r[2] == 0x03:  # handle déjà ouvert : fermer puis rouvrir (comme ckb-next)
        envoyer(fd, cible, 0x05, 1, HANDLE)
        r = envoyer(fd, cible, 0x0D, HANDLE, fid & 0xFF, fid >> 8)
    if r[2]:
        return None, f"OPEN statut {r[2]:#04x}"
    try:
        p = envoyer(fd, cible, 0x09, HANDLE)
        if p[2]:
            return None, f"PROBE statut {p[2]:#04x}"
        taille = int.from_bytes(p[5:9], "little")
        if taille > 1 << 20:
            return None, f"taille suspecte {taille}"
        data = bytearray()
        while len(data) < taille:
            d = envoyer(fd, cible, 0x08, HANDLE)
            if d[2]:
                return None, f"READ statut {d[2]:#04x}"
            data += d[3:TAILLE][: taille - len(data)]
        return bytes(data), f"{taille} octets"
    finally:
        envoyer(fd, cible, 0x05, 1, HANDLE)

def main():
    args = sys.argv[1:]
    sortie = None
    if "--sortie" in args:
        i = args.index("--sortie"); sortie = args[i + 1]; del args[i:i + 2]
    dev, cible, fichiers = args[0], int(args[1], 16), [int(f, 16) for f in args[2:]]
    fd = os.open(dev, os.O_RDWR)
    mode_initial = envoyer(fd, cible, 0x02, 0x03)[3] if cible == 0x09 else None
    if mode_initial == 1:
        r = envoyer(fd, cible, 0x01, 0x03, 0x00, 0x02)
        print(f"mode logiciel demandé : statut {r[2]:#04x}")
    try:
        for fid in fichiers:
            data, info = lire(fd, cible, fid)
            print(f"fichier {fid:#06x} : {info}")
            if data is not None:
                print("  " + data[:256].hex(" "))
                if sortie:
                    os.makedirs(sortie, exist_ok=True)
                    with open(os.path.join(sortie, f"cible{cible:02x}_fichier{fid:04x}.bin"), "wb") as f:
                        f.write(data)
    finally:
        if mode_initial == 1:
            r = envoyer(fd, cible, 0x01, 0x03, 0x00, 0x01)
            m = envoyer(fd, cible, 0x02, 0x03)[3]
            print(f"mode matériel rétabli : statut {r[2]:#04x}, mode lu = {m}")
        os.close(fd)

if __name__ == "__main__":
    main()
