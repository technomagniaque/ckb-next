#!/usr/bin/env python3
"""Tests hors ligne de bragi_affectations.py et bragi_ecoute_slipstream.py (fausse souris, faux sysfs).

Lancer : python3 -m unittest test_bragi_affectations.py
"""
import contextlib
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bragi_affectations as ba  # noqa: E402
import bragi_ecoute_slipstream as ec  # noqa: E402
import bragi_hwprofile as bh  # noqa: E402
from test_bragi_hwprofile import SAUVEGARDE, FausseSourisProfils, charger_reference  # noqa: E402

ESSAI5 = {i: [0x68 + i - 5] for i in range(5, 16)}   # index 5 à 15 → F13 à F23


class TestTouchesEtActions(unittest.TestCase):
    def test_touches(self):
        self.assertEqual(ba.touches("F12"), [0x45])
        self.assertEqual(ba.touches("1"), [0x1E])
        self.assertEqual(ba.touches("8"), [0x25])
        self.assertEqual(ba.touches("meta+g"), [0xE3, 0x0A])
        self.assertEqual(ba.touches("CTRL+META+GAUCHE"), [0xE0, 0xE3, 0x50])
        self.assertEqual(ba.touches("0x67"), [0x67])

    def test_touches_refusees(self):
        # F13-F23 : non rapportables par le récepteur (essai 5, 2026-12-10)
        for t in ("F25", "F13", "F23", "0x68", "META+META", "0x01", "0xe8", "A+B+C+D+E+F+G", ""):
            with self.assertRaises(bh.ErreurBragi, msg=t):
                ba.touches(t)

    def test_action_clavier(self):
        self.assertEqual(ba.action_clavier([0x68]).hex(" "), "6e 07 01 00 00 00 00 00 01 68")
        self.assertEqual(ba.action_clavier([0xE3, 0x0A]).hex(" "), "6e 07 01 00 00 00 00 00 02 e3 0a")
        self.assertIn("META+G", ba.decrire_action(ba.action_clavier([0xE3, 0x0A])))

    def test_action_bien_formee(self):
        self.assertTrue(bh.action_bien_formee(bytes.fromhex("6e070401000000000600")))
        self.assertTrue(bh.action_bien_formee(bytes.fromhex("6e0701000000000003e0e350")))
        self.assertTrue(bh.action_bien_formee(bytes.fromhex("6e070200000000000001")[:9]))
        self.assertFalse(bh.action_bien_formee(bytes.fromhex("6e0701000000000003e0e3")))   # tronquée
        self.assertFalse(bh.action_bien_formee(bytes.fromhex("6e070600000000000600")))     # type 6
        self.assertFalse(bh.action_bien_formee(bytes.fromhex("6e0701000000000000")))       # 0 touche

    def test_demandes(self):
        self.assertEqual(ba.demandes_depuis(["5=F12", "11=META+G"]), {5: [0x45], 11: [0xE3, 0x0A]})
        d = ba.demandes_depuis(["5=MEDIA:PRECEDENT", "6=media:lecture", "7=MEDIA:SUIVANT"])
        self.assertEqual(d[5].hex(" "), "6e 07 03 00 00 00 00 00 b6 00")
        self.assertEqual(d[6].hex(" "), "6e 07 03 00 00 00 00 00 cd 00")
        self.assertEqual(d[7].hex(" "), "6e 07 03 00 00 00 00 00 b5 00")
        self.assertIn("consumer : LECTURE", ba.decrire_action(d[6]))
        for t in (["5=MEDIA:RIEN"], ["5=MEDIA:0x400"]):
            with self.assertRaises(bh.ErreurBragi, msg=t):
                ba.demandes_depuis(t)
        for t in (["5F12"], ["5=F12", "5=F11"]):
            with self.assertRaises(bh.ErreurBragi):
                ba.demandes_depuis(t)


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestFormatsReference(unittest.TestCase):
    def setUp(self):
        self.ref = charger_reference()

    def test_table_profil_1(self):
        entrees = ba.lire_affectation(self.ref[0x6D65])
        self.assertEqual([(e.bouton, e.x, e.actions) for e in entrees],
                         [(3, 0, [(0x6D63, 0x02)]), (4, 0, [(0x6D64, 0x21)])])
        self.assertEqual(ba.ecrire_affectation(entrees), self.ref[0x6D65])

    def test_rapports_profil_1(self):
        r = ba.lire_rapports(self.ref[0x6D66])
        self.assertEqual(len(r), 17)
        self.assertEqual([i for i, v in enumerate(r) if v == 0], [3, 4])
        self.assertEqual(ba.ecrire_rapports(r), self.ref[0x6D66])

    def test_actions_profil_1(self):
        self.assertIn("DPI cycle", ba.decrire_action(self.ref[0x6D63]))
        self.assertIn("profil suivant (boucle)", ba.decrire_action(self.ref[0x6D64]))

    def test_table_tronquee(self):
        for d in (self.ref[0x6D65][:-1], self.ref[0x6D65][:6], b"\x3d\xac\x01\x00"):
            with self.assertRaises(bh.ErreurBragi):
                ba.lire_affectation(d)


@unittest.skipUnless(SAUVEGARDE.is_dir(), "sauvegarde de référence absente")
class TestEssai5(unittest.TestCase):
    def setUp(self):
        self.ref = charger_reference()
        self.souris = FausseSourisProfils(self.ref)
        self.b = bh.Bragi(self.souris)
        self.avant = dict(self.souris.fichiers)
        self.libre_avant = self.souris.props[0x3E]
        self._sortie = contextlib.redirect_stdout(io.StringIO())
        self._sortie.__enter__()

    def tearDown(self):
        self._sortie.__exit__(None, None, None)

    def _creer_profil_2(self):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = bh._lire_tout(self.b)
            plan = bh.planifier_copie(liste, occ, contenus, 2, 1, "Essai index", self.souris.props[0x3E])
            bh.executer_copie(self.b, plan)

    def _plan(self, demandes=None, n=2, actif=0):
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = bh._lire_tout(self.b)
        return ba.planifier_affectation(liste, occ, contenus, n, ESSAI5 if demandes is None else demandes,
                                        actif, self.souris.props[0x3E])

    def test_table_finale_etienne(self):
        """Table du 2026-12-10 : 1-3 multimédia, 9 F12, 10-12 bureaux et grille ; écrite puis relue."""
        self._creer_profil_2()
        demandes = ba.demandes_depuis(["5=MEDIA:PRECEDENT", "6=MEDIA:LECTURE", "7=MEDIA:SUIVANT",
                                       "13=F12", "14=CTRL+META+GAUCHE", "15=META+G", "16=CTRL+META+DROITE"])
        plan = self._plan(demandes)
        self.assertEqual(plan.nouveaux[0x6D72].hex(" "), "6e 07 03 00 00 00 00 00 b6 00")
        self.assertEqual(plan.nouveaux[0x6D75].hex(" "), "6e 07 01 00 00 00 00 00 01 45")
        self.assertEqual(plan.nouveaux[0x6D78].hex(" "), "6e 07 01 00 00 00 00 00 03 e0 e3 4f")
        with bh.ModeLogiciel(self.b):
            ba.executer_affectation(self.b, plan)
            _l, _o, profils = bh.charger_profils(self.b.lire_fichier)
        texte = ba.decrire_affectations(next(p for p in profils if p.emplacement == 2))
        for attendu in ("consumer : PRECEDENT", "consumer : LECTURE", "consumer : SUIVANT", "F12",
                        "CTRL+META+GAUCHE", "META+G", "CTRL+META+DROITE", "DPI cycle"):
            self.assertIn(attendu, texte)

    def test_essai5_complet_retour_identique(self):
        self._creer_profil_2()
        plan = self._plan()
        self.assertEqual(list(plan.nouveaux), list(range(0x6D72, 0x6D7D)))           # 11 actions
        self.assertEqual(plan.nouveaux[0x6D72].hex(" "), "6e 07 01 00 00 00 00 00 01 68")  # index 5 → F13
        self.assertEqual(plan.nouveaux[0x6D7C].hex(" "), "6e 07 01 00 00 00 00 00 01 72")  # index 15 → F23
        with bh.ModeLogiciel(self.b):
            ba.executer_affectation(self.b, plan)
            _l, _o, profils = bh.charger_profils(self.b.lire_fichier)
        self.assertEqual(self.souris.mode, 1)
        p2 = profils[1]
        entrees = ba.lire_affectation(p2.fichiers[plan.affectation_id])
        self.assertEqual([e.bouton for e in entrees], [3, 4] + list(range(5, 16)))
        self.assertEqual(entrees[0].actions, [(0x6D6C, 0x02)])                     # DPI intact (copie)
        self.assertTrue(all(e.actions[0][1] == 0x61 for e in entrees[2:]))
        rap = ba.lire_rapports(p2.fichiers[plan.rapports_id])
        self.assertEqual([i for i, v in enumerate(rap) if v == 0], list(range(3, 16)))
        self.assertEqual(rap[16], 1)
        self.assertEqual(profils[0].fichiers, {f: self.ref[f] for f in range(0x6D60, 0x6D69)})  # profil 1 intact
        self.assertIn("F23", ba.decrire_affectations(p2))
        # activer 2, activer 1, effacer 2 : retour exact à l'état d'origine
        self.assertEqual(bh.activer_profil(self.b, 2), (1, 1))
        self.assertEqual(bh.activer_profil(self.b, 1), (1, 0))
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = bh._lire_tout(self.b)
            pe = bh.planifier_effacement(liste, occ, contenus, 2, 0)
            self.assertEqual(sorted(pe.a_supprimer), list(range(0x6D69, 0x6D7D)))   # 9 + 11 fichiers
            bh.executer_effacement(self.b, pe)
        self.assertEqual(self.souris.fichiers, self.avant)
        self.assertEqual(self.souris.props[0x3E], self.libre_avant)

    def test_refus(self):
        self._creer_profil_2()
        cas = [({5: [0x68]}, 1, 0),          # profil 1 = actif
               ({5: [0x68]}, 2, 1),          # profil 2 actif
               ({0: [0x68]}, 2, 0),          # clic gauche protégé
               ({2: [0x68]}, 2, 0),          # molette protégée
               ({3: [0x68]}, 2, 0),          # déjà affecté (DPI)
               ({17: [0x68]}, 2, 0),         # 17 boutons : 0 à 16
               ({}, 2, 0),
               ({5: [0x68]}, 3, 0)]          # emplacement vide
        for demandes, n, actif in cas:
            with self.assertRaises(bh.ErreurBragi, msg=(demandes, n, actif)):
                self._plan(demandes, n, actif)

    def test_retour_arriere(self):
        self._creer_profil_2()
        apres_creation = dict(self.souris.fichiers)
        libre = self.souris.props[0x3E]
        plan = self._plan()
        self.souris.echecs_ecriture.add(plan.affectation_id)      # la table (écrite en dernier) échoue
        with bh.ModeLogiciel(self.b), self.assertRaises(bh.ErreurBragi), \
                contextlib.redirect_stderr(io.StringIO()):
            ba.executer_affectation(self.b, plan)
        self.assertEqual(self.souris.fichiers, apres_creation)    # rapports rétablis, actions supprimées
        self.assertEqual(self.souris.props[0x3E], libre)
        self.assertEqual(self.souris.mode, 1)

    def test_simulation_cli_n_ecrit_rien(self):
        self._creer_profil_2()
        etat = dict(self.souris.fichiers)
        self.souris.journal.clear()
        orig = bh.ouvrir
        bh.ouvrir = lambda a: (type("T", (), {"fermer": lambda s: None})(), self.b)
        try:
            # essai 5 refait avec des lettres (A-K) : F13-F23 ne sortent pas du récepteur
            argv = ["affecter", "2"] + sum((["--bouton", f"{i}={chr(ord('A') + i - 5)}"] for i in range(5, 16)), [])
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ba.main(argv), 0)
            self.assertIn("SIMULATION", out.getvalue())
            self.assertIn("6e 07 01 00 00 00 00 00 01 0e", out.getvalue())
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ba.main(["afficher", "1"]), 0)
            self.assertIn("DPI cycle", out.getvalue())
        finally:
            bh.ouvrir = orig
        self.assertEqual(self.souris.fichiers, etat)
        self.assertFalse([x for x in self.souris.journal if x[1] in (0x0B, 0x0C, 0x06, 0x07)
                          or (x[1] == 0x01 and x[2] != 0x03)])

    def test_copie_avec_combinaison(self):
        """Une action à plusieurs touches (Méta+G, 11 octets) ne bloque plus la copie ni l'effacement."""
        self._creer_profil_2()
        with bh.ModeLogiciel(self.b):
            ba.executer_affectation(self.b, self._plan({11: [0xE3, 0x0A]}))
        bh.activer_profil(self.b, 2)
        with bh.ModeLogiciel(self.b):
            liste, occ, contenus = bh._lire_tout(self.b)
            plan = bh.planifier_copie(liste, occ, contenus, 3, 2, "Copie", None)
        self.assertIn(bytes.fromhex("6e0701000000000002e30a"), plan.contenus.values())


class TestEcoute(unittest.TestCase):
    def _sysfs(self, racine: Path, n: int, nom: str, vid: str, pid: str):
        d = racine / f"event{n}" / "device"
        (d / "id").mkdir(parents=True)
        (d / "name").write_text(nom + "\n")
        (d / "id" / "vendor").write_text(vid + "\n")
        (d / "id" / "product").write_text(pid + "\n")

    def test_seules_les_interfaces_corsair(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            self._sysfs(r, 2, "AT Translated Set 2 keyboard", "0001", "0001")
            self._sysfs(r, 4, "Corsair CORSAIR SLIPSTREAM WIRELESS USB Receiver", "1b1c", "2b00")
            self._sysfs(r, 5, "Corsair CORSAIR SLIPSTREAM WIRELESS USB Receiver Keyboard", "1b1c", "2b00")
            self._sysfs(r, 9, "Logitech USB Keyboard", "046d", "c31c")
            self._sysfs(r, 11, "Faux CORSAIR SLIPSTREAM", "dead", "beef")          # nom seul : refusé
            self._sysfs(r, 12, "Corsair K70 Keyboard", "1b1c", "1b33")             # Corsair mais pas le récepteur
            self.assertEqual([c for c, _ in ec.choisir_interfaces(r)], ["/dev/input/event4", "/dev/input/event5"])

    def test_aucune_interface(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(ec.choisir_interfaces(Path(t)), [])

    def test_decodage(self):
        brut = (struct.pack(ec.FORMAT_EVENEMENT, 100, 0, ec.EV_MSC, ec.MSC_SCAN, 0x70068)
                + struct.pack(ec.FORMAT_EVENEMENT, 100, 0, ec.EV_KEY, 183, 1)
                + struct.pack(ec.FORMAT_EVENEMENT, 100, 0, 0, 0, 0)
                + struct.pack(ec.FORMAT_EVENEMENT, 100, 5, ec.EV_KEY, 183, 0))
        lignes = ec.formater("event5", ec.decoder(brut), {})
        self.assertEqual(len(lignes), 2)
        self.assertIn("KEY_F13 appuyé (usage 0x70068)", lignes[0])
        self.assertIn("KEY_F13 relâché (usage ?)", lignes[1])


if __name__ == "__main__":
    unittest.main()
