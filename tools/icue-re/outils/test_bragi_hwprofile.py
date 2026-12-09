#!/usr/bin/env python3
"""Tests hors ligne de bragi_hwprofile.py avec une fausse souris Bragi.

La fausse souris rejoue la sauvegarde de référence du 2026-12-08 (apart-lab) et applique le
protocole : refus d'ouverture en mode matériel (statut 3), OPEN/PROBE/READ/WRITE/CLOSE, SET MODE.
Lancer : python3 -m unittest test_bragi_hwprofile.py  (variable BRAGI_SAUVEGARDE pour le dossier)
"""
import argparse
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bragi_hwprofile as bh  # noqa: E402

SAUVEGARDE = Path(os.environ.get(
    "BRAGI_SAUVEGARDE",
    str(Path(__file__).resolve().parent / "donnees-test")))


def charger_reference() -> dict[int, bytes]:
    fichiers = {}
    for f in SAUVEGARDE.glob("cible09_fichier*.bin"):
        fichiers[int(f.stem.split("fichier")[1], 16)] = f.read_bytes()
    return fichiers


class FausseSouris:
    TAILLE = 64

    def __init__(self, fichiers):
        self.fichiers = dict(fichiers)
        self.mode = 1
        self.props = {0x11: 0x1B1C, 0x12: 0x2B22, 0x13: 0x0B0807, 0x6E: 0, 0x3D: 2097152, 0x3E: 2005551}
        self.ouvert = {}      # handle -> [fid, position de lecture]
        self.ecriture = {}    # handle -> [fid, longueur attendue, données]
        self.journal = []

    def echanger(self, p: bytes) -> bytes:
        p = p.ljust(64, b"\x00")
        idx, cmd = p[0] & 0x07, p[1]
        self.journal.append(p[:16])

        def rep(statut=0, charge=b""):
            return (bytes([idx, cmd, statut]) + charge).ljust(64, b"\x00")

        if cmd == 0x02:
            if p[2] == 0x03:
                return rep(0, struct.pack("<I", self.mode))
            return rep(0, struct.pack("<I", self.props[p[2]])) if p[2] in self.props else rep(5)
        if cmd == 0x01:
            if p[2] == 0x03:
                self.mode = p[4]
                return rep(0)
            return rep(5)
        if cmd == 0x0D:
            h, fid = p[2], p[3] | p[4] << 8
            if self.mode != 2 or h in self.ouvert:
                return rep(3)
            if fid not in self.fichiers:
                return rep(1)
            self.ouvert[h] = [fid, 0]
            return rep(0)
        if cmd == 0x05:
            self.ouvert.pop(p[3], None)
            self.ecriture.pop(p[3], None)
            return rep(0)
        if cmd == 0x09:
            fid = self.ouvert[p[2]][0]
            return rep(0, b"\x00\x00" + struct.pack("<I", len(self.fichiers[fid])))
        if cmd == 0x08:
            fid, pos = self.ouvert[p[2]]
            morceau = self.fichiers[fid][pos:pos + 61]
            self.ouvert[p[2]][1] += 61
            return rep(0, morceau)
        if cmd == 0x06:
            h, n = p[2], struct.unpack_from("<I", p, 3)[0]
            fid = self.ouvert[h][0]
            self.ecriture[h] = [fid, n, bytearray(p[7:64])]
            self._finir(h)
            return rep(0)
        if cmd == 0x07:
            self.ecriture[p[2]][2] += p[3:64]
            self._finir(p[2])
            return rep(0)
        return rep(4)

    def _finir(self, h):
        fid, n, data = self.ecriture[h]
        if len(data) >= n:
            self.fichiers[fid] = bytes(data[:n])


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestFormats(unittest.TestCase):
    def setUp(self):
        self.ref = charger_reference()

    def test_liste_profils(self):
        self.assertEqual(bh.lire_liste_profils(self.ref[0x0F]), [0x6D60, 0, 0, 0, 0])

    def test_racine_aller_retour(self):
        r = bh.Racine.lire(self.ref[0x6D60])
        self.assertEqual(r.nom, "HW Profile 1")
        self.assertEqual(r.refs[:5], [0x6D65, 0x6D68, 0x6D62, 0x6D67, 0x6D66])
        self.assertEqual(r.ecrire(), self.ref[0x6D60])

    def test_proprietes_aller_retour(self):
        pr = bh.Proprietes.lire(self.ref[0x6D68])
        self.assertEqual(pr.get(bh.P_DPI[1]), 2000)
        self.assertEqual(pr.get(bh.P_DPI["sniper"]), 400)
        self.assertEqual(pr.get(bh.P_COULEUR[1]), 0xFF0000)
        self.assertEqual(pr.ecrire(), self.ref[0x6D68])

    def test_profil_complet(self):
        _l, occ, profils = bh.charger_profils(lambda f: self.ref[f])
        self.assertEqual(len(profils), 1)
        self.assertEqual(sorted(profils[0].fichiers), list(range(0x6D60, 0x6D69)))
        self.assertEqual(profils[0].proprietes_id, 0x6D68)


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestAvecFausseSouris(unittest.TestCase):
    def setUp(self):
        self.souris = FausseSouris(charger_reference())
        self.b = bh.Bragi(self.souris)

    def test_ouverture_refusee_en_mode_materiel(self):
        with self.assertRaises(bh.ErreurBragi):
            self.b.lire_fichier(0x0F)

    def test_mode_retabli_meme_en_erreur(self):
        with self.assertRaises(bh.ErreurBragi):
            with bh.ModeLogiciel(self.b):
                self.assertEqual(self.souris.mode, 2)
                raise bh.ErreurBragi("simulée")
        self.assertEqual(self.souris.mode, 1)

    def test_lecture_identique(self):
        with bh.ModeLogiciel(self.b):
            self.assertEqual(self.b.lire_fichier(0x6D61), self.souris.fichiers[0x6D61])

    def test_ecriture_multipaquets(self):
        data = bytes(range(256)) * 2   # 512 octets : 1 WRITE_BEGIN + plusieurs WRITE
        with bh.ModeLogiciel(self.b):
            self.b.ecrire_fichier(0x6D61, data, {0x6D61})
            self.assertEqual(self.b.lire_fichier(0x6D61), data)

    def test_fichiers_interdits(self):
        with bh.ModeLogiciel(self.b):
            for fid in (0x03, 0x05, 0x06, 0x35):
                with self.assertRaises(bh.ErreurBragi):
                    self.b.ecrire_fichier(fid, b"x", {fid})
            with self.assertRaises(bh.ErreurBragi):
                self.b.ecrire_fichier(0x6D61, b"x", {0x6D60})  # hors liste autorisée

    def test_commandes_interdites(self):
        for cmd in (0x0B, 0x0C, 0x0E, 0x0F, 0x10, 0x11, 0x0A):
            with self.assertRaises(bh.ErreurBragi):
                self.b._cmd(cmd)
        with self.assertRaises(bh.ErreurBragi):
            self.b.regler_propriete(0x6E, 1)  # seul MODE est modifiable

    def _args(self, **kw):
        base = dict(dpi=None, couleur=None, paliers=None, hauteur=None, angle=None, nom=None)
        base.update(kw)
        return argparse.Namespace(**base)

    def test_modification_dpi_couleur(self):
        with bh.ModeLogiciel(self.b):
            _l, _o, profils = bh.charger_profils(self.b.lire_fichier)
            ecr = bh.appliquer_modifications(profils[0], self._args(dpi=["1=800"], couleur=["2=00ff00"], paliers="1,2,3"))
            self.assertEqual(set(ecr), {0x6D68})
            for fid, d in ecr.items():
                self.b.ecrire_fichier(fid, d, set(profils[0].fichiers))
            pr = bh.Proprietes.lire(self.b.lire_fichier(0x6D68))
        self.assertEqual(pr.get(bh.P_DPI[1]), 800)
        self.assertEqual(pr.get(bh.P_COULEUR[2]), 0x00FF00)
        self.assertEqual(pr.get(bh.P_PALIERS_ACTIFS), 0x80000007)
        self.assertEqual(len(self.souris.fichiers[0x6D68]), 106)  # taille inchangée

    def test_dpi_invalide(self):
        _l, _o, profils = bh.charger_profils(lambda f: self.souris.fichiers[f])
        for v in ("1=50", "1=40000", "1=825"):
            with self.assertRaises(bh.ErreurBragi):
                bh.appliquer_modifications(profils[0], self._args(dpi=[v]))

    def test_nom(self):
        _l, _o, profils = bh.charger_profils(lambda f: self.souris.fichiers[f])
        ecr = bh.appliquer_modifications(profils[0], self._args(nom="MMO"))
        self.assertEqual(bh.Racine.lire(ecr[0x6D60]).nom, "MMO")
        self.assertEqual(bh.Racine.lire(ecr[0x6D60]).refs, profils[0].racine.refs)

    def test_sauvegarde_et_empreintes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with bh.ModeLogiciel(self.b):
                d = bh.sauvegarder(self.b.lire_fichier, Path(tmp) / "s", {})
            contenu = bh.charger_sauvegarde(d)
            self.assertEqual(contenu[0x6D68], self.souris.fichiers[0x6D68])
            (d / "fichier6d68.bin").write_bytes(b"altere")
            with self.assertRaises(bh.ErreurBragi):
                bh.charger_sauvegarde(d)


if __name__ == "__main__":
    unittest.main()


class FausseSourisFichiers(FausseSouris):
    """Ajoute CreateFile [0b lo hi] et RemoveFile [0c lo hi] (hypothèse A) et tient FileListing à jour."""

    def echanger(self, p):
        p = p.ljust(64, b"\x00")
        if p[1] in (0x0B, 0x0C):
            self.journal.append(p[:16])
            fid = p[2] | p[3] << 8
            taille = struct.unpack_from("<I", p, 4)[0]
            occ = bh.lire_liste_fichiers(self.fichiers[0x11])
            # modèle de l'hypothèse D : identifiant libre suivant + taille non nulle
            if p[1] == 0x0B and fid == max(occ) + 1 and taille > 0:
                occ.append(fid); self.fichiers[fid] = b""
            elif p[1] == 0x0C and fid in occ:
                occ.remove(fid); self.fichiers.pop(fid)
            else:
                return bytes([p[0] & 7, p[1], 1]).ljust(64, b"\x00")
            self.fichiers[0x11] = self.fichiers[0x11][:2] + struct.pack(f"<H{len(occ)}H", len(occ), *occ)
            return bytes([p[0] & 7, p[1], 0]).ljust(64, b"\x00")
        return super().echanger(p)


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestEssaiFichiers(unittest.TestCase):
    def test_essai_complet_hypothese_d(self):
        import bragi_essais_fichiers as be
        souris = FausseSourisFichiers(charger_reference())
        avant = dict(souris.fichiers)
        with tempfile.TemporaryDirectory() as tmp:
            code = be.executer(bh.Bragi(souris), be.Journal(Path(tmp) / "j.json"), Path(tmp))
        self.assertEqual(code, 0)
        self.assertEqual(souris.mode, 1)
        self.assertEqual(souris.fichiers[0x11], avant[0x11])
        self.assertNotIn(0x6D69, souris.fichiers)
        cmds = [bytes(x[:8]) for x in souris.journal if x[1] in (0x0B, 0x0C)]
        self.assertEqual(cmds, [bytes([0x09, 0x0B, 0x69, 0x6D, 0, 0, 0, 0]),
                                bytes([0x09, 0x0B, 0x69, 0x6D, 14, 0, 0, 0]),
                                bytes([0x09, 0x0C, 0x69, 0x6D, 0, 0, 0, 0])])

    def test_essai_sans_creation(self):
        import bragi_essais_fichiers as be
        souris = FausseSouris(charger_reference())  # ne connaît pas 0x0b : statut 4
        with tempfile.TemporaryDirectory() as tmp:
            code = be.executer(bh.Bragi(souris), be.Journal(Path(tmp) / "j.json"), Path(tmp))
        self.assertEqual(code, 4)
        self.assertEqual(souris.mode, 1)
