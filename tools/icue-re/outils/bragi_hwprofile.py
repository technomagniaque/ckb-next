#!/usr/bin/env python3
"""Gestion des profils matériels Corsair Bragi (Scimitar Elite Wireless SE et apparentés).

Sous-commandes :
  lister                      emplacements 1-5, profil actif, stockage libre
  afficher N                  détail du profil N (DPI, couleurs, nom, fichiers)
  sauvegarder DOSSIER         copie brute de tous les fichiers des profils + index JSON
  modifier N [options]        modifie DPI, couleurs, paliers actifs, nom, hauteur, angle
  restaurer DOSSIER           réécrit le contenu sauvegardé dans les MÊMES fichiers existants
  creer N --depuis M [--nom]  copie le profil M dans l'emplacement vide N
  effacer N                   efface le profil N (jamais le profil actif, jamais le dernier)
  activer N                   rend le profil N actif (propriété 0x6e = N-1)

Sécurité :
  - simulation par défaut : rien n'est écrit sans --ecrire ;
  - avec --ecrire : sauvegarde complète automatique d'abord, relecture et comparaison après ;
  - commandes et fichiers critiques refusés (firmware, appairage, clé, ResetDefault…) ;
  - CreateFile [0b lo hi] / RemoveFile [0c lo hi] (format établi par l'essai 3b du 2026-12-08)
    seulement dans la plage libre 0x6d60-0x7fff, et seulement par creer/effacer ;
  - ProfilesList (0x0f) écrite seulement par creer/effacer, après validation de son contenu ;
  - copie par remappage STRUCTUREL des références (jamais de remplacement aveugle d'octets) :
    une couche de format inconnu fait refuser la copie ;
  - la souris est remise dans son mode d'origine (matériel) même en cas d'erreur.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import select
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- Protocole ---------------------------------------------------------------------------------
CMD_SET, CMD_GET, CMD_CLOSE, CMD_WRITE_BEGIN, CMD_WRITE, CMD_READ, CMD_PROBE, CMD_OPEN = (
    0x01, 0x02, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0D)
CMD_AUTORISEES = {CMD_SET, CMD_GET, CMD_CLOSE, CMD_WRITE_BEGIN, CMD_WRITE, CMD_READ, CMD_PROBE, CMD_OPEN}
# Création / suppression de fichier : jamais par _cmd(), seulement par creer_fichier()/supprimer_fichier()
CMD_CREATE_FILE, CMD_REMOVE_FILE = 0x0B, 0x0C
PROP_MODE, MODE_MATERIEL, MODE_LOGICIEL = 0x03, 1, 2
PROP_PROFIL_ACTIF, PROP_STOCKAGE_TOTAL, PROP_STOCKAGE_LIBRE = 0x6E, 0x3D, 0x3E
NB_EMPLACEMENTS = 5
# Seules propriétés que l'outil a le droit de modifier par SET
PROPS_SET_AUTORISEES = {PROP_MODE: {MODE_MATERIEL, MODE_LOGICIEL},
                        PROP_PROFIL_ACTIF: set(range(NB_EMPLACEMENTS))}
OCTETS_PAR_FICHIER_CREE = 16  # réservés par CreateFile (essai 3b : 2 005 551 → 2 005 535)

FICHIER_LISTE_PROFILS, FICHIER_LISTE_FICHIERS = 0x0F, 0x11
FICHIERS_LIBRES = range(0x6D60, 0x8000)
# Jamais écrits (firmware, appairage, clés, numéros de série…)
FICHIERS_INTERDITS = {0x03, 0x04, 0x05, 0x06, 0x12, 0x14, 0x24, 0x26, 0x27, 0x31, 0x35, 0x36}

STATUTS = {0: "Success", 1: "InvalidArgument", 2: "InsufficientBufferSize", 3: "InvalidState",
           4: "CommandNotSupported", 5: "PropertyNotSupported", 6: "InvalidDeviceAddress",
           7: "HardwareError", 8: "InvalidOperation", 9: "InvalidFirmwareFile"}

TYPE_RACINE, TYPE_PROPRIETES, TYPE_LISTE_PROFILS = 0xF11E, 0xD43D, 0x0013
# Autres couches d'un profil (u16 petit-boutiste : octets « 3d ac », « 6e 07 »…)
TYPE_AFFECTATION, TYPE_ACTION, TYPE_INDICATEURS, TYPE_ECLAIRAGES = 0xAC3D, 0x076E, 0x0BAF, 0x6C69
ENTETE_BLOB_CONTENEUR, ENTETE_BLOB = b"\x0b\xb1\x01", b"\x0b\xb1\x02"

# Propriétés d'un profil (PropertyId Bragi)
P_ANGLE_ACTIF, P_ANGLE, P_HAUTEUR, P_COULEUR_INDICATEUR = 0x07, 0x08, 0x06, 0x49
P_DPI = {1: 0x18, 2: 0x19, 3: 0x1A, 4: 0x1B, 5: 0x1C, "sniper": 0x1D}
P_COULEUR = {1: 0x2F, 2: 0x30, 3: 0x31, 4: 0x32, 5: 0x33, "sniper": 0x34}
P_PALIERS_ACTIFS = 0x1F
NOMS_PROPRIETES = {P_ANGLE_ACTIF: "aimantation d'angle", P_ANGLE: "angle", P_HAUTEUR: "hauteur de décollage",
                   P_COULEUR_INDICATEUR: "couleur de l'indicateur", P_PALIERS_ACTIFS: "paliers actifs"}
for _k, _v in P_DPI.items():
    NOMS_PROPRIETES[_v] = f"DPI palier {_k}"
for _k, _v in P_COULEUR.items():
    NOMS_PROPRIETES[_v] = f"couleur palier {_k}"
DPI_MIN, DPI_MAX = 100, 33000


class ErreurBragi(RuntimeError):
    pass


# --- Transport ---------------------------------------------------------------------------------
class TransportHidraw:
    """Canal de commandes Bragi sur /dev/hidrawN (interface page vendeur 0xFF42, usage 1)."""

    TAILLE = 64

    def __init__(self, chemin: str, cible: int = 0x09):
        self.fd = os.open(chemin, os.O_RDWR)
        self.cible = cible

    def echanger(self, paquet: bytes) -> bytes:
        os.write(self.fd, b"\x00" + paquet.ljust(self.TAILLE, b"\x00"))  # numéro de rapport 0
        for _ in range(10):
            pret, _, _ = select.select([self.fd], [], [], 0.5)
            if not pret:
                break
            rep = os.read(self.fd, self.TAILLE)
            if rep[0] == (paquet[0] & 0x07) and rep[1] == paquet[1]:
                return rep
        raise ErreurBragi(f"pas de réponse à la commande {paquet[1]:#04x}")

    def fermer(self) -> None:
        os.close(self.fd)


class Bragi:
    """Commandes Bragi avec garde-fous. Toute écriture passe par ecrire_fichier()."""

    HANDLE = 0x01

    def __init__(self, transport, cible: int = 0x09):
        self.t = transport
        self.cible = cible
        self.taille = getattr(transport, "TAILLE", 64)

    def _cmd(self, cmd: int, *args: int, donnees: bytes = b"") -> bytes:
        if cmd not in CMD_AUTORISEES:
            raise ErreurBragi(f"commande {cmd:#04x} refusée par l'outil")
        rep = self.t.echanger(bytes([self.cible, cmd, *args]) + donnees)
        return rep

    @staticmethod
    def _verifier(rep: bytes, quoi: str) -> bytes:
        if rep[2] != 0:
            raise ErreurBragi(f"{quoi} : statut {rep[2]:#04x} ({STATUTS.get(rep[2], '?')})")
        return rep

    def lire_propriete(self, prop: int) -> int:
        rep = self._verifier(self._cmd(CMD_GET, prop), f"GET {prop:#04x}")
        return int.from_bytes(rep[3:7], "little")

    def regler_propriete(self, prop: int, valeur: int) -> None:
        if valeur not in PROPS_SET_AUTORISEES.get(prop, ()):
            raise ErreurBragi(f"SET {prop:#04x}={valeur} refusé par l'outil")
        self._verifier(self._cmd(CMD_SET, prop, 0x00, valeur & 0xFF, valeur >> 8), f"SET {prop:#04x}")

    def _ouvrir(self, fid: int) -> None:
        rep = self._cmd(CMD_OPEN, self.HANDLE, fid & 0xFF, fid >> 8)
        if rep[2] == 3:  # handle peut-être déjà lié : fermer puis rouvrir
            self._cmd(CMD_CLOSE, 0x01, self.HANDLE)
            rep = self._cmd(CMD_OPEN, self.HANDLE, fid & 0xFF, fid >> 8)
        self._verifier(rep, f"OPEN {fid:#06x}")

    def _fermer(self) -> None:
        self._cmd(CMD_CLOSE, 0x01, self.HANDLE)

    def lire_fichier(self, fid: int) -> bytes:
        self._ouvrir(fid)
        try:
            rep = self._verifier(self._cmd(CMD_PROBE, self.HANDLE), f"PROBE {fid:#06x}")
            taille = int.from_bytes(rep[5:9], "little")
            if taille > 1 << 20:
                raise ErreurBragi(f"taille suspecte {taille} pour {fid:#06x}")
            data = bytearray()
            while len(data) < taille:
                rep = self._verifier(self._cmd(CMD_READ, self.HANDLE), f"READ {fid:#06x}")
                data += rep[3:self.taille][: taille - len(data)]
            return bytes(data)
        finally:
            self._fermer()

    def ecrire_fichier(self, fid: int, data: bytes, fichiers_autorises: set[int]) -> None:
        """Réécrit entièrement un fichier EXISTANT de la plage libre, présent dans la liste autorisée."""
        if fid in FICHIERS_INTERDITS or fid not in FICHIERS_LIBRES or fid not in fichiers_autorises:
            raise ErreurBragi(f"écriture du fichier {fid:#06x} refusée par l'outil")
        self._ecrire(fid, data)

    def ecrire_liste_profils(self, data: bytes, occupes: set[int]) -> None:
        """Seule écriture permise de ProfilesList (0x0f) : format validé avant tout envoi."""
        liste = lire_liste_profils(data)
        if len(liste) != NB_EMPLACEMENTS or len(data) != 4 + 2 * NB_EMPLACEMENTS:
            raise ErreurBragi(f"ProfilesList : {len(liste)} emplacements / {len(data)} octets, refusée")
        for rid in liste:
            if rid and (rid not in FICHIERS_LIBRES or rid not in occupes):
                raise ErreurBragi(f"ProfilesList : racine {rid:#06x} absente de FileListing, refusée")
        if not any(liste):
            raise ErreurBragi("ProfilesList : aucun profil restant, refusée")
        self._ecrire(FICHIER_LISTE_PROFILS, data)

    def creer_fichier(self, fid: int) -> None:
        """CreateFile [0b lo hi] (essai 3b). La souris n'accepte que max(FileListing)+1."""
        self._cmd_fichier(CMD_CREATE_FILE, fid, "CreateFile")

    def supprimer_fichier(self, fid: int) -> None:
        """RemoveFile [0c lo hi] (essai 3b)."""
        self._cmd_fichier(CMD_REMOVE_FILE, fid, "RemoveFile")

    def _cmd_fichier(self, cmd: int, fid: int, nom: str) -> None:
        if fid not in FICHIERS_LIBRES or fid in FICHIERS_INTERDITS:
            raise ErreurBragi(f"{nom} {fid:#06x} refusé : hors de la plage libre 0x6d60-0x7fff")
        rep = self.t.echanger(bytes([self.cible, cmd, fid & 0xFF, fid >> 8]))
        self._verifier(rep, f"{nom} {fid:#06x}")

    def _ecrire(self, fid: int, data: bytes) -> None:
        if not data or len(data) > 64 * 1024:
            raise ErreurBragi(f"taille d'écriture invalide ({len(data)}) pour {fid:#06x}")
        self._ouvrir(fid)
        try:
            premier = self.taille - 7
            entete = struct.pack("<BI", self.HANDLE, len(data))
            self._verifier(self._cmd(CMD_WRITE_BEGIN, *entete, donnees=data[:premier]), f"WRITE_BEGIN {fid:#06x}")
            pos, suite = premier, self.taille - 3
            while pos < len(data):
                self._verifier(self._cmd(CMD_WRITE, self.HANDLE, donnees=data[pos:pos + suite]), f"WRITE {fid:#06x}")
                pos += suite
        finally:
            self._fermer()


class ModeLogiciel:
    """Passe en mode logiciel (nécessaire pour les fichiers) et rétablit le mode d'origine."""

    def __init__(self, bragi: Bragi):
        self.b = bragi
        self.initial = None

    def __enter__(self):
        self.initial = self.b.lire_propriete(PROP_MODE)
        if self.initial != MODE_LOGICIEL:
            self.b.regler_propriete(PROP_MODE, MODE_LOGICIEL)
        return self

    def __exit__(self, *exc):
        if self.initial is not None and self.initial != MODE_LOGICIEL:
            self.b.regler_propriete(PROP_MODE, self.initial)
            relu = self.b.lire_propriete(PROP_MODE)
            if relu != self.initial:
                print(f"ATTENTION : mode relu {relu}, attendu {self.initial}", file=sys.stderr)
        return False


# --- Formats -----------------------------------------------------------------------------------
def lire_liste_profils(data: bytes) -> list[int]:
    typ, n = struct.unpack_from("<HH", data, 0)
    if typ != TYPE_LISTE_PROFILS:
        raise ErreurBragi(f"ProfilesList : type inattendu {typ:#06x}")
    return list(struct.unpack_from(f"<{n}H", data, 4))


def lire_liste_fichiers(data: bytes) -> list[int]:
    _typ, n = struct.unpack_from("<HH", data, 0)
    return list(struct.unpack_from(f"<{n}H", data, 4))


@dataclass
class Racine:
    entete: bytes          # 6 octets : type u16 + champ u32
    refs: list[int]        # 12 références u16
    nom: str
    fin: bytes             # octets après le nom, conservés tels quels

    @classmethod
    def lire(cls, data: bytes) -> "Racine":
        typ = struct.unpack_from("<H", data, 0)[0]
        if typ != TYPE_RACINE:
            raise ErreurBragi(f"racine de profil : type inattendu {typ:#06x}")
        refs = list(struct.unpack_from("<12H", data, 6))
        n = struct.unpack_from("<H", data, 30)[0]
        nom = data[32:32 + n].decode("utf-8", "replace")
        return cls(data[:6], refs, nom, data[32 + n:])

    def ecrire(self) -> bytes:
        brut = self.nom.encode("utf-8")
        if len(brut) > 64:
            raise ErreurBragi("nom trop long (64 octets UTF-8 au plus)")
        return self.entete + struct.pack("<12H", *self.refs) + struct.pack("<H", len(brut)) + brut + self.fin


@dataclass
class Proprietes:
    entrees: list[list[int]] = field(default_factory=list)  # [id, valeur] dans l'ordre d'origine

    @classmethod
    def lire(cls, data: bytes) -> "Proprietes":
        typ, n = struct.unpack_from("<HH", data, 0)
        if typ != TYPE_PROPRIETES or len(data) != 4 + 6 * n:
            raise ErreurBragi(f"table des propriétés invalide (type {typ:#06x}, {n} entrées, {len(data)} octets)")
        return cls([list(struct.unpack_from("<HI", data, 4 + 6 * i)) for i in range(n)])

    def ecrire(self) -> bytes:
        return struct.pack("<HH", TYPE_PROPRIETES, len(self.entrees)) + b"".join(
            struct.pack("<HI", pid, val) for pid, val in self.entrees)

    def get(self, pid: int):
        for p, v in self.entrees:
            if p == pid:
                return v
        return None

    def set(self, pid: int, val: int) -> None:
        for e in self.entrees:
            if e[0] == pid:
                e[1] = val
                return
        raise ErreurBragi(f"propriété {pid:#06x} absente du profil : ajout non pris en charge")


@dataclass
class Profil:
    emplacement: int
    racine_id: int
    racine: Racine
    fichiers: dict[int, bytes]  # tous les fichiers du profil (racine incluse)

    @property
    def proprietes_id(self) -> int | None:
        for r in self.racine.refs:
            if r and self.fichiers.get(r, b"")[:2] == struct.pack("<H", TYPE_PROPRIETES):
                return r
        return None

    def proprietes(self) -> Proprietes | None:
        pid = self.proprietes_id
        return Proprietes.lire(self.fichiers[pid]) if pid else None


def references_internes(data: bytes, connus: set[int]) -> set[int]:
    """Identifiants de fichiers libres cités dans un fichier (u16 alignés ou non)."""
    trouves = set()
    for i in range(len(data) - 1):
        v = data[i] | data[i + 1] << 8
        if v in connus:
            trouves.add(v)
    return trouves


def charger_profils(lire, avec_contenu: bool = True) -> tuple[list[int], list[int], list[Profil]]:
    """`lire(fid) -> bytes`. Renvoie (ProfilesList, FileListing, profils)."""
    liste = lire_liste_profils(lire(FICHIER_LISTE_PROFILS))
    occupes = lire_liste_fichiers(lire(FICHIER_LISTE_FICHIERS))
    contenus = {fid: lire(fid) for fid in occupes} if avec_contenu else {}
    profils = []
    for i, rid in enumerate(liste, 1):
        if not rid:
            continue
        # fermeture transitive des références à partir de la racine
        a_voir, vus = [rid], set()
        while a_voir:
            f = a_voir.pop()
            if f in vus or f not in contenus:
                continue
            vus.add(f)
            a_voir.extend(references_internes(contenus[f], set(occupes)) - vus)
        profils.append(Profil(i, rid, Racine.lire(contenus[rid]), {f: contenus[f] for f in sorted(vus)}))
    return liste, occupes, profils


# --- Structure des couches (remappage structurel) ----------------------------------------------
def _u16_partout(data: bytes) -> set[int]:
    return {data[i] | data[i + 1] << 8 for i in range(len(data) - 1)}


def action_bien_formee(data: bytes) -> bool:
    """Action de remappage `6e 07 | type | 5 octets d'options | charge` (iCUE FUN_181518b60) :
    type 1 clavier = n u8 + n codes HID (1 à 6) ; 2 souris = u8 ; 3 consumer, 4 interne, 5 manette = u16."""
    if len(data) < 9 or struct.unpack_from("<H", data, 0)[0] != TYPE_ACTION:
        return False
    typ = data[2]
    if typ == 1:
        return 1 <= data[8] <= 6 and len(data) == 9 + data[8]
    if typ == 2:
        return len(data) == 9
    return typ in (3, 4, 5) and len(data) == 10


def champs_references(fid: int, data: bytes, occupes: set[int]) -> list[int]:
    """Offsets des champs « référence de fichier » d'une couche, selon son format connu.

    Couche de format inconnu, ou feuille dont un u16 ressemble à un fichier occupé (référence
    possible mais non comprise) → ErreurBragi : on refuse plutôt que de deviner.
    """
    if len(data) < 4:
        raise ErreurBragi(f"fichier {fid:#06x} : trop court ({len(data)} octets)")
    typ = struct.unpack_from("<H", data, 0)[0]
    if typ == TYPE_RACINE:
        Racine.lire(data)
        return [6 + 2 * i for i in range(12) if struct.unpack_from("<H", data, 6 + 2 * i)[0]]
    if typ == TYPE_AFFECTATION:
        # en-tête 4 octets (type + 00 00), puis entrées de 8 octets : u16, u16, u16 fichier, u16
        if data[2:4] != b"\x00\x00" or (len(data) - 4) % 8:
            raise ErreurBragi(f"table d'affectation {fid:#06x} : format inconnu ({len(data)} octets)")
        return [4 + 8 * i + 4 for i in range((len(data) - 4) // 8)]
    if data[:3] == ENTETE_BLOB_CONTENEUR:
        if len(data) != 22:
            raise ErreurBragi(f"conteneur de blob {fid:#06x} : format inconnu ({len(data)} octets)")
        return [9]
    if data[:3] == ENTETE_BLOB:
        return []  # feuille : XML cereal zlib propre à iCUE, copié tel quel, jamais lu comme références
    if typ == TYPE_PROPRIETES:
        Proprietes.lire(data)  # format entièrement décodé : u16 id + u32 valeur, aucune référence
        return []
    if typ == TYPE_ACTION and not action_bien_formee(data):
        raise ErreurBragi(f"action {fid:#06x} : format inconnu ({len(data)} octets : {data.hex(' ')})")
    if typ == TYPE_ECLAIRAGES and data != b"\x69\x6c\x00\x00":
        raise ErreurBragi(f"liste d'éclairages {fid:#06x} non vide : format inconnu")
    if typ not in (TYPE_ACTION, TYPE_INDICATEURS, TYPE_ECLAIRAGES):
        raise ErreurBragi(f"fichier {fid:#06x} : couche de type {typ:#06x} inconnue")
    suspects = _u16_partout(data[2:]) & occupes
    if suspects:
        raise ErreurBragi(f"fichier {fid:#06x} (type {typ:#06x}) : contient peut-être une référence vers "
                          + ", ".join(f"{s:#06x}" for s in sorted(suspects)) + " (format non compris)")
    return []


def fermeture_structurelle(racine: int, contenus: dict[int, bytes], occupes: set[int]) -> dict[int, list[int]]:
    """{fichier: offsets de ses références} pour tout le profil, en suivant les seuls champs connus."""
    vus: dict[int, list[int]] = {}
    a_voir = [racine]
    while a_voir:
        f = a_voir.pop()
        if f in vus:
            continue
        if f not in occupes or f not in contenus or f not in FICHIERS_LIBRES:
            raise ErreurBragi(f"référence vers {f:#06x}, absent de FileListing ou hors plage libre")
        offs = champs_references(f, contenus[f], occupes)
        vus[f] = offs
        a_voir.extend(struct.unpack_from("<H", contenus[f], o)[0] for o in offs)
    return vus


@dataclass
class PlanCopie:
    source: int                      # emplacement source
    cible: int                       # emplacement cible
    correspondance: dict[int, int]   # ancien fichier -> nouveau fichier, dans l'ordre de création
    contenus: dict[int, bytes]       # nouveau fichier -> contenu remappé
    liste_avant: bytes
    liste_apres: bytes


def planifier_copie(liste_brut: bytes, occupes: list[int], contenus: dict[int, bytes],
                    cible: int, source: int, nom: str | None, libre: int | None = None) -> PlanCopie:
    liste = lire_liste_profils(liste_brut)
    if not 1 <= cible <= len(liste) or not 1 <= source <= len(liste):
        raise ErreurBragi(f"emplacements 1 à {len(liste)}")
    if liste[cible - 1]:
        raise ErreurBragi(f"emplacement {cible} occupé : l'effacer d'abord")
    if not liste[source - 1]:
        raise ErreurBragi(f"emplacement source {source} vide")
    occ = set(occupes)
    structure = fermeture_structurelle(liste[source - 1], contenus, occ)
    suivant = max(occupes) + 1 if occupes else FICHIERS_LIBRES.start
    anciens = sorted(structure)
    if suivant + len(anciens) - 1 not in FICHIERS_LIBRES:
        raise ErreurBragi("plus d'identifiant libre dans 0x6d60-0x7fff")
    corr = {old: suivant + i for i, old in enumerate(anciens)}
    besoin = sum(len(contenus[f]) + OCTETS_PAR_FICHIER_CREE for f in anciens)
    if libre is not None and besoin * 2 > libre:
        raise ErreurBragi(f"stockage insuffisant ({libre} octets libres, {besoin} nécessaires, marge ×2)")
    nouveaux = {}
    for old in anciens:
        d = bytearray(contenus[old])
        for o in structure[old]:
            struct.pack_into("<H", d, o, corr[struct.unpack_from("<H", d, o)[0]])
        nouveaux[corr[old]] = bytes(d)
    racine_neuve = corr[liste[source - 1]]
    r = Racine.lire(nouveaux[racine_neuve])
    r.nom = nom if nom is not None else f"HW Profile {cible}"
    nouveaux[racine_neuve] = r.ecrire()
    if r.refs != Racine.lire(nouveaux[racine_neuve]).refs:
        raise ErreurBragi("racine : références altérées par le changement de nom")
    liste[cible - 1] = racine_neuve
    apres = liste_brut[:4] + struct.pack(f"<{len(liste)}H", *liste)
    return PlanCopie(source, cible, corr, nouveaux, liste_brut, apres)


def executer_copie(b: Bragi, plan: PlanCopie) -> None:
    """Crée les fichiers un par un, les écrit, relit, puis écrit ProfilesList en dernier.

    Erreur à mi-chemin : ProfilesList rétablie si elle a été touchée, puis RemoveFile des fichiers
    créés dans l'ordre inverse.
    """
    crees: list[int] = []
    liste_touchee = False
    try:
        for nouveau in plan.correspondance.values():
            occ = lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS))
            attendu = max(occ) + 1 if occ else FICHIERS_LIBRES.start
            if nouveau != attendu:
                raise ErreurBragi(f"identifiant suivant {attendu:#06x}, prévu {nouveau:#06x} : FileListing a changé")
            b.creer_fichier(nouveau)
            crees.append(nouveau)
            print(f"  créé {nouveau:#06x}")
        for fid, data in plan.contenus.items():
            b.ecrire_fichier(fid, data, set(crees))
            if b.lire_fichier(fid) != data:
                raise ErreurBragi(f"relecture différente pour {fid:#06x}")
            print(f"  {fid:#06x} : {len(data)} octets écrits et relus à l'identique")
        occupes = set(lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS)))
        if b.lire_fichier(FICHIER_LISTE_PROFILS) != plan.liste_avant:
            raise ErreurBragi("ProfilesList a changé pendant l'opération")
        liste_touchee = True
        b.ecrire_liste_profils(plan.liste_apres, occupes)
        if b.lire_fichier(FICHIER_LISTE_PROFILS) != plan.liste_apres:
            raise ErreurBragi("relecture de ProfilesList différente")
        print(f"  ProfilesList : {plan.liste_apres.hex(' ')}")
    except Exception:
        print("ERREUR : retour arrière", file=sys.stderr)
        if liste_touchee:
            try:
                b._ecrire(FICHIER_LISTE_PROFILS, plan.liste_avant)
                print("  ProfilesList rétablie", file=sys.stderr)
            except Exception as e:  # noqa: BLE001 — on continue le nettoyage
                print(f"  ÉCHEC du rétablissement de ProfilesList : {e}", file=sys.stderr)
        for fid in reversed(crees):
            try:
                b.supprimer_fichier(fid)
                print(f"  supprimé {fid:#06x}", file=sys.stderr)
            except Exception as e:  # noqa: BLE001
                print(f"  ÉCHEC de la suppression de {fid:#06x} : {e}", file=sys.stderr)
        raise


@dataclass
class PlanEffacement:
    emplacement: int
    liste_avant: bytes
    liste_apres: bytes
    a_supprimer: list[int]           # ordre décroissant
    partages: list[int]              # fichiers gardés car utilisés par un autre profil


def planifier_effacement(liste_brut: bytes, occupes: list[int], contenus: dict[int, bytes],
                         n: int, actif_index: int) -> PlanEffacement:
    liste = lire_liste_profils(liste_brut)
    if not 1 <= n <= len(liste):
        raise ErreurBragi(f"emplacements 1 à {len(liste)}")
    if not liste[n - 1]:
        raise ErreurBragi(f"emplacement {n} déjà vide")
    if n == actif_index + 1:
        raise ErreurBragi(f"emplacement {n} = profil actif : activer un autre profil d'abord")
    if sum(1 for r in liste if r) <= 1:
        raise ErreurBragi("c'est le seul profil : effacement refusé")
    occ = set(occupes)
    les_siens = set(fermeture_structurelle(liste[n - 1], contenus, occ))
    autres = set()
    for i, rid in enumerate(liste, 1):
        if rid and i != n:
            autres |= set(fermeture_structurelle(rid, contenus, occ))
    apres = list(liste)
    apres[n - 1] = 0
    return PlanEffacement(n, liste_brut, liste_brut[:4] + struct.pack(f"<{len(apres)}H", *apres),
                          sorted(les_siens - autres, reverse=True), sorted(les_siens & autres))


def executer_effacement(b: Bragi, plan: PlanEffacement) -> None:
    """ProfilesList d'abord (emplacement à 0), puis RemoveFile des fichiers du profil."""
    if b.lire_fichier(FICHIER_LISTE_PROFILS) != plan.liste_avant:
        raise ErreurBragi("ProfilesList a changé depuis la lecture")
    occupes = set(lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS)))
    b.ecrire_liste_profils(plan.liste_apres, occupes)
    if b.lire_fichier(FICHIER_LISTE_PROFILS) != plan.liste_apres:
        raise ErreurBragi("relecture de ProfilesList différente : arrêt avant toute suppression")
    print(f"  ProfilesList : {plan.liste_apres.hex(' ')}")
    for fid in plan.a_supprimer:
        b.supprimer_fichier(fid)
        print(f"  supprimé {fid:#06x}")
    reste = set(lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS))) & set(plan.a_supprimer)
    if reste:
        raise ErreurBragi("fichiers encore présents dans FileListing : " + ", ".join(f"{f:#06x}" for f in sorted(reste)))


# --- Sauvegarde --------------------------------------------------------------------------------
def sauvegarder(lire, dossier: Path, infos: dict) -> Path:
    dossier.mkdir(parents=True, exist_ok=False)
    liste = lire(FICHIER_LISTE_PROFILS)
    occ_brut = lire(FICHIER_LISTE_FICHIERS)
    fichiers = {FICHIER_LISTE_PROFILS: liste, FICHIER_LISTE_FICHIERS: occ_brut}
    for fid in lire_liste_fichiers(occ_brut):
        fichiers[fid] = lire(fid)
    index = {"date": _dt.datetime.now().isoformat(timespec="seconds"), **infos, "fichiers": {}}
    for fid, data in fichiers.items():
        nom = f"fichier{fid:04x}.bin"
        (dossier / nom).write_bytes(data)
        index["fichiers"][f"{fid:#06x}"] = {"nom": nom, "taille": len(data),
                                             "sha256": hashlib.sha256(data).hexdigest()}
    (dossier / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n")
    return dossier


def charger_sauvegarde(dossier: Path) -> dict[int, bytes]:
    index = json.loads((dossier / "index.json").read_text())
    out = {}
    for fid_txt, e in index["fichiers"].items():
        data = (dossier / e["nom"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != e["sha256"]:
            raise ErreurBragi(f"empreinte invalide pour {e['nom']} : sauvegarde altérée")
        out[int(fid_txt, 16)] = data
    return out


# --- Affichage ---------------------------------------------------------------------------------
def couleur_txt(v: int) -> str:
    return f"#{v & 0xFFFFFF:06x}"


def decrire_profil(p: Profil, actif: bool) -> str:
    lignes = [f"Profil {p.emplacement}{' (actif)' if actif else ''} : « {p.racine.nom} », racine {p.racine_id:#06x}, "
              f"{len(p.fichiers)} fichiers ({', '.join(f'{f:#06x}' for f in p.fichiers)})"]
    pr = p.proprietes()
    if pr:
        for pid, val in pr.entrees:
            nom = NOMS_PROPRIETES.get(pid, f"propriété {pid:#06x}")
            txt = couleur_txt(val) if pid in P_COULEUR.values() or pid == P_COULEUR_INDICATEUR else (
                f"{val:#010x}" if pid == P_PALIERS_ACTIFS else str(val))
            lignes.append(f"    {nom:28s} {txt}")
    return "\n".join(lignes)


# --- Modification ------------------------------------------------------------------------------
def appliquer_modifications(p: Profil, a) -> dict[int, bytes]:
    """Renvoie {fid: nouveau contenu} pour les fichiers modifiés."""
    nouveaux = {}
    pr = p.proprietes()
    if pr is None:
        raise ErreurBragi("table des propriétés introuvable dans ce profil")
    change = False
    for spec in a.dpi or []:
        cle, val = spec.split("=")
        k = "sniper" if cle == "sniper" else int(cle)
        v = int(val)
        if not DPI_MIN <= v <= DPI_MAX or v % 50:
            raise ErreurBragi(f"DPI {v} invalide ({DPI_MIN}-{DPI_MAX}, multiple de 50)")
        pr.set(P_DPI[k], v)
        change = True
    for spec in a.couleur or []:
        cle, val = spec.split("=")
        k = "sniper" if cle == "sniper" else int(cle)
        pr.set(P_COULEUR[k], int(val.lstrip("#"), 16) & 0xFFFFFF)
        change = True
    if a.paliers:
        actifs = {int(x) for x in a.paliers.split(",")}
        if not actifs or not actifs <= {1, 2, 3, 4, 5}:
            raise ErreurBragi("--paliers : liste de 1 à 5, au moins un")
        ancien = pr.get(P_PALIERS_ACTIFS) or 0
        masque = sum(1 << (i - 1) for i in actifs) | (ancien & 0x80000000)  # bit 31 (sniper) conservé
        pr.set(P_PALIERS_ACTIFS, masque)
        change = True
    if a.hauteur is not None:
        if a.hauteur not in (1, 2, 3, 4, 5):
            raise ErreurBragi("--hauteur : 1 à 5")
        pr.set(P_HAUTEUR, a.hauteur)
        change = True
    if a.angle is not None:
        pr.set(P_ANGLE_ACTIF, 1 if a.angle == "oui" else 0)
        change = True
    if change:
        nouveaux[p.proprietes_id] = pr.ecrire()
    if a.nom is not None:
        p.racine.nom = a.nom
        nouveaux[p.racine_id] = p.racine.ecrire()
    return nouveaux


# --- Commandes ---------------------------------------------------------------------------------
def ouvrir(a):
    t = TransportHidraw(a.peripherique)
    return t, Bragi(t, int(a.cible, 16))


def cmd_lister(a):
    t, b = ouvrir(a)
    try:
        actif = b.lire_propriete(PROP_PROFIL_ACTIF)
        total, libre = b.lire_propriete(PROP_STOCKAGE_TOTAL), b.lire_propriete(PROP_STOCKAGE_LIBRE)
        with ModeLogiciel(b):
            liste, _occ, profils = charger_profils(b.lire_fichier)
        par_empl = {p.emplacement: p for p in profils}
        print(f"Stockage : {libre} octets libres sur {total} ; profil actif : index {actif} (emplacement {actif + 1})")
        for i in range(1, len(liste) + 1):
            p = par_empl.get(i)
            print(f"  {i} : " + (f"« {p.racine.nom} » ({len(p.fichiers)} fichiers)" if p else "vide"))
    finally:
        t.fermer()


def cmd_afficher(a):
    t, b = ouvrir(a)
    try:
        actif = b.lire_propriete(PROP_PROFIL_ACTIF)
        with ModeLogiciel(b):
            _l, _o, profils = charger_profils(b.lire_fichier)
        for p in profils:
            if p.emplacement == a.n:
                print(decrire_profil(p, p.emplacement == actif + 1))
                return
        print(f"emplacement {a.n} vide")
    finally:
        t.fermer()


def cmd_sauvegarder(a):
    t, b = ouvrir(a)
    try:
        infos = {"vid_pid": f"{b.lire_propriete(0x11):04x}:{b.lire_propriete(0x12):04x}",
                 "firmware": f"{b.lire_propriete(0x13):#x}", "profil_actif": b.lire_propriete(PROP_PROFIL_ACTIF)}
        with ModeLogiciel(b):
            d = sauvegarder(b.lire_fichier, Path(a.dossier), infos)
        print(f"sauvegarde écrite dans {d}")
    finally:
        t.fermer()


def _ecrire_avec_controle(b: Bragi, ecritures: dict[int, bytes], autorises: set[int], dossier_auto: Path):
    sauvegarder(b.lire_fichier, dossier_auto, {"raison": "sauvegarde automatique avant écriture"})
    print(f"sauvegarde automatique : {dossier_auto}")
    for fid, data in ecritures.items():
        b.ecrire_fichier(fid, data, autorises)
        relu = b.lire_fichier(fid)
        if relu != data:
            raise ErreurBragi(f"relecture différente pour {fid:#06x} : restaurer depuis {dossier_auto}")
        print(f"  {fid:#06x} : {len(data)} octets écrits et relus à l'identique")


def cmd_modifier(a):
    t, b = ouvrir(a)
    try:
        with ModeLogiciel(b):
            _l, _o, profils = charger_profils(b.lire_fichier)
            p = next((x for x in profils if x.emplacement == a.n), None)
            if p is None:
                raise ErreurBragi(f"emplacement {a.n} vide (utiliser : creer {a.n} --depuis M)")
            avant = decrire_profil(p, False)
            ecritures = appliquer_modifications(p, a)
            if not ecritures:
                print("aucune modification demandée")
                return
            print("Avant :\n" + avant)
            for fid, data in ecritures.items():
                print(f"À écrire : fichier {fid:#06x}, {len(data)} octets : {data.hex(' ')}")
            if not a.ecrire:
                print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
                return
            horo = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            _ecrire_avec_controle(b, ecritures, set(p.fichiers),
                                  Path(a.sauvegardes) / f"{horo}_avant-modification-profil-{a.n}")
    finally:
        t.fermer()


def cmd_restaurer(a):
    sauv = charger_sauvegarde(Path(a.dossier))
    t, b = ouvrir(a)
    try:
        with ModeLogiciel(b):
            occupes = set(lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS)))
            cibles = {fid: d for fid, d in sauv.items() if fid in FICHIERS_LIBRES}
            manquants = set(cibles) - occupes
            if manquants:
                raise ErreurBragi("fichiers absents de la souris (création non prise en charge) : "
                                  + ", ".join(f"{f:#06x}" for f in sorted(manquants)))
            if sauv.get(FICHIER_LISTE_PROFILS) != b.lire_fichier(FICHIER_LISTE_PROFILS):
                raise ErreurBragi("la liste des profils a changé depuis la sauvegarde : restauration refusée")
            diff = {fid: d for fid, d in cibles.items() if b.lire_fichier(fid) != d}
            print(f"{len(diff)} fichier(s) à réécrire : " + ", ".join(f"{f:#06x}" for f in diff) if diff
                  else "la souris est déjà identique à la sauvegarde")
            if not diff or not a.ecrire:
                if diff:
                    print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
                return
            horo = _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            _ecrire_avec_controle(b, diff, occupes, Path(a.sauvegardes) / f"{horo}_avant-restauration")
    finally:
        t.fermer()


def _lire_tout(b: Bragi) -> tuple[bytes, list[int], dict[int, bytes]]:
    liste = b.lire_fichier(FICHIER_LISTE_PROFILS)
    occupes = lire_liste_fichiers(b.lire_fichier(FICHIER_LISTE_FICHIERS))
    return liste, occupes, {f: b.lire_fichier(f) for f in occupes}


def _horo() -> str:
    return _dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def cmd_creer(a):
    t, b = ouvrir(a)
    try:
        libre = b.lire_propriete(PROP_STOCKAGE_LIBRE)
        with ModeLogiciel(b):
            liste, occupes, contenus = _lire_tout(b)
            plan = planifier_copie(liste, occupes, contenus, a.n, a.depuis, a.nom, libre)
            print(f"Copie du profil {a.depuis} vers l'emplacement {a.n} ({len(plan.correspondance)} fichiers) :")
            for old, new in plan.correspondance.items():
                print(f"  {old:#06x} → {new:#06x} : {plan.contenus[new].hex(' ') if len(plan.contenus[new]) <= 64 else f'{len(plan.contenus[new])} octets'}")
            print(f"  ProfilesList : {plan.liste_avant.hex(' ')} → {plan.liste_apres.hex(' ')}")
            if not a.ecrire:
                print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
                return
            d = sauvegarder(b.lire_fichier, Path(a.sauvegardes) / f"{_horo()}_avant-creation-profil-{a.n}",
                            {"raison": "sauvegarde automatique avant création"})
            print(f"sauvegarde automatique : {d}")
            executer_copie(b, plan)
        print(f"profil {a.n} créé")
    finally:
        t.fermer()


def cmd_effacer(a):
    t, b = ouvrir(a)
    try:
        actif = b.lire_propriete(PROP_PROFIL_ACTIF)
        with ModeLogiciel(b):
            liste, occupes, contenus = _lire_tout(b)
            plan = planifier_effacement(liste, occupes, contenus, a.n, actif)
            print(f"Effacement du profil {a.n} : ProfilesList {plan.liste_avant.hex(' ')} → {plan.liste_apres.hex(' ')}")
            print("  fichiers à supprimer : " + ", ".join(f"{f:#06x}" for f in plan.a_supprimer))
            if plan.partages:
                print("  fichiers gardés (partagés) : " + ", ".join(f"{f:#06x}" for f in plan.partages))
            if not a.ecrire:
                print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
                return
            d = sauvegarder(b.lire_fichier, Path(a.sauvegardes) / f"{_horo()}_avant-effacement-profil-{a.n}",
                            {"raison": "sauvegarde automatique avant effacement"})
            print(f"sauvegarde automatique : {d}")
            executer_effacement(b, plan)
        print(f"profil {a.n} effacé")
    finally:
        t.fermer()


def activer_profil(b: Bragi, n: int) -> tuple[int, int]:
    """SET 0x6e = n-1. La souris le refuse en mode matériel (InvalidState, essai 4 du 2026-12-08) :
    le SET se fait en mode logiciel, puis on relit le mode et l'index APRÈS le retour au mode d'origine."""
    with ModeLogiciel(b) as m:
        b.regler_propriete(PROP_PROFIL_ACTIF, n - 1)
        initial = m.initial
    mode = b.lire_propriete(PROP_MODE)
    relu = b.lire_propriete(PROP_PROFIL_ACTIF)
    if mode != initial:
        raise ErreurBragi(f"mode relu {mode}, attendu {initial}")
    if relu != n - 1:
        raise ErreurBragi(f"profil actif relu en mode {mode} : index {relu}, attendu {n - 1}")
    return mode, relu


def cmd_activer(a):
    t, b = ouvrir(a)
    try:
        actif = b.lire_propriete(PROP_PROFIL_ACTIF)
        with ModeLogiciel(b):
            liste = lire_liste_profils(b.lire_fichier(FICHIER_LISTE_PROFILS))
        if not 1 <= a.n <= len(liste) or not liste[a.n - 1]:
            raise ErreurBragi(f"emplacement {a.n} vide ou inexistant")
        print(f"profil actif : emplacement {actif + 1} → {a.n}")
        if not a.ecrire:
            print("SIMULATION : rien n'a été écrit (ajouter --ecrire pour appliquer)")
            return
        mode, relu = activer_profil(b, a.n)
        print(f"profil {a.n} actif (relu après retour au mode {mode} : index {relu})")
    finally:
        t.fermer()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--peripherique", default="/dev/hidraw3", help="interface Bragi (page 0xFF42 usage 1)")
    ap.add_argument("--cible", default="0x09", help="0x09 = souris (sous-appareil 1 du récepteur)")
    ap.add_argument("--sauvegardes", default=str(Path.home() / "Projets/icue-re/sauvegardes"))
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("lister").set_defaults(f=cmd_lister)
    s = sp.add_parser("afficher"); s.add_argument("n", type=int); s.set_defaults(f=cmd_afficher)
    s = sp.add_parser("sauvegarder"); s.add_argument("dossier"); s.set_defaults(f=cmd_sauvegarder)
    s = sp.add_parser("modifier")
    s.add_argument("n", type=int)
    s.add_argument("--dpi", action="append", help="palier=valeur, ex. 1=800 ou sniper=400")
    s.add_argument("--couleur", action="append", help="palier=RRGGBB, ex. 1=ff0000")
    s.add_argument("--paliers", help="paliers actifs, ex. 1,2,3")
    s.add_argument("--hauteur", type=int, help="hauteur de décollage 1-5")
    s.add_argument("--angle", choices=("oui", "non"), help="aimantation d'angle")
    s.add_argument("--nom", help="nom du profil (expérimental)")
    s.add_argument("--ecrire", action="store_true", help="appliquer réellement (sinon simulation)")
    s.set_defaults(f=cmd_modifier)
    s = sp.add_parser("restaurer"); s.add_argument("dossier")
    s.add_argument("--ecrire", action="store_true"); s.set_defaults(f=cmd_restaurer)
    s = sp.add_parser("creer"); s.add_argument("n", type=int)
    s.add_argument("--depuis", type=int, required=True, help="emplacement du profil à copier")
    s.add_argument("--nom", help="nom du nouveau profil (défaut : HW Profile N)")
    s.add_argument("--ecrire", action="store_true"); s.set_defaults(f=cmd_creer)
    s = sp.add_parser("effacer"); s.add_argument("n", type=int)
    s.add_argument("--ecrire", action="store_true"); s.set_defaults(f=cmd_effacer)
    s = sp.add_parser("activer"); s.add_argument("n", type=int)
    s.add_argument("--ecrire", action="store_true"); s.set_defaults(f=cmd_activer)
    a = ap.parse_args(argv)
    try:
        a.f(a)
    except ErreurBragi as e:
        print(f"ERREUR : {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
