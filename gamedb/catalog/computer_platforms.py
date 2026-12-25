"""Catalog identities, media formats and archive families for the computer shelf."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Computer:
    label: str
    launchbox: str
    tosec: str
    lists: str
    formats: str
    thumbnails: str = ""

    @property
    def folders(self):
        return tuple(path + ("/Various" if path.endswith("Model I") else "/Games")
                     for path in self.tosec.split("|"))

    @property
    def box_names(self):
        return self.launchbox.split("|") if self.launchbox else []

    @property
    def source(self):
        if self.launchbox:
            return {"name": "LaunchBox", "url": "https://gamesdb.launchbox-app.com/"}
        if self.label == "Sinclair QL":
            return {"name": "Sinclair QL games", "url": QL_LIST}
        return {"name": "MAME", "url": MAME_TREE}


QL_LIST = "https://en.wikipedia.org/wiki/List_of_Sinclair_QL_software#Games"
MAME_TREE = "https://github.com/mamedev/mame/tree/mame0285/hash"
MAME_LIST = "https://github.com/mamedev/mame/blob/mame0285/hash/"
ROSTER = {
    "bbc": Computer("BBC Micro", "BBC Microcomputer System", "Acorn/BBC", "bbc_ bbcb_ bbcm_ bbcmc_",
                    "SSD DSD ADL FSD FDI ADF UEF ROM WAV"),
    "electron": Computer("Acorn Electron", "Acorn Electron", "Acorn/Electron", "electron_", "UEF SSD DSD ADF ROM WAV"),
    "archimedes": Computer("Acorn Archimedes", "Acorn Archimedes", "Acorn/Archimedes", "archimedes", "ADF APD JFD"),
    "apple2": Computer("Apple II", "Apple II", "Apple/II", "apple2_", "WOZ DSK DO PO 2MG WAV"),
    "mac": Computer("Macintosh", "Apple Mac OS", "Apple/Macintosh", "mac_", "MOOF DC42 IMG IMAGE DSK"),
    "apple2gs": Computer("Apple IIGS", "Apple IIGS", "Apple/IIGS", "apple2gs_", "2MG WOZ PO DSK"),
    "pet": Computer("Commodore PET", "Commodore PET", "Commodore/PET", "pet_", "D64 PRG WAV", "Commodore - PET"),
    "vic20": Computer("Commodore VIC-20", "Commodore VIC-20", "Commodore/VIC20", "vic1001_",
                       "CRT TAP D64 T64 G64 PRG A0 60 40 20 B0", "Commodore - VIC-20"),
    "plus4": Computer("Commodore C16 / Plus/4", "Commodore Plus 4", "Commodore/C16, C116 & Plus-4", "plus4_",
                       "TAP D64 G64 PRG BIN", "Commodore - Plus-4"),
    "fm7": Computer("Fujitsu FM-7", "Fujitsu FM-7", "Fujitsu/FM-7|Fujitsu/FM77-AV", "fm7_ fm77av",
                    "D77 D88 T77 MFM WAV"),
    "fmtowns": Computer("Fujitsu FM Towns", "Fujitsu FM Towns Marty", "Fujitsu/FM Towns", "fmtowns_flop",
                        "HDM D88 XDF MFM BIN"),
    "pc8001": Computer("NEC PC-8001", "", "NEC/PC-8001", "pc8001", "D88 CMT T88 WAV"),
    "pc6001": Computer("NEC PC-6001", "", "NEC/PC-6001", "pc6001", "ROM CAS P6 BIN WAV"),
    "pc88": Computer("NEC PC-88", "NEC PC-8801", "NEC/PC-8801|NEC/PC-88VA", "pc8801_ pc88va",
                     "D88 D80 T88 CMT XDF FDI WAV", "NEC - PC-88"),
    "zx81": Computer("Sinclair ZX80 / ZX81", "Sinclair ZX-81", "Sinclair/ZX80|Sinclair/ZX81", "zx80_ zx81_",
                     "P O TZX WAV", "Sinclair - ZX 81"),
    "spectrum": Computer("ZX Spectrum", "Sinclair ZX Spectrum", "Sinclair/ZX Spectrum", "spectrum_ specpls3_",
                         "TZX TAP DSK IPF TRD SCL Z80 SNA MDR MGT ROM", "Sinclair - ZX Spectrum"),
    "ql": Computer("Sinclair QL", "", "Sinclair/QL", "ql_", "MDV IMG"),
    "trs80": Computer("TRS-80 Model I", "Tandy TRS-80", "Tandy Radio Shack/TRS-80 Model I", "trs80_",
                      "DSK JV1 JV3 DMK CAS CMD BAS WAV"),
    "coco": Computer("TRS-80 Color Computer", "TRS-80 Color Computer", "Tandy Radio Shack/TRS-80 Color Computer",
                     "coco_", "ROM DSK CAS BIN CMD"),
    "cpc": Computer("Amstrad CPC", "Amstrad CPC", "Amstrad/CPC", "cpc_", "DSK CDT CPR IPF WAV", "Amstrad - CPC"),
    "msx": Computer("MSX", "Microsoft MSX|Microsoft MSX2|Microsoft MSX2+", "MSX/MSX|MSX/MSX2|MSX/MSX2+|MSX/TurboR",
                    "msx1_ msx2_ msx2p_ msxr_", "ROM DSK CAS DMK WAV", "Microsoft - MSX|Microsoft - MSX2"),
    "oric": Computer("Oric-1 / Atmos", "Oric Atmos", "Tangerine/Oric-1 & Oric Atmos", "oric1_", "TAP DSK WAV"),
    "to7": Computer("Thomson TO7", "", "Thomson/TO7", "to7_", "K7 M7 SAP QD BIN WAV", "Thomson - MOTO"),
    "mo5": Computer("Thomson MO5", "", "Thomson/MO5", "mo5_", "K7 M5 SAP FD QD BIN WAV", "Thomson - MOTO"),
    "ti99": Computer("TI-99/4A", "Texas Instruments TI 99/4A", "Texas Instruments/TI-99 4A", "ti99_", "DSK RPK"),
    "pcjr": Computer("IBM PCjr", "", "IBM/PCjr", "ibmpcjr_", "JRC IMG 360 BIN"),
}
