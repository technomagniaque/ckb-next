# icue-re — analyse du protocole Bragi des profils matériels (Scimitar Elite Wireless SE)

Outils pour comprendre et sauvegarder les profils matériels Corsair Bragi, en vue de leur
gestion dans ckb-next (branche `feat/bragi-hwprofiles`).

## Contenu

- `image/Dockerfile` : image d'analyse Ghidra 12.2 sans interface (Debian 13, OpenJDK 25 —
  Ghidra 12.2 exige Java 25).
- `scripts/DecompileAll.java`, `scripts/DecompileFiltre.java` : décompilation complète ou filtrée
  par nom de fonction (`analyzeHeadless … -postScript DecompileFiltre.java <sortie> <motif>`).
- `outils/bragi_get.py` : lecture de propriétés Bragi (`GET` uniquement).
- `outils/bragi_lire_fichier.py` : lecture de fichiers Bragi (`OPEN`/`PROBE`/`READ`/`CLOSE`) ;
  seule écriture permise : bascule réversible du mode (propriété `0x03`, 2 = logiciel pendant la
  lecture, puis retour à 1 = matériel), comme le fait ckb-next au démarrage.

## Utilisation

```bash
docker build -t icue-re:ghidra12.2 image/
docker run -d --rm -v "$PWD":/w icue-re:ghidra12.2 bash -c \
  "/opt/ghidra/support/analyzeHeadless /w/projets p -import /w/iCUE.dll -scriptPath /w/scripts \
   -postScript DecompileFiltre.java /w/sortie bragi > /w/sortie/ghidra.log 2>&1"
python3 outils/bragi_get.py /dev/hidrawN 0x08 0x09
python3 outils/bragi_lire_fichier.py /dev/hidrawN 0x09 0x0f 0x11 --sortie sauvegarde/
```

`/dev/hidrawN` = interface page vendeur `0xFF42` usage 1 du récepteur (lire
`/sys/class/hidraw/hidraw*/device/report_descriptor`). Sous hidraw, chaque écriture commence par
le numéro de rapport `0x00` ; la réponse commence par l'index d'appareil (0 récepteur, 1 souris).

## Protocole constaté (iCUE 4.33.138 + souris PID 0x2b22, récepteur 0x2b00)

`bragiprotocol::FileId` (table Qt de `iCUE.dll`) : None 0, RealTimeRgbLightings 1,
KeyMappings 2, Firmware 3, Bootloader 4, PairingId 5, WirelessEncryptionKey 6,
StoredProfile1-3 7-9, **ProfilesList 0x0f**, RealTimeSingleColorLightings 0x10,
**FileListing 0x11**, SecondaryChipFirmware 0x12, HostControlledLightingsList 0x13,
BluetoothDeviceAddress 0x14, CoolersActualRPMs 0x17, CoolersTargetRotationSettings 0x18,
CoolersAutodetectionResults 0x1a, LightingChannelsControllersQuantity 0x1d,
LightingChannelsGeometries 0x1e, LightingChannelsBrightnesses 0x1f,
LightingChannelsAutodetectionResults 0x20, TemperatureMeasurementsStatus 0x21,
RealTimeLightingsBuffer 0x22, PairedSubdevicesIds 0x24, FileChangesJournal 0x25,
SerialNumber 0x26, ErrorLog 0x27, GamepadSensitivitySettings 0x2b,
IndicationRealTimeLightingsBuffer 0x2e, LedModuleSerialNumber 0x31,
PrimaryActuationDistances 0x32, SecondaryActuationDistances 0x33, PairingIdV2 0x35,
ConnectedSubdevicesIds 0x36, FreeFileMinId 0x6d60, FreeFileMaxId 0x7fff.

Les fichiers ne s'ouvrent qu'en mode logiciel (sinon statut `0x03`).

- `ProfilesList` (0x0f) : `13 00` (type), `05 00` (5 emplacements), puis 5 × u16 = fichier
  racine de chaque profil (`0x0000` = vide).
- `FileListing` (0x11) : `5b ab` (type), u16 nombre, puis les fichiers libres occupés.
- Racine de profil (en-tête `1e f1`) : références u16 vers la table d'affectation (`3d ac`),
  la table des propriétés (`3d d4`, DPI et couleurs), le conteneur de blob (`0b b1 01`),
  la liste d'éclairages (`69 6c`), la correspondance des touches du profil (`af 0b`, `KeyMappingLayout`, appelée d'abord « liste d'indicateurs »), puis le nom
  (longueur u16 + texte).
- Blob (`0b b1 02`) : XML `cereal` compressé zlib (copie du profil propre à iCUE).

## Commandes, statuts et propriétés (tables Qt `bragiprotocol` d'`iCUE.dll`)

- `CommandId` : SetProperty 0x01, GetProperty 0x02, GetMultipleProperties 0x03, Test 0x04,
  UnbindBuffers 0x05, WriteBufferBegin 0x06, WriteBuffer 0x07, ReadBuffer 0x08,
  DescribeBuffer 0x09, CalibrationControl 0x0a, CreateFile 0x0b, RemoveFile 0x0c, OpenFile 0x0d,
  ResetDefault 0x0f, ApplyFirmware 0x10, PairingControl 0x11, Ping 0x12,
  LightingChannelAutodetectionControl 0x14, ApplySubsystemSettings 0x15,
  ApplyFirmwareExtended 0x16.
- `Status` : Success 0, InvalidArgument 1, InsufficientBufferSize 2, InvalidState 3,
  CommandNotSupported 4, PropertyNotSupported 5, InvalidDeviceAddress 6, HardwareError 7,
  InvalidOperation 8, InvalidFirmwareFile 9.
- `PropertyId` : 152 entrées dans `bragi_properties.txt` (ex. OperatingMode 0x03,
  ActiveHardwareProfileIndex 0x6e, TotalStorageSize 0x3d, FreeStorageSize 0x3e).

## Affectations des boutons (analyse du 2026-12-09, iCUE 4.33.138, aucune écriture sur la souris)

Sources : `ActionLayoutParser`/`ActionSerializer` (`iCUE.dll.bragi.c`), le lecteur de fichiers de profil
`FUN_181521af0` (aiguillage sur le type), `FUN_181518b60` (actions de remappage), `FUN_181519a30`
(table d'affectation), les métaobjets Qt `bragiprotocol::hwp::actions::*`. Décompilation :
`scripts/DecompileClasses.java`, `RefsAdresse.java`, `DecompileAt.java` (sorties `sortie/icue-assign*.c`).
Toutes les valeurs sont en petit-boutiste (little-endian).

### Type d'un fichier de profil

Chaque fichier de profil commence par un **u16 de type** (lu par `FUN_181521af0`) ; les « en-têtes »
déjà vus sont ces types : `0xf11e` racine (`1e f1`), `0xac3d` table d'affectation (`3d ac`),
`0x076e` action de remappage (`6e 07`), `0x30ac` macro (`MacroActionFileLayout`, `ac 30`),
`0x0baf` correspondance des touches (`KeyMappingLayout`, `af 0b`), `0xd43d` table de propriétés
(`3d d4`), `0x6c69` éclairages (`69 6c`), `0xb10b` blob (`0b b1`).

### Action de remappage (`0x076e`)

```
6e 07 | type u8 | options 5 octets | charge utile selon le type
```

| type | classe iCUE | charge utile |
|---|---|---|
| 1 | `HidKeyboardKeysRemapActionLayout` | `n` u8, puis `n` codes HID clavier u8 (page 0x07) |
| 2 | `HidMouseButtonRemapActionLayout` | bouton u8 |
| 3 | `HidConsumerKeyRemapActionLayout` | usage HID « consumer » u16 (page 0x0C) |
| 4 | `InternalFunctionRemapActionLayout` | fonction interne u16 (tableau ci-dessous) |
| 5 | `GamepadButtonFunctionRemapActionLayout` | u16 |

Autre valeur : iCUE lève « Invalid remap type. ».

- **Combinaison avec modificateurs = une seule action de type 1** : `buildKeyRemap` met dans la
  liste toutes les touches de la combinaison (`KeyRemapAction::keyStroke`), et le lecteur rend une
  liste de plus d'une touche sous forme de combinaison (`setKeyStroke`). Les modificateurs sont des
  codes HID ordinaires : Ctrl G `0xe0`, Maj G `0xe1`, Alt G `0xe2`, **Méta G `0xe3`** (Ctrl D `0xe4`…
  Méta D `0xe7`). **Pas besoin de macro** pour Méta+G ou Méta+Ctrl+Gauche.
- Options (5 octets, `RemapOptions`) : pour un remappage clavier « tant que pressé », iCUE écrit
  `00 00 00 00 00`. Pour « appui avec arrêt après un délai », il écrit le délai en centaines de ms
  dans le premier u16. Pour une fonction interne DPI ou profil, il écrit `01 00 00 00 00` (sens du
  1 : non établi, à recopier tel quel).

Fonctions internes (constantes écrites par `ActionSerializer::visit(DpiAction)` via la table
initialisée par `FUN_180253690`, et par `visit(ProfileSwitchingAction)`) :

| valeur | action iCUE |
|---|---|
| 1, 2 | DPI : comportements 1 et 2 de `DpiAction` (DPI + / DPI −, à confirmer) |
| 3 | DPI : comportement 0, écrit avec « tant que pressé » (`0x61`) : DPI de précision (« sniper »), à confirmer |
| 6 | DPI : comportement 3 (cycle des paliers DPI, à confirmer) |
| 4 / 8 | profil suivant (sans boucle / avec boucle) |
| 5 / 9 | profil précédent (sans boucle / avec boucle) |

Exemples prêts à écrire (déduits, pas encore essayés) :

```
F12               : 6e 07 01 00 00 00 00 00 01 45
Méta+G            : 6e 07 01 00 00 00 00 00 02 e3 0a
Méta+Ctrl+Gauche  : 6e 07 01 00 00 00 00 00 03 e0 e3 50
Méta+Ctrl+Droite  : 6e 07 01 00 00 00 00 00 03 e0 e3 4f
```

### Table d'affectation (`0xac3d`, `AssignmentMapFileLayout`)

```
3d ac | 2 octets ignorés par le lecteur (00 00) |
  répété jusqu'à la fin du fichier :
    bouton u8 | n u8 | X u16 | n × ( fichier d'action u16 | ExecutionOption u16 )
```

- `bouton` : **index matériel u8** du bouton (pas un `UniversalKey::Id`, qui est plus grand).
- `X` : u16 lu une fois par bouton et recopié dans chaque entrée. Il vaut 0 dans le profil 1.
  Hypothèse : couche de modificateur (`KeyModifier` : None 0, Fn 1, Fn2 2, Ctrl 4, Alt 8, Shift 0x10).
  Non prouvé : garder 0.
- Variante de type `0x002d` (claviers à couches) : chaque entrée de 6 octets porte son propre `X`.
  Elle ne concerne pas la Scimitar.
- `ExecutionOption` (métaobjet Qt `bragiprotocol::hwp::actions::execution_option`, valeurs lues dans
  ses données `qt_meta_data`) :

| nom | valeur |
|---|---|
| TriggerOnPress | 0x01 |
| TriggerOnRelease | 0x02 |
| TriggerOnHold | 0x04 |
| StopOnNextInvoke | 0x08 |
| StopOnAnotherActionStart | 0x10 |
| StopOnProfileChange | 0x20 |
| StopOnRelease | 0x40 |
| MacroOnPress / MacroOnRelease | 0x31 / 0x32 |
| MacroWhilePressed / MacroToggle | 0x71 / 0x39 |
| **RemapWhilePressed** | **0x61** (= appui + arrêt au relâchement + arrêt au changement de profil) |
| RemapOnPressWithTerminate | 0x21 |
| RemapToggle | 0x29 |
| Text | 0x21 |

  iCUE écrit `0x61` pour un remappage clavier ou souris ordinaire, `0x21` pour une fonction DPI ou de
  profil sur appui, `0x02` pour une action sur relâchement (`ExecHint` OnRelease).

**Vérification sur le profil 1 de la souris** (sauvegarde `2026-12-09_17-00-55_apres-essai4`) :

```
0x6d63 : 6e 07 | 04 | 01 00 00 00 00 | 06 00   → fonction interne 6 (DPI, comportement 3)
0x6d64 : 6e 07 | 04 | 01 00 00 00 00 | 08 00   → fonction interne 8 (profil suivant, en boucle)
0x6d65 : 3d ac | 00 00
         03 01 | 00 00 | 63 6d 02 00             → bouton 3 : 0x6d63, TriggerOnRelease
         04 01 | 00 00 | 64 6d 21 00             → bouton 4 : 0x6d64, appui (0x21)
```

Les 20 octets sont lus exactement, sans reste. C'est cohérent avec iCUE, qui met `0x21` par défaut
pour une action DPI et `0x02` si elle est réglée « au relâchement ». Les boutons 3 et 4 sont donc
très probablement le bouton DPI et le bouton de profil.

### Index des 16 boutons et valeurs par défaut : ce qui manque

- **iCUE 4.33.138 n'a pas de fiche pour la Scimitar Elite Wireless SE** : aucun des 142 champs
  `UsbIds` des modules (`modules/*.dll`, fiches `:/devices/*_manifest.cuebmf`) ne contient 0x2b22 ni
  0x2b00. Les fiches `scimitar*`, `scimitar_elite_rgb` et `scimitar_pro_rgb` sont des modèles filaires
  à l'ancien protocole, et leur `DeviceSpecificDefaultActions` est vide (`{}`). Pour la Scimitar Elite
  RGB, `VendorBitmapPositionsKeyMapping` donne 6 = ProfileSwitch, 7 = DpiToggle, 9…20 = G1…G12, mais
  c'est la numérotation de l'ancien protocole, **pas** les index matériels Bragi.
- **L'index matériel u8 des 16 boutons n'est donc pas établi**. Seuls le 3 (action DPI) et le 4
  (profil) sont déduits du profil 1. Hypothèse, non prouvée : 0 gauche, 1 droit, 2 molette,
  3 DPI, 4 profil, puis les 12 latéraux. Pour l'établir :
  - lire le fichier global `KeyMappings` (FileId 2, type `0x0baf`) : une entrée par bouton, dans
    l'ordre des index matériels ;
  - ou faire un essai documenté : affecter un code clavier distinct à l'index N, appuyer sur
    chaque bouton et noter ce qui sort (`evtest`).
- **Boutons latéraux muets** : `KeyMappingLayout` (`0x0baf`) donne à chaque bouton une
  `MappingConfiguration` (`key_mapping_layout` : NoReport 0, ReportOnStdWhenKeyPressed 1,
  …Fn 2, …Fn2 4, …Ctrl 8, …Alt 0x10, …Shift 0x20). iCUE l'écrit avec **1** pour chaque bouton
  (ou 0x39 si l'appareil a la capacité 0x183), dans `FUN_180d308c0`. Si le plantage a laissé ce
  fichier à 0 (NoReport), les boutons sans affectation n'envoient rien, ce qui correspond au
  symptôme constaté. À vérifier en **lecture** du fichier 2 avant toute écriture.
  **Lu le 2026-12-09** (`bragi_lire_fichier.py`, sauvegarde `2026-12-09_21-51-56_keymappings`,
  SHA-256 `ff5a51a6…`) : 17 octets **tous à `01`**, sans en-tête de type. La souris a donc
  **17 boutons** (index 0 à 16), et aucun n'est en NoReport dans le fichier global. Cette
  hypothèse est écartée. Chaque profil porte aussi sa propre couche `af 0b` (même format, après
  le type u16 : 17 octets ; dans le profil 1, les index 3 et 4 sont à 0, parce qu'ils sont
  remappés). C'est la `KeyMappingLayout` du profil, que les notes plus haut appelaient « liste
  d'indicateurs ». Dans le profil 1, les index 5 à 16 sont à 1 : en mode matériel, les boutons
  latéraux devraient envoyer leur rapport natif. Le symptôme « rien ne sort » est à revoir sans
  démon ckb-next (le démon prenait le récepteur le 2026-12-09 à partir de 17:14).
- Il n'y a donc pas de table de valeurs par défaut dans iCUE 4.33 pour ce modèle. La valeur par
  défaut d'un bouton sans entrée dans `0xac3d` est son rapport HID natif, réglé par `KeyMappings`.
