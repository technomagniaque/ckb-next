#!/usr/bin/env python3
"""Liste ou extrait les fichiers d'une ressource Qt compilée (rcc, « qres », versions 1 à 3).
Usage : rcc_lister.py FICHIER [--motif TEXTE] [--extraire DOSSIER]"""
import argparse, os, struct, zlib

def lire(chemin):
    d = open(chemin, "rb").read()
    assert d[:4] == b"qres", "pas un fichier rcc"
    ver, arbre, donnees, noms = struct.unpack_from(">IIII", d, 4)
    taille_noeud = 22 if ver >= 2 else 14
    def nom(o):
        n = struct.unpack_from(">H", d, noms + o)[0]
        return d[noms + o + 6: noms + o + 6 + 2 * n].decode("utf-16-be")
    def contenu(o, drap):
        t = struct.unpack_from(">I", d, donnees + o)[0]
        b = d[donnees + o + 4: donnees + o + 4 + t]
        if drap & 1:
            return zlib.decompress(b[4:])
        if drap & 4:
            import zstandard
            return zstandard.ZstdDecompressor().decompress(b, max_output_size=1 << 28)
        return b
    def parcourir(i, chemin):
        o = arbre + i * taille_noeud
        no, drap = struct.unpack_from(">IH", d, o)
        n = nom(no) if i else ""
        p = f"{chemin}/{n}" if n else chemin
        if drap & 2:
            nb, premier = struct.unpack_from(">II", d, o + 6)
            for k in range(nb):
                yield from parcourir(premier + k, p)
        else:
            off = struct.unpack_from(">I", d, o + 10)[0]
            yield p, (lambda off=off, drap=drap: contenu(off, drap))
    yield from parcourir(0, "")

def main():
    a = argparse.ArgumentParser(); a.add_argument("fichier"); a.add_argument("--motif", default="")
    a.add_argument("--extraire"); x = a.parse_args()
    for p, f in lire(x.fichier):
        if x.motif.lower() not in p.lower():
            continue
        print(p)
        if x.extraire:
            dst = os.path.join(x.extraire, p.lstrip("/")); os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, "wb").write(f())

if __name__ == "__main__":
    main()
