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
        # seuls MODE (1, 2) et le profil actif (index 0-4) sont modifiables
        for prop, val in ((0x6E, 5), (0x03, 3), (0x04, 1), (0x1E, 0), (0x3E, 0)):
            with self.assertRaises(bh.ErreurBragi):
                self.b.regler_propriete(prop, val)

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


class FausseSourisProfils(FausseSouris):
    """Modèle établi par l'essai 3b (2026-12-08) :
    CreateFile [0b lo hi] accepté seulement pour max(FileListing)+1, en mode logiciel ;
    RemoveFile [0c lo hi] pour un fichier de FileListing ; 16 octets réservés par fichier créé ;
    ProfilesList (0x0f) écrite par l'hôte comme un fichier ordinaire ; SET 0x6e = profil actif.
    `echecs_ecriture` : fichiers dont la PROCHAINE écriture échoue (HardwareError), une seule fois.
    """

    def __init__(self, fichiers):
        super().__init__(fichiers)
        self.echecs_ecriture = set()

    def echanger(self, p):
        p = p.ljust(64, b"\x00")
        idx, cmd = p[0] & 0x07, p[1]

        def rep(statut):
            return bytes([idx, cmd, statut]).ljust(64, b"\x00")

        if cmd in (0x0B, 0x0C):
            self.journal.append(p[:16])
            if self.mode != 2:
                return rep(3)
            fid = p[2] | p[3] << 8
            occ = bh.lire_liste_fichiers(self.fichiers[0x11])
            if cmd == 0x0B:
                if fid != (max(occ) + 1 if occ else 0x6D60):
                    return rep(1)
                occ.append(fid)
                self.fichiers[fid] = b""
                self.props[0x3E] -= 16
            else:
                if fid not in occ:
                    return rep(1)
                occ.remove(fid)
                self.fichiers.pop(fid)
                self.props[0x3E] += 16
            self.fichiers[0x11] = self.fichiers[0x11][:2] + struct.pack(f"<H{len(occ)}H", len(occ), *occ)
            return rep(0)
        if cmd == 0x01 and p[2] == 0x6E:
            self.journal.append(p[:16])
            if self.mode != 2:  # essai 4 : InvalidState en mode matériel
                return rep(3)
            self.props[0x6E] = p[4]
            return rep(0)
        if cmd == 0x06 and p[2] in self.ouvert and self.ouvert[p[2]][0] in self.echecs_ecriture:
            self.echecs_ecriture.discard(self.ouvert[p[2]][0])
            self.journal.append(p[:16])
            return rep(7)
        return super().echanger(p)


def _offsets_differents(a: bytes, b: bytes) -> set[int]:
    return {i for i in range(len(a)) if a[i] != b[i]}


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestProfilsCreerEffacerActiver(unittest.TestCase):
    def setUp(self):
        self.ref = charger_reference()
        self.souris = FausseSourisProfils(self.ref)
        self.b = bh.Bragi(self.souris)
        self.avant = dict(self.souris.fichiers)
        self.libre_avant = self.souris.props[0x3E]

    def _lire(self):
        return bh._lire_tout(self.b)

    def _plan(self, nom="Essai 2", cible=2, source=1):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = self._lire()
        return bh.planifier_copie(liste, occ, contenus, cible, source, nom, self.souris.props[0x3E])

    # --- planification ---------------------------------------------------------------------------
    def test_fermeture_structurelle_reference(self):
        occ = set(range(0x6D60, 0x6D69))
        st = bh.fermeture_structurelle(0x6D60, self.ref, occ)
        self.assertEqual(set(st), occ)
        self.assertEqual(st[0x6D60], [6, 8, 10, 12, 14])
        self.assertEqual(st[0x6D65], [8, 16])
        self.assertEqual(st[0x6D62], [9])
        for feuille in (0x6D61, 0x6D63, 0x6D64, 0x6D66, 0x6D67, 0x6D68):
            self.assertEqual(st[feuille], [])

    def test_plan_copie_remappage_structurel(self):
        plan = self._plan()
        self.assertEqual(plan.correspondance, {old: old + 9 for old in range(0x6D60, 0x6D69)})
        r = bh.Racine.lire(plan.contenus[0x6D69])
        self.assertEqual(r.nom, "Essai 2")
        self.assertEqual(r.refs[:5], [0x6D6E, 0x6D71, 0x6D6B, 0x6D70, 0x6D6F])
        self.assertEqual(r.refs[5:], [0] * 7)
        self.assertEqual(plan.contenus[0x6D6E][8:10], b"\x6c\x6d")   # 3d ac → 0x6d6c
        self.assertEqual(plan.contenus[0x6D6E][16:18], b"\x6d\x6d")  # 3d ac → 0x6d6d
        self.assertEqual(plan.contenus[0x6D6B][9:11], b"\x6a\x6d")   # conteneur → blob 0x6d6a
        # seuls les champs de référence changent ; le blob zlib et les feuilles sont copiés à l'identique
        attendus = {0x6D65: {8, 16}, 0x6D62: {9}}
        for old, new in plan.correspondance.items():
            if old == 0x6D60:
                continue
            diff = _offsets_differents(self.ref[old], plan.contenus[new])
            self.assertTrue(diff <= attendus.get(old, set()), f"{old:#06x} : octets modifiés {diff}")
        self.assertEqual(bh.lire_liste_profils(plan.liste_apres), [0x6D60, 0x6D69, 0, 0, 0])

    def test_nom_par_defaut(self):
        self.assertEqual(bh.Racine.lire(self._plan(nom=None).contenus[0x6D69]).nom, "HW Profile 2")

    def test_copie_refusee(self):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = self._lire()
        for cible, source in ((1, 1), (2, 3), (0, 1), (6, 1)):
            with self.assertRaises(bh.ErreurBragi):
                bh.planifier_copie(liste, occ, contenus, cible, source, None)
        with self.assertRaises(bh.ErreurBragi):  # stockage insuffisant
            bh.planifier_copie(liste, occ, contenus, 2, 1, None, libre=100)

    def test_couche_inconnue_refusee(self):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = self._lire()
        cas = {
            0x6D67: b"\x69\x6c\x01\x00\x63\x6d",              # éclairages non vides
            0x6D66: b"\xaf\x0b\x01\x01\x63\x6d\x00",          # indicateurs citant un fichier occupé
            0x6D63: b"\x6e\x07\x04\x01\x00\x00\x00\x00\x06\x00\x00\x00",  # action de taille inconnue
            0x6D64: b"\x99\x99\x00\x00",                      # type inconnu
            0x6D62: self.ref[0x6D62] + b"\x00",               # conteneur de taille inconnue
            0x6D65: self.ref[0x6D65] + b"\x00\x00",           # affectation non alignée
        }
        for fid, altere in cas.items():
            c = dict(contenus)
            c[fid] = altere
            with self.assertRaises(bh.ErreurBragi, msg=f"{fid:#06x}"):
                bh.planifier_copie(liste, occ, c, 2, 1, None)
        c = dict(contenus)
        c[0x6D65] = c[0x6D65][:8] + b"\x99\x7e" + c[0x6D65][10:]  # référence vers un fichier absent
        with self.assertRaises(bh.ErreurBragi):
            bh.planifier_copie(liste, occ, c, 2, 1, None)

    # --- exécution complète (essai 4 simulé) -----------------------------------------------------
    def test_creer_activer_effacer_retour_identique(self):
        plan = self._plan()
        with bh.ModeLogiciel(self.b):
            bh.executer_copie(self.b, plan)
            journal_copie = list(self.souris.journal)
            _l, _o, profils = bh.charger_profils(self.b.lire_fichier)
        self.assertEqual(self.souris.mode, 1)
        self.assertEqual([p.emplacement for p in profils], [1, 2])
        self.assertEqual(profils[1].racine.nom, "Essai 2")
        self.assertEqual(profils[1].proprietes().entrees, profils[0].proprietes().entrees)
        self.assertEqual(self.souris.fichiers[0x6D6A], self.ref[0x6D61])  # blob identique
        # ProfilesList écrite en dernier, après toutes les créations
        cmds = [x[1] for x in journal_copie if x[1] in (0x0B, 0x0C, 0x06)]
        self.assertEqual(cmds, [0x0B] * 9 + [0x06] * 10)  # 9 créations, 9 fichiers, puis ProfilesList
        ouvertures = [x[3] | x[4] << 8 for x in journal_copie if x[1] == 0x0D]
        self.assertEqual(ouvertures[-2:], [0x0F, 0x0F])  # écriture puis relecture de ProfilesList
        # activer 2 puis 1
        self.assertEqual(bh.activer_profil(self.b, 2), (1, 1))  # (mode relu, index relu)
        with bh.ModeLogiciel(self.b), self.assertRaises(bh.ErreurBragi):
            l2, o2, c2 = self._lire()
            bh.planifier_effacement(l2, o2, c2, 2, 1)  # profil actif : refusé
        self.assertEqual(bh.activer_profil(self.b, 1), (1, 0))
        # effacer 2
        with bh.ModeLogiciel(self.b):
            l2, o2, c2 = self._lire()
            pe = bh.planifier_effacement(l2, o2, c2, 2, 0)
            self.assertEqual(pe.a_supprimer, list(range(0x6D71, 0x6D68, -1)))
            self.assertEqual(pe.partages, [])
            bh.executer_effacement(self.b, pe)
        self.assertEqual(self.souris.fichiers, self.avant)
        self.assertEqual(self.souris.props[0x3E], self.libre_avant)
        self.assertEqual(self.souris.mode, 1)

    def test_retour_arriere_ecriture_fichier(self):
        plan = self._plan()
        self.souris.echecs_ecriture = {0x6D6C}
        with bh.ModeLogiciel(self.b), self.assertRaises(bh.ErreurBragi):
            bh.executer_copie(self.b, plan)
        self.assertEqual(self.souris.fichiers, self.avant)
        self.assertEqual(self.souris.mode, 1)
        suppr = [x[2] | x[3] << 8 for x in self.souris.journal if x[1] == 0x0C]
        self.assertEqual(suppr, list(range(0x6D71, 0x6D68, -1)))  # ordre inverse de création

    def test_retour_arriere_liste_profils(self):
        plan = self._plan()
        self.souris.echecs_ecriture = {0x0F}  # échoue une fois : le rétablissement réussit
        with bh.ModeLogiciel(self.b), self.assertRaises(bh.ErreurBragi):
            bh.executer_copie(self.b, plan)
        self.assertEqual(self.souris.fichiers, self.avant)

    def test_identifiant_suivant_verifie(self):
        plan = self._plan()
        with bh.ModeLogiciel(self.b):
            self.b.creer_fichier(0x6D69)  # quelqu'un a créé un fichier entre-temps
            avec_intrus = dict(self.souris.fichiers)
            with self.assertRaises(bh.ErreurBragi):
                bh.executer_copie(self.b, plan)
        self.assertEqual(self.souris.fichiers, avec_intrus)

    def test_effacement_refuse(self):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = self._lire()
        for n, actif in ((1, 1), (2, 0), (0, 0), (6, 0)):  # seul profil, vide, hors limites
            with self.assertRaises(bh.ErreurBragi):
                bh.planifier_effacement(liste, occ, contenus, n, actif)

    # --- garde-fous ------------------------------------------------------------------------------
    def test_garde_fous_fichiers(self):
        with bh.ModeLogiciel(self.b):
            for fid in (0x03, 0x05, 0x06, 0x0F, 0x11, 0x35, 0x6D5F, 0x8000):
                with self.assertRaises(bh.ErreurBragi, msg=f"create {fid:#06x}"):
                    self.b.creer_fichier(fid)
                with self.assertRaises(bh.ErreurBragi, msg=f"remove {fid:#06x}"):
                    self.b.supprimer_fichier(fid)
            for fid in (0x0F, 0x11):
                with self.assertRaises(bh.ErreurBragi):
                    self.b.ecrire_fichier(fid, self.ref[fid], {fid})
            occ = set(range(0x6D60, 0x6D69))
            for mauvais in (b"\x13\x00\x05\x00" + b"\x00" * 10,                       # aucun profil
                            b"\x13\x00\x05\x00\x60\x6d\x69\x6d" + b"\x00" * 6,          # 0x6d69 absent
                            b"\x13\x00\x05\x00\x05\x00" + b"\x00" * 8,                  # fichier système
                            b"\x13\x00\x04\x00\x60\x6d" + b"\x00" * 6,                  # 4 emplacements
                            b"\x14\x00\x05\x00\x60\x6d" + b"\x00" * 8):                 # mauvais type
                with self.assertRaises(bh.ErreurBragi):
                    self.b.ecrire_liste_profils(mauvais, occ)
        self.assertEqual(self.souris.fichiers, self.avant)
        self.assertFalse([x for x in self.souris.journal if x[1] in (0x0B, 0x0C)])

    def test_simulation_cli_n_ecrit_rien(self):
        import contextlib
        import io
        orig = bh.ouvrir
        bh.ouvrir = lambda a: (type("T", (), {"fermer": lambda s: None})(), self.b)
        try:
            for argv in (["creer", "2", "--depuis", "1", "--nom", "Essai 2"], ["activer", "1"],
                         ["effacer", "1"]):
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                    code = bh.main(argv)
                if argv[0] == "effacer":
                    self.assertEqual(code, 1)  # seul profil et profil actif : refusé
                else:
                    self.assertEqual(code, 0)
                    self.assertIn("SIMULATION", out.getvalue())
        finally:
            bh.ouvrir = orig
        self.assertEqual(self.souris.fichiers, self.avant)
        self.assertEqual(self.souris.props[0x6E], 0)
        self.assertFalse([x for x in self.souris.journal if x[1] in (0x0B, 0x0C, 0x06, 0x07)
                          or (x[1] == 0x01 and x[2] != 0x03)])


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestActivation(unittest.TestCase):
    def setUp(self):
        self.souris = FausseSourisProfils(charger_reference())
        self.b = bh.Bragi(self.souris)

    def test_set_refuse_en_mode_materiel(self):
        with self.assertRaises(bh.ErreurBragi):
            self.b.regler_propriete(bh.PROP_PROFIL_ACTIF, 1)  # modèle de l'essai 4
        self.assertEqual(self.souris.props[0x6E], 0)

    def test_activation_en_mode_logiciel_puis_retour(self):
        self.assertEqual(bh.activer_profil(self.b, 3), (1, 2))
        self.assertEqual(self.souris.mode, 1)
        modes = [x[4] for x in self.souris.journal if x[1] == 0x01 and x[2] == 0x03]
        self.assertEqual(modes, [2, 1])  # passage en logiciel puis retour en matériel
        sets = [i for i, x in enumerate(self.souris.journal) if x[1] == 0x01]
        self.assertEqual([self.souris.journal[i][2] for i in sets], [0x03, 0x6E, 0x03])

    def test_index_relu_different(self):
        orig = self.souris.echanger

        def menteuse(p):
            r = orig(p)
            if p[1] == 0x02 and p[2] == 0x6E:
                return r[:3] + b"\x00" + r[4:]  # la souris ne garde pas l'index
            return r
        self.souris.echanger = menteuse
        with self.assertRaises(bh.ErreurBragi):
            bh.activer_profil(self.b, 2)
        self.assertEqual(self.souris.mode, 1)
