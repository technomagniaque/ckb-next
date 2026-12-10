#!/usr/bin/env python3
"""Sonde Bragi en LECTURE SEULE : n'envoie que des commandes GET (0x02).

Usage : bragi_get.py /dev/hidrawN [cible ...]   cible = 0x08 (récepteur) ou 0x09 (souris)
Aucune commande SET/WRITE/OPEN n'est possible dans ce script.
"""
import os, select, sys

GET = 0x02
PROPS = {0x01: "pollrate", 0x02: "brightness", 0x03: "mode", 0x0F: "battery_level",
         0x10: "battery_status", 0x11: "vid", 0x12: "pid", 0x13: "app_ver", 0x14: "bld_ver",
         0x15: "radio_app_ver", 0x16: "radio_bld_ver", 0x1E: "dpi_index", 0x1F: "dpi_mask",
         0x21: "dpi_x", 0x22: "dpi_y", 0x36: "subdevice_bitfield", 0x41: "hwlayout",
         0x96: "max_pollrate"}

def get(fd, target, prop):
    pkt = bytes([target, GET, prop]) + bytes(61)
    assert pkt[1] == GET  # garde-fou : lecture seule
    os.write(fd, b"\x00" + pkt)  # hidraw : 1er octet = numéro de rapport (0 = aucun)
    for _ in range(8):
        r, _, _ = select.select([fd], [], [], 0.5)
        if not r:
            return None
        resp = os.read(fd, 64)
        if resp[0] == (target & 0x07) and resp[1] == GET:  # réponse : 1er octet = index (0 récepteur, 1 souris)
            return resp
    return None

def main():
    dev = sys.argv[1]
    targets = [int(t, 16) for t in sys.argv[2:]] or [0x08, 0x09]
    fd = os.open(dev, os.O_RDWR)
    try:
        for t in targets:
            for p, name in PROPS.items():
                r = get(fd, t, p)
                if r is None:
                    print(f"{t:#04x} {p:#04x} {name:20s} pas de réponse")
                else:
                    val = int.from_bytes(r[3:7], "little")
                    print(f"{t:#04x} {p:#04x} {name:20s} statut={r[2]:#04x} valeur={val:#x} brut={r[:10].hex()}")
    finally:
        os.close(fd)

if __name__ == "__main__":
    main()
