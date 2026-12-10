#!/usr/bin/env python3
"""Affectations des boutons d'un profil matériel Corsair Bragi (Scimitar Elite Wireless SE).

Sous-commandes :
  afficher N                         table d'affectation du profil N, actions décodées, rapports natifs
  affecter N --bouton I=TOUCHES ...  ajoute des remappages clavier « tant que pressé » au profil N

Exemples de TOUCHES : F12, MEDIA:LECTURE (SUIVANT, PRECEDENT…), META+G, CTRL+META+GAUCHE, 0x68 (code HID page 0x07). Une combinaison
est une seule action clavier contenant plusieurs codes HID (format établi le 2026-12-09, voir
LISEZMOI.md, « Affectations des boutons »).

Sécurité (en plus de celle de bragi_hwprofile.py) :
  - simulation par défaut, --ecrire pour appliquer ; sauvegarde complète automatique d'abord ;
  - jamais le profil actif ; jamais les boutons 0, 1, 2 (clics gauche, droit, molette supposés) ;
  - jamais un bouton qui a déjà une entrée (pas de remplacement : effacer/recréer le profil) ;
  - table d'affectation et rapports natifs du profil modifiés seulement s'ils n'appartiennent
    qu'à ce profil ; nouvelles actions créées par CreateFile à l'identifiant suivant ;
  - relecture de chaque écriture ; en cas d'erreur, anciennes tables réécrites puis actions
    créées supprimées (ordre inverse).
"""
import argparse
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bragi_hwprofile as bh  # noqa: E402

ACTION_CLAVIER, ACTION_SOURIS, ACTION_CONSUMER, ACTION_INTERNE, ACTION_MANETTE = 1, 2, 3, 4, 5
NOMS_ACTIONS = {1: "clavier", 2: "souris", 3: "consumer", 4: "fonction interne", 5: "manette"}
OPTIONS_REMAP = bytes(5)                 # iCUE : remappage « tant que pressé », sans délai
EXEC_TANT_QUE_PRESSE = 0x61              # ExecutionOption RemapWhilePressed
NOMS_EXEC = {0x61: "tant que pressé", 0x21: "à l'appui", 0x02: "au relâchement", 0x29: "bascule",
             0x31: "macro à l'appui", 0x32: "macro au relâchement", 0x71: "macro tant que pressé",
             0x39: "macro bascule"}
FONCTIONS_INTERNES = {1: "DPI (1)", 2: "DPI (2)", 3: "DPI précision", 6: "DPI cycle", 4: "profil suivant",
                      8: "profil suivant (boucle)", 5: "profil précédent", 9: "profil précédent (boucle)"}
BOUTONS_PROTEGES = {0, 1, 2}             # clics gauche, droit et molette (index supposés)
RAPPORT_STANDARD, RAPPORT_AUCUN = 0x01, 0x00   # MappingConfiguration : ReportOnStdWhenKeyPressed / NoReport
MAX_TOUCHES = 6

TOUCHES = {f"F{i}": 0x3A + i - 1 for i in range(1, 13)}
TOUCHES.update({f"F{i}": 0x68 + i - 13 for i in range(13, 25)})
TOUCHES.update({chr(ord("A") + i): 0x04 + i for i in range(26)})
TOUCHES.update({str(i): 0x1E + i - 1 for i in range(1, 10)})
TOUCHES.update({"0": 0x27, "ENTREE": 0x28, "ECHAP": 0x29, "RETOUR": 0x2A, "TAB": 0x2B, "ESPACE": 0x2C,
                "DROITE": 0x4F, "GAUCHE": 0x50, "BAS": 0x51, "HAUT": 0x52,
                "CTRL": 0xE0, "MAJ": 0xE1, "ALT": 0xE2, "META": 0xE3,
                "CTRLD": 0xE4, "MAJD": 0xE5, "ALTGR": 0xE6, "METAD": 0xE7})
NOMS_TOUCHES = {v: k for k, v in TOUCHES.items()}


def touches(texte: str) -> list[int]:
    """« META+CTRL+GAUCHE » ou « 0x68 » → codes HID clavier (page 0x07)."""
    codes = []
    for morceau in texte.upper().split("+"):
        morceau = morceau.strip()
        if morceau.startswith("0X"):
            v = int(morceau, 16)
        elif morceau in TOUCHES:
            v = TOUCHES[morceau]
        else:
            raise bh.ErreurBragi(f"touche inconnue « {morceau} » (noms : F1-F24, A-Z, 0-9, GAUCHE, META…)")
        if not (0x04 <= v <= 0x67 or 0x87 <= v <= 0x8E or 0xE0 <= v <= 0xE7):
            # essai 5 (2026-12-10) : l'interface clavier du récepteur (hidraw6) ne rapporte que
            # 0x00-0x67, 0x87-0x8e et les modificateurs ; F13-F24 (0x68-0x73) sortent vides
            raise bh.ErreurBragi(f"code HID {v:#04x} non rapportable par le récepteur "
                                 "(plages 0x04-0x67, 0x87-0x8e, 0xe0-0xe7)")
        if v in codes:
            raise bh.ErreurBragi(f"touche en double dans « {texte} »")
        codes.append(v)
    if not 1 <= len(codes) <= MAX_TOUCHES:
        raise bh.ErreurBragi(f"« {texte} » : 1 à {MAX_TOUCHES} touches")
    return codes


MEDIAS = {"LECTURE": 0xCD, "SUIVANT": 0xB5, "PRECEDENT": 0xB6, "STOP": 0xB7, "MUET": 0xE2,
          "VOLUME+": 0xE9, "VOLUME-": 0xEA}
NOMS_MEDIAS = {v: k for k, v in MEDIAS.items()}


def action_consumer(usage: int) -> bytes:
    """Touche multimédia (page HID 0x0C, type 3) : `6e 07 03 | 00×5 | usage u16`."""
    if not 0x01 <= usage <= 0x3FF:   # plage du rapport consumer (id 2) du récepteur
        raise bh.ErreurBragi(f"usage consumer {usage:#06x} hors de 0x001-0x3ff")
    data = struct.pack("<HB", bh.TYPE_ACTION, ACTION_CONSUMER) + OPTIONS_REMAP + struct.pack("<H", usage)
    if not bh.action_bien_formee(data):
        raise bh.ErreurBragi(f"action mal formée : {data.hex(' ')}")
    return data


def media(texte: str) -> bytes:
    """« MEDIA:LECTURE » ou « MEDIA:0xcd » → action consumer."""
    nom = texte.upper().split(":", 1)[1].strip()
    if nom.startswith("0X"):
        return action_consumer(int(nom, 16))
    if nom not in MEDIAS:
        raise bh.ErreurBragi(f"touche multimédia inconnue « {nom} » (noms : {', '.join(MEDIAS)})")
    return action_consumer(MEDIAS[nom])


def action_clavier(codes: list[int]) -> bytes:
    data = struct.pack("<HB", bh.TYPE_ACTION, ACTION_CLAVIER) + OPTIONS_REMAP + bytes([len(codes), *codes])
    if not bh.action_bien_formee(data):
        raise bh.ErreurBragi(f"action mal formée : {data.hex(' ')}")
    return data


def decrire_action(data: bytes) -> str:
    if not bh.action_bien_formee(data):
        return f"format inconnu : {data.hex(' ')}"
    typ, opts = data[2], data[3:8].hex(" ")
    if typ == ACTION_CLAVIER:
        charge = "+".join(NOMS_TOUCHES.get(c, f"{c:#04x}") for c in data[9:])
    elif typ == ACTION_SOURIS:
        charge = f"bouton {data[8]}"
    else:
        v = struct.unpack_from("<H", data, 8)[0]
        if typ == ACTION_INTERNE:
            charge = FONCTIONS_INTERNES.get(v, f"{v:#06x}")
        elif typ == ACTION_CONSUMER:
            charge = NOMS_MEDIAS.get(v, f"{v:#06x}")
        else:
            charge = f"{v:#06x}"
    return f"{NOMS_ACTIONS[typ]} : {charge} (options {opts})"


@dataclass
class Entree:
    bouton: int
    x: int                                  # u16 lu une fois par bouton (0 dans tous les profils vus)
    actions: list[tuple[int, int]]          # (fichier d'action, ExecutionOption)


def lire_affectation(data: bytes) -> list[Entree]:
    """`3d ac 00 00`, puis par bouton : index u8 | n u8 | X u16 | n × (fichier u16, ExecutionOption u16)."""
    if len(data) < 4 or struct.unpack_from("<H", data, 0)[0] != bh.TYPE_AFFECTATION or data[2:4] != b"\x00\x00":
        raise bh.ErreurBragi(f"table d'affectation : en-tête inattendu {data[:4].hex(' ')}")
    entrees, pos = [], 4
    while pos < len(data):
        if pos + 4 > len(data):
            raise bh.ErreurBragi(f"table d'affectation tronquée à l'octet {pos}")
        bouton, n, x = struct.unpack_from("<BBH", data, pos)
        pos += 4
        if n == 0 or pos + 4 * n > len(data):
            raise bh.ErreurBragi(f"table d'affectation : bouton {bouton}, {n} actions, fichier trop court")
        actions = [tuple(struct.unpack_from("<HH", data, pos + 4 * i)) for i in range(n)]
        pos += 4 * n
        entrees.append(Entree(bouton, x, actions))
    if len({e.bouton for e in entrees}) != len(entrees):
        raise bh.ErreurBragi("table d'affectation : bouton en double")
    return entrees


def ecrire_affectation(entrees: list[Entree]) -> bytes:
    data = bytearray(struct.pack("<H", bh.TYPE_AFFECTATION) + b"\x00\x00")
    for e in sorted(entrees, key=lambda e: e.bouton):
        data += struct.pack("<BBH", e.bouton, len(e.actions), e.x)
        for fid, ex in e.actions:
            data += struct.pack("<HH", fid, ex)
    return bytes(data)


def lire_rapports(data: bytes) -> list[int]:
    """Couche `af 0b` d'un profil (KeyMappingLayout) : une MappingConfiguration u8 par bouton."""
    if len(data) < 3 or struct.unpack_from("<H", data, 0)[0] != bh.TYPE_INDICATEURS:
        raise bh.ErreurBragi(f"couche des rapports natifs : en-tête inattendu {data[:2].hex(' ')}")
    return list(data[2:])


def ecrire_rapports(valeurs: list[int]) -> bytes:
    return struct.pack("<H", bh.TYPE_INDICATEURS) + bytes(valeurs)


def _couche(p: bh.Profil, typ: int) -> int:
    trouves = [r for r in p.racine.refs if r and p.fichiers.get(r, b"")[:2] == struct.pack("<H", typ)]
    if len(trouves) != 1:
        raise bh.ErreurBragi(f"profil {p.emplacement} : {len(trouves)} couche(s) de type {typ:#06x}, une attendue")
    return trouves[0]


@dataclass
class PlanAffectation:
    emplacement: int
    affectation_id: int
    rapports_id: int
    affectation_avant: bytes
    affectation_apres: bytes
    rapports_avant: bytes
    rapports_apres: bytes
    nouveaux: dict[int, bytes]              # fichier d'action à créer -> contenu, dans l'ordre de création


def _profil_et_partages(liste: list[int], contenus: dict[int, bytes], occ: set[int], n: int):
    les_siens = set(bh.fermeture_structurelle(liste[n - 1], contenus, occ))
    autres = set()
    for i, rid in enumerate(liste, 1):
        if rid and i != n:
            autres |= set(bh.fermeture_structurelle(rid, contenus, occ))
    p = bh.Profil(n, liste[n - 1], bh.Racine.lire(contenus[liste[n - 1]]), {f: contenus[f] for f in les_siens})
    return p, autres


def _verifier_demandes(demandes: dict[int, list[int]], deja: set[int], nb_boutons: int, n: int) -> None:
    if not demandes:
        raise bh.ErreurBragi("aucun bouton demandé")
    for bouton in demandes:
        if bouton in BOUTONS_PROTEGES:
            raise bh.ErreurBragi(f"bouton {bouton} protégé (clics gauche, droit, molette supposés)")
        if not 0 <= bouton < nb_boutons:
            raise bh.ErreurBragi(f"bouton {bouton} : la souris en a {nb_boutons} (0 à {nb_boutons - 1})")
        if bouton in deja:
            raise bh.ErreurBragi(f"bouton {bouton} : déjà affecté dans le profil {n} (remplacement non pris en charge)")


def planifier_affectation(liste_brut: bytes, occupes: list[int], contenus: dict[int, bytes], n: int,
                          demandes: dict[int, list[int]], actif_index: int,
                          libre: int | None = None) -> PlanAffectation:
    liste = bh.lire_liste_profils(liste_brut)
    if not 1 <= n <= len(liste) or not liste[n - 1]:
        raise bh.ErreurBragi(f"emplacement {n} vide ou hors de 1 à {len(liste)}")
    if n == actif_index + 1:
        raise bh.ErreurBragi(f"emplacement {n} = profil actif : en activer un autre d'abord")
    p, autres = _profil_et_partages(liste, contenus, set(occupes), n)
    aff_id, rap_id = _couche(p, bh.TYPE_AFFECTATION), _couche(p, bh.TYPE_INDICATEURS)
    for fid in (aff_id, rap_id):
        if fid in autres:
            raise bh.ErreurBragi(f"fichier {fid:#06x} partagé avec un autre profil : modification refusée")
    entrees = lire_affectation(contenus[aff_id])
    rapports = lire_rapports(contenus[rap_id])
    _verifier_demandes(demandes, {e.bouton for e in entrees}, len(rapports), n)
    suivant = max(occupes) + 1 if occupes else bh.FICHIERS_LIBRES.start
    if suivant + len(demandes) - 1 not in bh.FICHIERS_LIBRES:
        raise bh.ErreurBragi("plus d'identifiant libre dans 0x6d60-0x7fff")
    nouveaux, ajouts = {}, []
    for i, bouton in enumerate(sorted(demandes)):
        fid = suivant + i
        d = demandes[bouton]
        nouveaux[fid] = d if isinstance(d, bytes) else action_clavier(d)
        ajouts.append(Entree(bouton, 0, [(fid, EXEC_TANT_QUE_PRESSE)]))
        rapports[bouton] = RAPPORT_AUCUN    # comme iCUE pour les boutons 3 et 4 du profil 1
    besoin = sum(len(d) + bh.OCTETS_PAR_FICHIER_CREE for d in nouveaux.values()) + 8 * len(demandes)
    if libre is not None and besoin * 2 > libre:
        raise bh.ErreurBragi(f"stockage insuffisant ({libre} octets libres, {besoin} nécessaires, marge ×2)")
    apres = ecrire_affectation(entrees + ajouts)
    if len(lire_affectation(apres)) != len(entrees) + len(ajouts):
        raise bh.ErreurBragi("table d'affectation produite illisible")
    return PlanAffectation(n, aff_id, rap_id, contenus[aff_id], apres, contenus[rap_id],
                           ecrire_rapports(rapports), nouveaux)


def _creer_actions(b: bh.Bragi, nouveaux: dict[int, bytes], crees: list[int]) -> None:
    for fid, data in nouveaux.items():
        occ = bh.lire_liste_fichiers(b.lire_fichier(bh.FICHIER_LISTE_FICHIERS))
        attendu = max(occ) + 1 if occ else bh.FICHIERS_LIBRES.start
        if fid != attendu:
            raise bh.ErreurBragi(f"identifiant suivant {attendu:#06x}, prévu {fid:#06x} : FileListing a changé")
        b.creer_fichier(fid)
        crees.append(fid)
        b.ecrire_fichier(fid, data, set(crees))
        if b.lire_fichier(fid) != data:
            raise bh.ErreurBragi(f"relecture différente pour {fid:#06x}")
        print(f"  action {fid:#06x} créée, écrite et relue : {decrire_action(data)}")


def _retour_arriere(b: bh.Bragi, ecrits: list[tuple[int, bytes]], crees: list[int]) -> None:
    print("ERREUR : retour arrière", file=sys.stderr)
    for fid, avant in reversed(ecrits):
        try:
            b.ecrire_fichier(fid, avant, {fid})
            print(f"  {fid:#06x} rétabli", file=sys.stderr)
        except Exception as e:  # noqa: BLE001 — on continue le nettoyage
            print(f"  ÉCHEC du rétablissement de {fid:#06x} : {e}", file=sys.stderr)
    for fid in reversed(crees):
        try:
            b.supprimer_fichier(fid)
            print(f"  supprimé {fid:#06x}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"  ÉCHEC de la suppression de {fid:#06x} : {e}", file=sys.stderr)


def executer_affectation(b: bh.Bragi, plan: PlanAffectation) -> None:
    """Crée et écrit les actions, puis les rapports natifs, puis la table d'affectation (en dernier)."""
    crees: list[int] = []
    ecrits: list[tuple[int, bytes]] = []
    try:
        _creer_actions(b, plan.nouveaux, crees)
        for fid, avant, apres in ((plan.rapports_id, plan.rapports_avant, plan.rapports_apres),
                                  (plan.affectation_id, plan.affectation_avant, plan.affectation_apres)):
            if b.lire_fichier(fid) != avant:
                raise bh.ErreurBragi(f"{fid:#06x} a changé depuis la lecture")
            ecrits.append((fid, avant))
            b.ecrire_fichier(fid, apres, {fid})
            if b.lire_fichier(fid) != apres:
                raise bh.ErreurBragi(f"relecture différente pour {fid:#06x}")
            print(f"  {fid:#06x} : {len(apres)} octets écrits et relus à l'identique : {apres.hex(' ')}")
    except Exception:
        _retour_arriere(b, ecrits, crees)
        raise


def decrire_affectations(p: bh.Profil) -> str:
    aff, rap = _couche(p, bh.TYPE_AFFECTATION), _couche(p, bh.TYPE_INDICATEURS)
    rapports = lire_rapports(p.fichiers[rap])
    lignes = [f"Profil {p.emplacement} « {p.racine.nom} » : table {aff:#06x}, rapports natifs {rap:#06x}",
              "  rapports natifs : " + " ".join(f"{i}:{v}" for i, v in enumerate(rapports))]
    for e in lire_affectation(p.fichiers[aff]):
        for fid, ex in e.actions:
            lignes.append(f"  bouton {e.bouton:2d} (X={e.x}) → {fid:#06x} {NOMS_EXEC.get(ex, f'{ex:#06x}')} : "
                          f"{decrire_action(p.fichiers.get(fid, b''))}")
    return "\n".join(lignes)


def demandes_depuis(textes: list[str]) -> dict[int, list[int]]:
    demandes = {}
    for t in textes or []:
        if "=" not in t:
            raise bh.ErreurBragi(f"« {t} » : forme attendue INDEX=TOUCHES, ex. 5=F13")
        i, v = t.split("=", 1)
        bouton = int(i, 0)
        if bouton in demandes:
            raise bh.ErreurBragi(f"bouton {bouton} demandé deux fois")
        demandes[bouton] = media(v) if v.upper().startswith("MEDIA:") else touches(v)
    return demandes


def cmd_afficher(a):
    t, b = bh.ouvrir(a)
    try:
        with bh.ModeLogiciel(b):
            _l, _o, profils = bh.charger_profils(b.lire_fichier)
        p = next((x for x in profils if x.emplacement == a.n), None)
        if p is None:
            raise bh.ErreurBragi(f"emplacement {a.n} vide")
        print(decrire_affectations(p))
    finally:
        t.fermer()


def cmd_affecter(a):
    demandes = demandes_depuis(a.bouton)
    t, b = bh.ouvrir(a)
    try:
        actif = b.lire_propriete(bh.PROP_PROFIL_ACTIF)
        libre = b.lire_propriete(bh.PROP_STOCKAGE_LIBRE)
        with bh.ModeLogiciel(b):
            liste, occupes, contenus = bh._lire_tout(b)
            plan = planifier_affectation(liste, occupes, contenus, a.n, demandes, actif, libre)
            print(f"Affectations ajoutées au profil {a.n} :")
            for fid, data in plan.nouveaux.items():
                print(f"  nouvelle action {fid:#06x} : {data.hex(' ')}  ({decrire_action(data)})")
            print(f"  table {plan.affectation_id:#06x} : {plan.affectation_avant.hex(' ')}")
            print(f"                → {plan.affectation_apres.hex(' ')}")
            print(f"  rapports natifs {plan.rapports_id:#06x} : {plan.rapports_avant.hex(' ')}")
            print(f"                → {plan.rapports_apres.hex(' ')}")
            if not a.ecrire:
                print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
                return
            d = bh.sauvegarder(b.lire_fichier, Path(a.sauvegardes) / f"{bh._horo()}_avant-affectation-profil-{a.n}",
                               {"raison": "sauvegarde automatique avant affectation"})
            print(f"sauvegarde automatique : {d}")
            executer_affectation(b, plan)
        print(f"profil {a.n} : {len(plan.nouveaux)} bouton(s) affecté(s)")
    finally:
        t.fermer()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--peripherique", default="/dev/hidraw3", help="interface Bragi (page 0xFF42 usage 1)")
    ap.add_argument("--cible", default="0x09", help="0x09 = souris")
    ap.add_argument("--sauvegardes", default=str(Path.home() / "Projets/icue-re/sauvegardes"))
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("afficher"); s.add_argument("n", type=int); s.set_defaults(f=cmd_afficher)
    s = sp.add_parser("affecter"); s.add_argument("n", type=int)
    s.add_argument("--bouton", action="append", required=True, help="INDEX=TOUCHES, ex. 5=1, 6=MEDIA:LECTURE ou 11=META+G")
    s.add_argument("--ecrire", action="store_true", help="appliquer réellement (sinon simulation)")
    s.set_defaults(f=cmd_affecter)
    a = ap.parse_args(argv)
    try:
        a.f(a)
    except bh.ErreurBragi as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
