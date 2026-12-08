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
  la liste d'éclairages (`69 6c`), une liste d'indicateurs (`af 0b`), puis le nom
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
