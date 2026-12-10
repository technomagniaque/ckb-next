#!/usr/bin/env python3
"""Essai contrôlé du format des commandes Bragi CreateFile (0x0b) et RemoveFile (0x0c).

Le format de ces commandes n'a pas pu être établi par l'analyse statique d'iCUE. Cet essai le
détermine sur la souris avec des identifiants choisis pour que TOUTE interprétation des octets
désigne un fichier inexistant de la zone libre ou hors table (jamais un fichier système) :

  Essai 3 (2026-12-08) : [0b 7f 7f] et [0b 01 7f 7f] → statut 1 (InvalidArgument), rien créé.
  Essai 3b : C [0b 69 6d] (identifiant libre suivant), D [0b 69 6d + taille u32],
             E [0b 7f 7f + taille u32] ; toute autre lecture vise un handle invalide (0x69, 0x7f).
  Suppression, hypothèse A : [0x0c, 0x7f, 0x7f]     → fichier 0x7f7f
     si l'appareil attend un seul octet : 0x7f (handle ou identifiant inexistant)

La suppression par handle ([0x0c, handle]) n'est PAS essayée : selon l'interprétation, l'octet du
handle pourrait désigner un fichier système (1 = éclairage, 2 = KeyMappings…). Elle demande un
accord explicite après analyse des résultats.

Arrêt immédiat si un résultat est inattendu ; la souris est remise en mode matériel ; un journal
complet est écrit. Contrôle avant/après : FileListing, ProfilesList, stockage libre.
Usage (Antigravity, Z640) : python3 bragi_essais_fichiers.py --peripherique /dev/hidraw3 --journal FICHIER
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bragi_hwprofile as bh  # noqa: E402

ESSAI = 0x7F7F
SECOURS = 0x7F01
SUIVANT = 0x6D69  # identifiant libre suivant le dernier occupé (0x6d68)
TAILLE = 14       # taille du contenu d'essai (b"essai-ckb-next")

# (nom, octets après 0x0b, fichier attendu) — essai 3 (2026-12-08) : A [7f 7f] et B [01 7f 7f] → statut 1.
# Chaque interprétation alternative vise un handle invalide (0x69, 0x7f) ou un fichier libre inutilisé.
HYPOTHESES = [
    ("C (identifiant suivant)", (SUIVANT & 0xFF, SUIVANT >> 8), SUIVANT),
    ("D (identifiant suivant + taille u32)", (SUIVANT & 0xFF, SUIVANT >> 8, TAILLE, 0, 0, 0), SUIVANT),
    ("E (0x7f7f + taille u32)", (ESSAI & 0xFF, ESSAI >> 8, TAILLE, 0, 0, 0), ESSAI),
]


class Journal:
    def __init__(self, chemin):
        self.chemin = Path(chemin)
        self.lignes = []

    def __call__(self, msg, **donnees):
        ligne = {"heure": dt.datetime.now().isoformat(timespec="seconds"), "msg": msg, **donnees}
        self.lignes.append(ligne)
        print(msg, json.dumps(donnees, ensure_ascii=False) if donnees else "")
        self.chemin.write_text(json.dumps(self.lignes, indent=2, ensure_ascii=False) + "\n")


def brut(b: bh.Bragi, cmd: int, *octets: int) -> bytes:
    """Envoi direct réservé à cet essai (CreateFile/RemoveFile ne sont pas dans l'outil principal)."""
    assert cmd in (0x0B, 0x0C) and len(octets) <= 7
    return b.t.echanger(bytes([b.cible, cmd, *octets]))


def etat(b: bh.Bragi):
    return {"liste_fichiers": [f"{x:#06x}" for x in bh.lire_liste_fichiers(b.lire_fichier(bh.FICHIER_LISTE_FICHIERS))],
            "liste_profils": b.lire_fichier(bh.FICHIER_LISTE_PROFILS).hex(),
            "libre": b.lire_propriete(bh.PROP_STOCKAGE_LIBRE)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--peripherique", default="/dev/hidraw3")
    ap.add_argument("--journal", required=True)
    ap.add_argument("--sauvegardes", default=str(Path.home() / "Projets/icue-re/sauvegardes"))
    a = ap.parse_args()
    t = bh.TransportHidraw(a.peripherique)
    try:
        return executer(bh.Bragi(t, 0x09), Journal(a.journal), Path(a.sauvegardes))
    finally:
        t.fermer()


def executer(b: bh.Bragi, j: Journal, sauvegardes: Path) -> int:
    try:
        with bh.ModeLogiciel(b):
            horo = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            d = bh.sauvegarder(b.lire_fichier, sauvegardes / f"{horo}_avant-essai-createfile", {})
            j("sauvegarde préalable", dossier=str(d))
            avant = etat(b)
            j("état initial", **avant)
            if any(f"{x:#06x}" in avant["liste_fichiers"] for x in (ESSAI, SECOURS, SUIVANT)):
                j("ARRÊT : un identifiant d'essai existe déjà"); return 2

            cree, forme = None, None
            for nom, octets, cible_attendue in HYPOTHESES:
                r = brut(b, 0x0B, *octets)
                apres = etat(b)
                j(f"CreateFile hypothèse {nom} [0b {' '.join(f'{x:02x}' for x in octets)}]",
                  reponse=r[:12].hex(), statut=r[2], **apres)
                if apres["liste_fichiers"] != avant["liste_fichiers"]:
                    nouveaux = set(apres["liste_fichiers"]) - set(avant["liste_fichiers"])
                    if r[2] == 0 and nouveaux == {f"{cible_attendue:#06x}"}:
                        cree, forme = cible_attendue, nom
                        break
                    j("ARRÊT : FileListing a changé de façon inattendue — ne rien supprimer, analyser",
                      nouveaux=sorted(nouveaux)); return 3
            if b.lire_propriete(bh.PROP_MODE) != bh.MODE_LOGICIEL:
                j("note : mode modifié pendant l'essai")
            if cree is None:
                j("RÉSULTAT : aucune hypothèse de création confirmée (rien n'a été créé)"); return 4
            j("RÉSULTAT création", format=forme, fichier=f"{cree:#06x}")

            # Écriture et relecture d'un petit contenu dans le fichier créé
            contenu = b"essai-ckb-next"
            b.ecrire_fichier(cree, contenu, {cree})
            relu = b.lire_fichier(cree)
            j("écriture/relecture du fichier créé", identique=relu == contenu, relu=relu.hex())

            r = brut(b, 0x0C, cree & 0xFF, cree >> 8)
            fin = etat(b)
            j("RemoveFile hypothèse A [0c lo hi]", reponse=r[:12].hex(), statut=r[2], **fin)
            if fin["liste_fichiers"] == avant["liste_fichiers"] and fin["liste_profils"] == avant["liste_profils"]:
                j("RÉSULTAT : suppression A confirmée, état revenu à l'identique")
                return 0
            j("RÉSULTAT : suppression A non confirmée — le fichier d'essai reste ; NE PAS essayer "
              "[0c handle] sans accord (risque sur les fichiers 1-2). Le reste du profil est intact.")
            return 5
    except bh.ErreurBragi as e:
        j("ERREUR", detail=str(e))
        return 1
    finally:
        j("mode final", mode=b.lire_propriete(bh.PROP_MODE))


if __name__ == "__main__":
    sys.exit(main())
