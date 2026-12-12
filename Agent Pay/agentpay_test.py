import argparse
import csv
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from web3 import Web3

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

RPC_URL = os.getenv("RPC_URL", "https://sepolia.base.org")
WALLET_ADDRESS = os.getenv("WALLET_ADDRESS", "")
GEBUEHR_WALLET = os.getenv("GEBUEHR_WALLET", "") or WALLET_ADDRESS
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "")
TAGESLIMIT = float(os.getenv("TAGESLIMIT", "1.0"))
MAX_EINZELZAHLUNG = float(os.getenv("MAX_EINZELZAHLUNG", "0.25"))
GEBUEHR_PROZENT = float(os.getenv("GEBUEHR_PROZENT", "1.0"))
TEST_BETRAG = float(os.getenv("TEST_BETRAG", "0.05"))
LIVE_MODE = os.getenv("LIVE_MODE", "false").strip().lower() in ("1", "true", "yes", "ja")
RUN_TESTS_DEFAULT = os.getenv("RUN_TESTS", "false").strip().lower() in ("1", "true", "yes", "ja")
WARTE_AUF_RECEIPT = os.getenv("WARTE_AUF_RECEIPT", "false").strip().lower() in ("1", "true", "yes", "ja")

w3 = Web3(Web3.HTTPProvider(RPC_URL))
print("Verbunden mit Base Sepolia:", w3.is_connected())
if w3.is_connected():
    print("Aktueller Block:", w3.eth.block_number)
print("--- AgentPay Geschäfts- & Test-Netzwerk gestartet ---")
print(f"RPC-Endpoint geladen: {RPC_URL}")
print(f"Wallet-Adresse geladen: {WALLET_ADDRESS}")
print(f"Tageslimit: {TAGESLIMIT:.4f} | Max. Einzelzahlung: {MAX_EINZELZAHLUNG:.4f} | Gebühr: {GEBUEHR_PROZENT}%")
print(f"Modus: {'LIVE (Base Sepolia)' if LIVE_MODE else 'SIMULATION'}")

if not RPC_URL or not WALLET_ADDRESS or "hier_eure" in WALLET_ADDRESS:
    raise ValueError("Bitte RPC_URL und eine gültige WALLET_ADDRESS in der .env eintragen.")

checksum_address = str(Web3.to_checksum_address(WALLET_ADDRESS))
gebuehren_ziel_adresse = str(Web3.to_checksum_address(GEBUEHR_WALLET)) if Web3.is_address(GEBUEHR_WALLET) else checksum_address
balance_wei = w3.eth.get_balance(checksum_address)
balance_eth = w3.from_wei(balance_wei, "ether")
print(f"Kontostand ({checksum_address}): {balance_eth} ETH")

chain_id = w3.eth.chain_id
print("Netzwerk Chain-ID:", chain_id)

gas_price_wei = w3.eth.gas_price
gas_gwei = w3.from_wei(gas_price_wei, "gwei")
print(f"Aktueller Gaspreis: {gas_gwei:.4f} Gwei")

AGENTEN = {
    "Agent A": {
        "rolle": "Auftraggeber / Koordinator",
        "adresse": checksum_address,
        "tageslimit": TAGESLIMIT,
    },
    "Agent B": {
        "rolle": "Datenanalyse",
        "adresse": "0x7E919307b19b58058f5b77904fcB85e9709f904f",
        "tageslimit": TAGESLIMIT,
    },
    "Agent C": {
        "rolle": "Qualitätscheck & Report",
        "adresse": "0x7E919307b19b58058f5b77904fcB85e9709f904f",
        "tageslimit": TAGESLIMIT,
    },
}

DEFAULT_KUNDEN = {
    "KUNDE-01": {"name": "Standard-Mandant", "tarif_faktor": 1.0, "tageslimit": TAGESLIMIT},
    "KUNDE-02": {"name": "Partner-Projekt", "tarif_faktor": 1.0, "tageslimit": TAGESLIMIT},
}

DEFAULT_PREISLISTE = {
    "MARKTDATEN_ANALYSE": {"titel": "Marktdaten-Analyse", "preis": TEST_BETRAG, "standard_agent": "Agent B"},
    "QUALITAETS_CHECK": {"titel": "Qualitätscheck & Report", "preis": TEST_BETRAG, "standard_agent": "Agent C"},
    "SONDER_AUSWERTUNG": {"titel": "Sonder-Auswertung", "preis": min(MAX_EINZELZAHLUNG, 0.15), "standard_agent": "Agent B"},
    "ABRECHNUNGS_CHECK": {"titel": "Abrechnungs-Check", "preis": 0.04, "standard_agent": "Agent B"},
}

log_datei = "zahlungen_log.json"
csv_datei = "abrechnung_export.csv"
auftraege_datei = "auftraege_log.json"
auftraege_csv_datei = "auftraege_export.csv"
kunden_datei = "kunden_log.json"
leistungen_datei = "leistungen_log.json"
backup_ordner = "backups"
belege_ordner = "belege"
export_ordner = "exports"

if os.path.exists(kunden_datei):
    with open(kunden_datei, "r", encoding="utf-8") as datei:
        KUNDEN = json.load(datei)
else:
    KUNDEN = dict(DEFAULT_KUNDEN)

if os.path.exists(leistungen_datei):
    with open(leistungen_datei, "r", encoding="utf-8") as datei:
        PREISLISTE = json.load(datei)
else:
    PREISLISTE = dict(DEFAULT_PREISLISTE)

if os.path.exists(log_datei):
    with open(log_datei, "r", encoding="utf-8") as datei:
        zahlungen_verlauf = json.load(datei)
else:
    zahlungen_verlauf = []

if os.path.exists(auftraege_datei):
    with open(auftraege_datei, "r", encoding="utf-8") as datei:
        auftraege_verlauf = json.load(datei)
else:
    auftraege_verlauf = []

zahlungs_zaehler = len(zahlungen_verlauf)

ZAHLUNG_SPALTEN = [
    "id",
    "beleg_id",
    "zeitstempel",
    "kunde_id",
    "aufgabe_id",
    "leistung",
    "status",
    "ist_testlauf",
    "grund",
    "von",
    "an_agent",
    "an",
    "gebuehr_an",
    "auszahlung",
    "gebuehr",
    "gesamtkosten",
    "modus",
    "tx_hash",
]

AUFTRAG_SPALTEN = [
    "aufgabe_id",
    "kunde_id",
    "erstellt_am",
    "leistungs_code",
    "leistung",
    "betrag",
    "von",
    "an_agent",
    "status",
    "ist_testlauf",
]


def speichere_log():
    with open(log_datei, "w", encoding="utf-8") as datei:
        json.dump(zahlungen_verlauf, datei, indent=2, ensure_ascii=False)


def speichere_auftraege():
    with open(auftraege_datei, "w", encoding="utf-8") as datei:
        json.dump(auftraege_verlauf, datei, indent=2, ensure_ascii=False)


def speichere_kunden():
    with open(kunden_datei, "w", encoding="utf-8") as datei:
        json.dump(KUNDEN, datei, indent=2, ensure_ascii=False)


def speichere_leistungen():
    with open(leistungen_datei, "w", encoding="utf-8") as datei:
        json.dump(PREISLISTE, datei, indent=2, ensure_ascii=False)


def log_snapshot():
    if not os.path.exists(log_datei):
        return None
    os.makedirs(backup_ordner, exist_ok=True)
    zeit_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    ziel = os.path.join(backup_ordner, f"zahlungen_log_{zeit_tag}.json")
    shutil.copy2(log_datei, ziel)
    return ziel


def schreibe_zahlungen_csv(eintraege, ziel_datei):
    with open(ziel_datei, "w", newline="", encoding="utf-8") as datei:
        writer = csv.DictWriter(datei, fieldnames=ZAHLUNG_SPALTEN, extrasaction="ignore")
        writer.writeheader()
        for eintrag in eintraege:
            writer.writerow(eintrag)
    return ziel_datei


def exportiere_csv(ziel_datei=csv_datei):
    return schreibe_zahlungen_csv(zahlungen_verlauf, ziel_datei)


def exportiere_kunden_belege(kunde_id, ziel_ordner=belege_ordner):
    sicherer_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(kunde_id))
    os.makedirs(ziel_ordner, exist_ok=True)
    belege = suche_zahlungen(kunde_id=kunde_id, status="bezahlt")
    ziel = os.path.join(ziel_ordner, f"beleg_{sicherer_id}_{datetime.now().strftime('%Y%m%d')}.csv")
    return schreibe_zahlungen_csv(belege, ziel)


def exportiere_auftraege_csv(ziel_datei=auftraege_csv_datei):
    with open(ziel_datei, "w", newline="", encoding="utf-8") as datei:
        writer = csv.DictWriter(datei, fieldnames=AUFTRAG_SPALTEN, extrasaction="ignore")
        writer.writeheader()
        for eintrag in auftraege_verlauf:
            writer.writerow(eintrag)
    return ziel_datei


def exportiere_paket():
    zeit_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    paket_dir = os.path.join(export_ordner, f"paket_{zeit_tag}")
    os.makedirs(paket_dir, exist_ok=True)
    schreibe_zahlungen_csv(zahlungen_verlauf, os.path.join(paket_dir, "abrechnung_export.csv"))
    exportiere_auftraege_csv(os.path.join(paket_dir, "auftraege_export.csv"))
    for kid in KUNDEN:
        exportiere_kunden_belege(kid, ziel_ordner=paket_dir)

    bezahlte = bezahlte_zahlungen()
    zusammenfassung = {
        "erstellt_am": datetime.now().isoformat(timespec="seconds"),
        "netzwerk": "base-sepolia",
        "chain_id": chain_id,
        "modus": "LIVE" if LIVE_MODE else "SIMULATION",
        "auftraege_gesamt": len(auftraege_verlauf),
        "zahlungen_gesamt": len(zahlungen_verlauf),
        "bezahlte_zahlungen": len(bezahlte),
        "brutto_volumen": round(sum(float(e.get("gesamtkosten", 0.0)) for e in bezahlte), 6),
        "netto_auszahlung": round(sum(float(e.get("auszahlung", 0.0)) for e in bezahlte), 6),
        "gebuehren_summe": round(sum(float(e.get("gebuehr", 0.0)) for e in bezahlte), 6),
    }
    with open(os.path.join(paket_dir, "summary.json"), "w", encoding="utf-8") as datei:
        json.dump(zusammenfassung, datei, indent=2, ensure_ascii=False)
    return paket_dir


def letztes_paket_report():
    pakete = sorted(os.listdir(export_ordner)) if os.path.isdir(export_ordner) else []
    if not pakete:
        print("\n=== Letztes Export-Paket: keines vorhanden ===\n")
        return None
    letztes = pakete[-1]
    summary_pfad = os.path.join(export_ordner, letztes, "summary.json")
    print(f"\n=== Letztes Export-Paket ({letztes}) ===")
    if os.path.exists(summary_pfad):
        with open(summary_pfad, "r", encoding="utf-8") as datei:
            daten = json.load(datei)
        for k, v in daten.items():
            print(f"  - {k}: {v}")
    else:
        print("  - Keine summary.json gefunden.")
    print("============================================\n")
    return letztes


def export_uebersicht():
    pakete = sorted(os.listdir(export_ordner)) if os.path.isdir(export_ordner) else []
    belege = sorted(os.listdir(belege_ordner)) if os.path.isdir(belege_ordner) else []
    snaps = sorted(os.listdir(backup_ordner)) if os.path.isdir(backup_ordner) else []
    print("\n=== Export- & Archiv-Übersicht ===")
    print(f"Export-Pakete ({len(pakete)}): {pakete[-3:] if pakete else '[]'}")
    print(f"Beleg-Dateien ({len(belege)}): {belege[-4:] if belege else '[]'}")
    print(f"Snapshots     ({len(snaps)}): {snaps[-3:] if snaps else '[]'}")
    print("===================================\n")


def csv_integritaet_check():
    dateien = [csv_datei, auftraege_csv_datei]
    fehler = 0
    for pfad in dateien:
        if not os.path.exists(pfad) or os.path.getsize(pfad) == 0:
            fehler += 1
    print(f"CSV-Integritäts-Check: {len(dateien) - fehler}/{len(dateien)} CSV-Dateien gültig")
    return fehler == 0


def csv_spalten_check():
    pruefungen = [
        (csv_datei, ZAHLUNG_SPALTEN),
        (auftraege_csv_datei, AUFTRAG_SPALTEN),
    ]
    fehler = 0
    for pfad, erwartete in pruefungen:
        if not os.path.exists(pfad):
            fehler += 1
            continue
        with open(pfad, "r", newline="", encoding="utf-8") as datei:
            reader = csv.reader(datei)
            kopf = next(reader, [])
            if kopf != erwartete:
                fehler += 1
    print(f"CSV-Spalten-Check: {len(pruefungen) - fehler}/{len(pruefungen)} Kopfzeilen exakt")
    return fehler == 0


def log_struktur_check():
    pflichtfelder = {"id", "zeitstempel", "kunde_id", "status", "gesamtkosten"}
    fehler = 0
    for eintrag in zahlungen_verlauf:
        if not pflichtfelder.issubset(eintrag.keys()):
            fehler += 1
    print(f"Log-Struktur-Check: {len(zahlungen_verlauf)} Einträge geprüft | {fehler} unvollständig")
    return fehler == 0


def tx_receipt_check(tx_hash):
    if not tx_hash:
        print("Receipt-Check: Kein TX-Hash angegeben.")
        return None
    if not w3.is_connected():
        print("Receipt-Check: Keine RPC-Verbindung.")
        return None
    try:
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        status_ok = getattr(receipt, "status", 0) == 1
        block_nr = getattr(receipt, "blockNumber", None)
        gas_used = getattr(receipt, "gasUsed", None)
        print(
            f"Receipt-Check ({tx_hash[:12]}...): status={'OK (1)' if status_ok else 'FEHLER (0)'} | "
            f"Block={block_nr} | Gas={gas_used}"
        )
        return receipt
    except Exception as exc:
        print(f"Receipt-Check ({tx_hash[:12]}...): Noch nicht bestätigt oder nicht gefunden ({exc})")
        return None


def system_gesundheits_check():
    ok_konfig = konfig_check()
    ok_struktur = log_struktur_check()
    ok_integritaet = log_integritaet_check()
    ok_csv = csv_integritaet_check() and csv_spalten_check()
    ok_live = live_bereitschaft_check()
    gesamt_ok = ok_konfig and ok_struktur and ok_integritaet and ok_csv
    print(f"Gesundheits-Check: {'ALLES STABIL' if gesamt_ok else 'AUFFÄLLIGKEITEN'} | Live-bereit: {ok_live}")
    return gesamt_ok


def reset_log():
    global zahlungen_verlauf, zahlungs_zaehler, auftraege_verlauf
    log_snapshot()
    zahlungen_verlauf = []
    auftraege_verlauf = []
    zahlungs_zaehler = 0
    speichere_log()
    speichere_auftraege()
    exportiere_csv()
    exportiere_auftraege_csv()
    print("Zahlungslog, Aufträge und CSV-Exporte wurden zurückgesetzt (Snapshot gesichert).")


def heutiges_datum():
    return datetime.now().strftime("%Y-%m-%d")


def aktueller_monat():
    return datetime.now().strftime("%Y-%m")


def bezahlte_zahlungen(nur_echtlauf=False):
    return [
        eintrag for eintrag in zahlungen_verlauf
        if eintrag.get("status", "bezahlt") == "bezahlt"
        and (not nur_echtlauf or not eintrag.get("ist_testlauf", False))
    ]


def zahlungen_zeitraum(von_datum, bis_datum, nur_bezahlt=True, nur_echtlauf=False):
    ergebnis = []
    for eintrag in zahlungen_verlauf:
        tag = str(eintrag.get("zeitstempel", ""))[:10]
        if von_datum <= tag <= bis_datum:
            if nur_bezahlt and eintrag.get("status", "bezahlt") != "bezahlt":
                continue
            if nur_echtlauf and eintrag.get("ist_testlauf", False):
                continue
            ergebnis.append(eintrag)
    return ergebnis


def zahlungen_im_monat(monat=None, nur_bezahlt=True, nur_echtlauf=False):
    ziel_monat = monat or aktueller_monat()
    return [
        eintrag for eintrag in zahlungen_verlauf
        if str(eintrag.get("zeitstempel", "")).startswith(ziel_monat)
        and (not nur_bezahlt or eintrag.get("status", "bezahlt") == "bezahlt")
        and (not nur_echtlauf or not eintrag.get("ist_testlauf", False))
    ]


def zahlungen_heute(nur_bezahlt=True, nur_echtlauf=False):
    heute = heutiges_datum()
    return [
        eintrag for eintrag in zahlungen_verlauf
        if str(eintrag.get("zeitstempel", "")).startswith(heute)
        and (not nur_bezahlt or eintrag.get("status", "bezahlt") == "bezahlt")
        and (not nur_echtlauf or not eintrag.get("ist_testlauf", False))
    ]


def zahlungen_letzte_tage(tage=7, nur_bezahlt=True, nur_echtlauf=False):
    start = (datetime.now() - timedelta(days=max(0, int(tage) - 1))).strftime("%Y-%m-%d")
    return zahlungen_zeitraum(start, heutiges_datum(), nur_bezahlt=nur_bezahlt, nur_echtlauf=nur_echtlauf)


def suche_zahlungen(kunde_id=None, aufgabe_id=None, agent=None, status=None, beleg_id=None, zahlungs_id=None):
    treffer = []
    for e in zahlungen_verlauf:
        if kunde_id and e.get("kunde_id") != kunde_id:
            continue
        if aufgabe_id and e.get("aufgabe_id") != aufgabe_id:
            continue
        if agent and e.get("von") != agent and e.get("an_agent") != agent:
            continue
        if status and e.get("status") != status:
            continue
        if beleg_id and e.get("beleg_id") != beleg_id:
            continue
        if zahlungs_id and e.get("id") != zahlungs_id:
            continue
        treffer.append(e)
    return treffer


def zahlungen_suchen_report(kunde_id=None, aufgabe_id=None, agent=None, status=None):
    treffer = suche_zahlungen(kunde_id=kunde_id, aufgabe_id=aufgabe_id, agent=agent, status=status)
    print(f"\n=== Zahlungs-Suche ({len(treffer)} Treffer) ===")
    for e in treffer[-10:]:
        print(
            f"  - {e.get('id')} | {e.get('zeitstempel')} | {e.get('kunde_id')} | "
            f"{e.get('status')} | {e.get('von')} -> {e.get('an_agent')} | {e.get('gesamtkosten')} USDC"
        )
    print("==========================================\n")
    return treffer


def letzte_zahlungen_report(anzahl=5):
    auswahl = zahlungen_verlauf[-max(1, int(anzahl)):]
    print(f"\n=== Letzte {len(auswahl)} Zahlungen ===")
    for e in auswahl:
        print(
            f"  - {e.get('id')} | {e.get('status')} | {e.get('kunde_id')} | "
            f"{e.get('von')} -> {e.get('an_agent')} | {e.get('gesamtkosten')} USDC"
        )
    print("===============================\n")


def beleg_details(suchbegriff):
    treffer = suche_zahlungen(beleg_id=suchbegriff) or suche_zahlungen(zahlungs_id=suchbegriff)
    if not treffer:
        print(f"Kein Beleg oder Zahlungseintrag für '{suchbegriff}' gefunden.")
        return None
    e = treffer[-1]
    print("\n=== Beleg-Details ===")
    for schluessel in [
        "id", "beleg_id", "zeitstempel", "kunde_id", "aufgabe_id", "leistung",
        "status", "ist_testlauf", "grund", "von", "an_agent", "an", "auszahlung",
        "gebuehr", "gesamtkosten", "modus", "tx_hash",
    ]:
        print(f"  {schluessel}: {e.get(schluessel, '')}")
    print("=====================\n")
    return e


def auftrag_existiert(aufgabe_id):
    return any(a.get("aufgabe_id") == aufgabe_id for a in auftraege_verlauf)


def suche_auftraege(kunde_id=None, status=None, agent=None):
    treffer = []
    for a in auftraege_verlauf:
        if kunde_id and a.get("kunde_id") != kunde_id:
            continue
        if status and a.get("status") != status:
            continue
        if agent and a.get("von") != agent and a.get("an_agent") != agent:
            continue
        treffer.append(a)
    return treffer


def auftraege_suchen_report(kunde_id=None, status=None, agent=None):
    treffer = suche_auftraege(kunde_id=kunde_id, status=status, agent=agent)
    print(f"\n=== Auftrags-Suche ({len(treffer)} Treffer) ===")
    for a in treffer[-10:]:
        print(
            f"  - {a.get('aufgabe_id')} | {a.get('kunde_id')} | {a.get('status')} | "
            f"{a.get('von')} -> {a.get('an_agent')} | {a.get('leistung')} ({a.get('betrag')} USDC)"
        )
    print("==========================================\n")
    return treffer


def auftraege_status_report():
    zaehler = {}
    for a in auftraege_verlauf:
        st = a.get("status", "unbekannt")
        zaehler[st] = zaehler.get(st, 0) + 1
    print("\n=== Auftrags-Status-Verteilung ===")
    for st, anzahl in sorted(zaehler.items()):
        print(f"  - {st}: {anzahl}")
    print("==================================\n")


def letzte_auftraege_report(anzahl=5):
    auswahl = auftraege_verlauf[-max(1, int(anzahl)):]
    print(f"\n=== Letzte {len(auswahl)} Aufträge ===")
    for a in auswahl:
        print(
            f"  - {a.get('aufgabe_id')} | {a.get('status')} | {a.get('kunde_id')} | "
            f"{a.get('von')} -> {a.get('an_agent')} | {a.get('betrag')} USDC"
        )
    print("===============================\n")


def kunde_anlegen(kunde_id, name, tarif_faktor=1.0, tageslimit=TAGESLIMIT):
    KUNDEN[kunde_id] = {
        "name": name,
        "tarif_faktor": float(tarif_faktor),
        "tageslimit": float(tageslimit),
    }
    speichere_kunden()
    return f"Kunde '{kunde_id}' ({name}, Faktor {float(tarif_faktor):.2f}, Limit {float(tageslimit):.4f}) gespeichert."


def kunde_tarif_setzen(kunde_id, tarif_faktor):
    if kunde_id not in KUNDEN:
        return f"FEHLER: Kunde '{kunde_id}' nicht gefunden"
    KUNDEN[kunde_id]["tarif_faktor"] = float(tarif_faktor)
    speichere_kunden()
    return f"Tarif-Faktor für '{kunde_id}' auf {float(tarif_faktor):.2f} gesetzt."


def kunden_tageslimit(kunde_id):
    if kunde_id in KUNDEN and "tageslimit" in KUNDEN[kunde_id]:
        return float(KUNDEN[kunde_id]["tageslimit"])
    return TAGESLIMIT


def kunden_limit_report():
    heutige = zahlungen_heute(nur_bezahlt=True)
    print("\n=== Kunden-Tageslimit heute ===")
    for kid, daten in KUNDEN.items():
        limit = kunden_tageslimit(kid)
        genutzt = sum(
            float(e.get("gesamtkosten", 0.0))
            for e in heutige if e.get("kunde_id") == kid
        )
        frei = max(0.0, round(limit - genutzt, 6))
        print(f"  - {kid} ({daten['name']}): genutzt {genutzt:.4f} / {limit:.4f} USDC | frei {frei:.4f} USDC")
    print("===============================\n")


def kunden_detail_report():
    heutige = zahlungen_heute(nur_bezahlt=True)
    print("\n=== Kunden-Detailübersicht ===")
    for kid, daten in KUNDEN.items():
        auftraege_k = [a for a in auftraege_verlauf if a.get("kunde_id") == kid]
        offen_k = sum(1 for a in auftraege_k if a.get("status") == "offen")
        bezahlt_k = sum(1 for a in auftraege_k if a.get("status") == "bezahlt")
        genutzt_heute = sum(float(e.get("gesamtkosten", 0.0)) for e in heutige if e.get("kunde_id") == kid)
        print(
            f"  - {kid} ({daten['name']}): Faktor {daten.get('tarif_faktor', 1.0):.2f} | "
            f"Limit {kunden_tageslimit(kid):.4f} (heute {genutzt_heute:.4f}) | "
            f"Aufträge: {bezahlt_k} bezahlt, {offen_k} offen"
        )
    print("==============================\n")


def leistung_anlegen(code, titel, preis, standard_agent="Agent B"):
    if standard_agent not in AGENTEN:
        return f"FEHLER: Unbekannter Agent '{standard_agent}'"
    if float(preis) <= 0:
        return "FEHLER: Preis muss größer als 0 sein"
    PREISLISTE[code] = {"titel": titel, "preis": float(preis), "standard_agent": standard_agent}
    speichere_leistungen()
    return f"Leistung '{code}' ({titel}, {float(preis):.4f} USDC -> {standard_agent}) angelegt."


def leistung_anlegen_cli(werte):
    if not werte or len(werte) < 2:
        return "FEHLER: Bitte angeben: --leistung-neu CODE PREIS [TITEL] [AGENT]"
    code = str(werte[0]).strip().upper()
    try:
        preis = float(werte[1])
    except ValueError:
        return f"FEHLER: Ungültiger Preis '{werte[1]}'"
    titel = str(werte[2]).strip() if len(werte) >= 3 else code.replace("_", " ").title()
    agent = str(werte[3]).strip() if len(werte) >= 4 else "Agent B"
    return leistung_anlegen(code, titel, preis, standard_agent=agent)


def konfig_check():
    probleme = []
    if TAGESLIMIT <= 0 or MAX_EINZELZAHLUNG <= 0:
        probleme.append("Limits müssen größer als 0 sein")
    if MAX_EINZELZAHLUNG > TAGESLIMIT:
        probleme.append("MAX_EINZELZAHLUNG ist größer als TAGESLIMIT")
    if not (0 <= GEBUEHR_PROZENT <= 50):
        probleme.append("GEBUEHR_PROZENT liegt außerhalb 0..50%")
    for name, daten in AGENTEN.items():
        if not Web3.is_address(daten.get("adresse", "")):
            probleme.append(f"Ungültige Adresse bei {name}")
    for code, paket in PREISLISTE.items():
        if float(paket.get("preis", 0)) <= 0:
            probleme.append(f"Preis <= 0 bei Leistungscode {code}")
        if paket.get("standard_agent") not in AGENTEN:
            probleme.append(f"Unbekannter Standard-Agent bei {code}")
    print(f"Konfig-Check: {len(probleme)} Problem(e) | Agenten: {len(AGENTEN)} | Kunden: {len(KUNDEN)} | Leistungen: {len(PREISLISTE)}")
    return len(probleme) == 0


def log_integritaet_check():
    abweichungen = 0
    for e in bezahlte_zahlungen():
        ausz = float(e.get("auszahlung", 0.0))
        geb = float(e.get("gebuehr", 0.0))
        ges = float(e.get("gesamtkosten", ausz + geb))
        if abs((ausz + geb) - ges) > 1e-5:
            abweichungen += 1
    print(f"Integritäts-Check ({len(bezahlte_zahlungen())} bezahlt): {abweichungen} Abweichung(en)")
    return abweichungen == 0


def live_bereitschaft_check():
    hat_key = bool(PRIVATE_KEY.strip())
    verbunden = bool(w3.is_connected())
    gas_ok = balance_wei > 0
    bereit = LIVE_MODE and hat_key and verbunden and gas_ok
    print(
        f"Live-Bereitschaft: LIVE_MODE={LIVE_MODE} | Key={hat_key} | "
        f"RPC={verbunden} | Gas-ETH={gas_ok} -> Bereit für Live-TX: {bereit}"
    )
    return bereit


def system_status():
    snapshots = len(os.listdir(backup_ordner)) if os.path.isdir(backup_ordner) else 0
    belege = len(os.listdir(belege_ordner)) if os.path.isdir(belege_ordner) else 0
    pakete = len(os.listdir(export_ordner)) if os.path.isdir(export_ordner) else 0
    print(
        f"System-Status: {len(auftraege_verlauf)} Aufträge | {len(zahlungen_verlauf)} Log-Einträge | "
        f"{snapshots} Snapshot(s) | {belege} Beleg-Datei(en) | {pakete} Export-Paket(e)"
    )


def aufgabe_bereits_bezahlt(aufgabe_id):
    if not aufgabe_id:
        return False
    return any(
        eintrag.get("aufgabe_id") == aufgabe_id
        and eintrag.get("status", "bezahlt") == "bezahlt"
        for eintrag in zahlungen_verlauf
    )


def berechne_zahlung(betrag, gebuehr_prozent=GEBUEHR_PROZENT):
    gebuehr = round(betrag * (gebuehr_prozent / 100), 6)
    empfaenger_betrag = round(betrag - gebuehr, 6)
    return empfaenger_betrag, gebuehr


def agent_tageslimit(agent_name):
    if agent_name in AGENTEN and "tageslimit" in AGENTEN[agent_name]:
        return float(AGENTEN[agent_name]["tageslimit"])
    return TAGESLIMIT


def pruefe_tageslimit(betrag, limit=TAGESLIMIT, agent_name=None, kunde_id=None):
    heutige = zahlungen_heute(nur_bezahlt=True)
    if agent_name:
        heutige = [e for e in heutige if e.get("von") == agent_name]
    if kunde_id:
        heutige = [e for e in heutige if e.get("kunde_id") == kunde_id]
    gesamt_heute = sum(
        float(eintrag.get("gesamtkosten", float(eintrag["auszahlung"]) + float(eintrag["gebuehr"])))
        for eintrag in heutige
    )
    return round(gesamt_heute + betrag, 6) <= round(limit, 6)


def pruefe_freigabe(betrag, von_agent, an_agent, aufgabe_id):
    if von_agent == an_agent:
        return False, "FEHLER: Agent kann sich nicht selbst bezahlen"
    if betrag > MAX_EINZELZAHLUNG:
        return False, f"FEHLER: Betrag überschreitet Einzel-Limit ({MAX_EINZELZAHLUNG:.4f} USDC)"
    if aufgabe_bereits_bezahlt(aufgabe_id):
        return False, f"FEHLER: Aufgabe '{aufgabe_id}' wurde bereits bezahlt"
    return True, "OK"


def logge_abgelehnte_zahlung(empfaenger_adresse, betrag, von_agent, an_agent, aufgabe_id, leistung, grund, kunde_id="KUNDE-01", ist_testlauf=False):
    global zahlungs_zaehler
    zahlungs_zaehler += 1
    zahlungs_id = f"PAY-{zahlungs_zaehler:03d}"
    eintrag = {
        "id": zahlungs_id,
        "beleg_id": "",
        "tx_hash": "",
        "zeitstempel": datetime.now().isoformat(timespec="seconds"),
        "kunde_id": kunde_id,
        "aufgabe_id": aufgabe_id,
        "leistung": leistung,
        "status": "abgelehnt",
        "ist_testlauf": bool(ist_testlauf),
        "grund": grund,
        "von": von_agent,
        "an_agent": an_agent,
        "an": str(empfaenger_adresse).strip(),
        "gebuehr_an": gebuehren_ziel_adresse,
        "auszahlung": 0.0,
        "gebuehr": 0.0,
        "gesamtkosten": round(max(0.0, float(betrag)), 6),
        "modus": "ABGELEHNT",
    }
    zahlungen_verlauf.append(eintrag)
    speichere_log()
    return grund


def zahlung_stornieren(zahlungs_id, grund="Manuelle Stornierung"):
    for eintrag in zahlungen_verlauf:
        if eintrag.get("id") == zahlungs_id:
            if eintrag.get("status") == "storniert":
                return f"FEHLER: Zahlung '{zahlungs_id}' ist bereits storniert"
            if eintrag.get("status") != "bezahlt":
                return f"FEHLER: Zahlung '{zahlungs_id}' hat Status '{eintrag.get('status')}' und kann nicht storniert werden"
            eintrag["status"] = "storniert"
            eintrag["grund"] = grund
            eintrag["auszahlung"] = 0.0
            eintrag["gebuehr"] = 0.0
            eintrag["gesamtkosten"] = 0.0
            eintrag["modus"] = "STORNIERT"
            speichere_log()
            exportiere_csv()
            return f"Zahlung '{zahlungs_id}' wurde storniert ({grund})."
    return f"FEHLER: Zahlung '{zahlungs_id}' nicht gefunden"


def status_bericht(schritt_betrag=TEST_BETRAG):
    heutige = zahlungen_heute(nur_bezahlt=True)
    auszahlung_heute = sum(float(eintrag["auszahlung"]) for eintrag in heutige)
    gebuehr_heute = sum(float(eintrag["gebuehr"]) for eintrag in heutige)
    rest = max(0.0, round(TAGESLIMIT - (auszahlung_heute + gebuehr_heute), 6))
    moeglich = int(rest // schritt_betrag) if schritt_betrag > 0 else 0
    print(
        f"--- Status ({heutiges_datum()}): {len(heutige)} bezahlte Aufträge heute | "
        f"Rest: {rest:.4f} USDC | Noch {moeglich}x {schritt_betrag:.2f} USDC möglich ---"
    )


def kurz_status():
    bezahlte = bezahlte_zahlungen()
    echte = bezahlte_zahlungen(nur_echtlauf=True)
    brutto = sum(float(e.get("gesamtkosten", 0.0)) for e in bezahlte)
    brutto_echt = sum(float(e.get("gesamtkosten", 0.0)) for e in echte)
    print(
        f"Kurz-Status: {len(auftraege_verlauf)} Aufträge | {len(bezahlte)} bezahlt ({len(echte)} echt) | "
        f"Brutto: {brutto:.4f} USDC (Echt: {brutto_echt:.4f}) | Modus: {'LIVE' if LIVE_MODE else 'SIM'}"
    )


def dry_run_tx(ziel_adresse, betrag_eth=0.0):
    sender = checksum_address
    ziel = str(Web3.to_checksum_address(ziel_adresse))
    geschaetzt_gas = 21000
    geschaetzte_kosten_wei = geschaetzt_gas * w3.eth.gas_price + w3.to_wei(betrag_eth, "ether")
    reicht_guthaben = balance_wei >= geschaetzte_kosten_wei
    return {
        "von": sender,
        "an": ziel,
        "betrag_eth": betrag_eth,
        "geschaetzte_kosten_eth": float(w3.from_wei(geschaetzte_kosten_wei, "ether")),
        "guthaben_ausreichend": reicht_guthaben,
    }
def sende_base_sepolia_tx(ziel_adresse, betrag_eth, warte_receipt=WARTE_AUF_RECEIPT):
    if not LIVE_MODE:
        return "SIMULATION", ""
    if not PRIVATE_KEY:
        raise ValueError("PRIVATE_KEY fehlt in der .env für LIVE_MODE=true.")
    if not w3.is_connected():
        raise ConnectionError("Keine Verbindung zu Base Sepolia.")

    check = dry_run_tx(ziel_adresse, betrag_eth)
    if not check["guthaben_ausreichend"]:
        raise ValueError(
            f"Zu wenig ETH für Gas/Betrag ({balance_eth} ETH vorhanden, "
            f"ca. {check['geschaetzte_kosten_eth']:.8f} ETH benötigt)."
        )

    sender = checksum_address
    ziel = check["an"]
    nonce = w3.eth.get_transaction_count(sender)
    tx = {
        "nonce": nonce,
        "to": ziel,
        "value": w3.to_wei(betrag_eth, "ether"),
        "gas": 21000,
        "gasPrice": w3.eth.gas_price,
        "chainId": w3.eth.chain_id,
    }
    signed_tx = w3.eth.account.sign_transaction(tx, private_key=PRIVATE_KEY)
    tx_hash_hex = str(w3.to_hex(w3.eth.send_raw_transaction(signed_tx.raw_transaction)))

    if warte_receipt:
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash_hex, timeout=120)
        if getattr(receipt, "status", 1) == 0:
            raise RuntimeError(f"On-Chain-Transaktion fehlgeschlagen (Receipt status=0): {tx_hash_hex}")
        return "LIVE_BESTAETIGT", tx_hash_hex

    return "LIVE_GESENDET", tx_hash_hex


def verarbeite_agent_zahlung(
    empfaenger_adresse,
    betrag,
    gebuehr_prozent=GEBUEHR_PROZENT,
    von_agent="Agent A",
    an_agent="Agent B",
    aufgabe_id="TASK-001",
    leistung="Datenanalyse",
    kunde_id="KUNDE-01",
    live_tx=False,
    betrag_eth_live=0.0,
    ist_testlauf=False,
):
    global zahlungs_zaehler

    if not Web3.is_address(empfaenger_adresse):
        return logge_abgelehnte_zahlung(
            empfaenger_adresse, betrag, von_agent, an_agent, aufgabe_id, leistung,
            "FEHLER: Ungültige Empfänger-Adresse", kunde_id=kunde_id, ist_testlauf=ist_testlauf
        )

    if betrag <= 0:
        return logge_abgelehnte_zahlung(
            empfaenger_adresse, betrag, von_agent, an_agent, aufgabe_id, leistung,
            "FEHLER: Betrag muss größer als 0 sein", kunde_id=kunde_id, ist_testlauf=ist_testlauf
        )

    freigegeben, grund = pruefe_freigabe(betrag, von_agent, an_agent, aufgabe_id)
    if not freigegeben:
        return logge_abgelehnte_zahlung(
            empfaenger_adresse, betrag, von_agent, an_agent, aufgabe_id, leistung, grund,
            kunde_id=kunde_id, ist_testlauf=ist_testlauf
        )

    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    gesamtkosten = round(auszahlung + gebuehr, 6)

    limit_fuer_agent = agent_tageslimit(von_agent)
    limit_fuer_kunde = kunden_tageslimit(kunde_id)
    if (
        not pruefe_tageslimit(gesamtkosten, limit=TAGESLIMIT)
        or not pruefe_tageslimit(gesamtkosten, limit=limit_fuer_agent, agent_name=von_agent)
        or not pruefe_tageslimit(gesamtkosten, limit=limit_fuer_kunde, kunde_id=kunde_id)
    ):
        return logge_abgelehnte_zahlung(
            empfaenger_adresse, betrag, von_agent, an_agent, aufgabe_id, leistung,
            "FEHLER: Tageslimit überschritten", kunde_id=kunde_id, ist_testlauf=ist_testlauf
        )

    zahlungs_zaehler += 1
    zahlungs_id = f"PAY-{zahlungs_zaehler:03d}"
    beleg_id = f"BLG-{datetime.now().strftime('%Y%m%d')}-{zahlungs_zaehler:03d}"
    ziel = str(Web3.to_checksum_address(empfaenger_adresse.strip()))

    tx_status = "SIMULATION"
    tx_hash = ""
    if live_tx and LIVE_MODE:
        try:
            tx_status, tx_hash = sende_base_sepolia_tx(ziel, betrag_eth_live)
        except Exception as exc:
            zahlungs_zaehler -= 1
            return logge_abgelehnte_zahlung(
                ziel, betrag, von_agent, an_agent, aufgabe_id, leistung,
                f"FEHLER: Live-TX fehlgeschlagen ({exc})", kunde_id=kunde_id, ist_testlauf=ist_testlauf
            )

    eintrag = {
        "id": zahlungs_id,
        "beleg_id": beleg_id,
        "tx_hash": tx_hash,
        "zeitstempel": datetime.now().isoformat(timespec="seconds"),
        "kunde_id": kunde_id,
        "aufgabe_id": aufgabe_id,
        "leistung": leistung,
        "status": "bezahlt",
        "ist_testlauf": bool(ist_testlauf),
        "grund": "",
        "von": von_agent,
        "an_agent": an_agent,
        "an": ziel,
        "gebuehr_an": gebuehren_ziel_adresse,
        "auszahlung": auszahlung,
        "gebuehr": gebuehr,
        "gesamtkosten": gesamtkosten,
        "modus": tx_status,
    }

    zahlungen_verlauf.append(eintrag)
    speichere_log()

    hash_info = f" | TX: {tx_hash[:12]}..." if tx_hash else ""
    meldung = (
        f"[{zahlungs_id} | {beleg_id} | {kunde_id}] {von_agent} -> {an_agent} ({leistung}): "
        f"{auszahlung:.4f} USDC netto (Gebühr: {gebuehr:.4f} USDC) [{tx_status}{hash_info}]"
    )
    status_bericht()
    return meldung


def beauftrage_agent(von_agent, an_agent, betrag, aufgabe_id, leistung, kunde_id="KUNDE-01", live_tx=False, betrag_eth_live=0.0, ist_testlauf=False):
    if an_agent not in AGENTEN:
        return logge_abgelehnte_zahlung(
            "", betrag, von_agent, an_agent, aufgabe_id, leistung,
            f"FEHLER: Unbekannter Agent '{an_agent}'", kunde_id=kunde_id, ist_testlauf=ist_testlauf
        )
    ziel_adresse = AGENTEN[an_agent]["adresse"]
    return verarbeite_agent_zahlung(
        empfaenger_adresse=ziel_adresse,
        betrag=betrag,
        gebuehr_prozent=GEBUEHR_PROZENT,
        von_agent=von_agent,
        an_agent=an_agent,
        aufgabe_id=aufgabe_id,
        leistung=leistung,
        kunde_id=kunde_id,
        live_tx=live_tx,
        betrag_eth_live=betrag_eth_live,
        ist_testlauf=ist_testlauf,
    )


def auftrag_anlegen(aufgabe_id, leistungs_code, von_agent="Agent A", an_agent=None, kunde_id="KUNDE-01", ist_testlauf=False):
    if auftrag_existiert(aufgabe_id):
        return f"FEHLER: Auftrag '{aufgabe_id}' existiert bereits"
    if leistungs_code not in PREISLISTE:
        return f"FEHLER: Unbekannter Leistungscode '{leistungs_code}'"
    if kunde_id not in KUNDEN:
        return f"FEHLER: Unbekannter Kunde '{kunde_id}'"
    paket = PREISLISTE[leistungs_code]
    kunde = KUNDEN[kunde_id]
    ziel_agent = an_agent or paket["standard_agent"]
    betrag = round(float(paket["preis"]) * float(kunde.get("tarif_faktor", 1.0)), 6)
    auftrag = {
        "aufgabe_id": aufgabe_id,
        "kunde_id": kunde_id,
        "erstellt_am": datetime.now().isoformat(timespec="seconds"),
        "leistungs_code": leistungs_code,
        "leistung": paket["titel"],
        "betrag": betrag,
        "von": von_agent,
        "an_agent": ziel_agent,
        "status": "offen",
        "ist_testlauf": bool(ist_testlauf),
    }
    auftraege_verlauf.append(auftrag)
    speichere_auftraege()
    return auftrag


def auftrag_status_setzen(aufgabe_id, neuer_status):
    erlaubt = {"offen", "storniert", "fehlgeschlagen"}
    if neuer_status not in erlaubt:
        return f"FEHLER: Status '{neuer_status}' nicht erlaubt"
    for auftrag in auftraege_verlauf:
        if auftrag.get("aufgabe_id") == aufgabe_id:
            if auftrag.get("status") == "bezahlt":
                return f"FEHLER: Bezahlter Auftrag '{aufgabe_id}' kann nicht geändert werden"
            auftrag["status"] = neuer_status
            speichere_auftraege()
            exportiere_auftraege_csv()
            return f"Auftrag '{aufgabe_id}' steht nun auf '{neuer_status}'."
    return f"FEHLER: Aufgabe '{aufgabe_id}' nicht gefunden"


def auftrag_ausfuehren(aufgabe_id, live_tx=False, betrag_eth_live=0.0, ist_testlauf=None):
    for auftrag in auftraege_verlauf:
        if auftrag.get("aufgabe_id") == aufgabe_id:
            if auftrag.get("status") == "bezahlt":
                return f"FEHLER: Aufgabe '{aufgabe_id}' ist bereits erledigt"
            if auftrag.get("status") == "storniert":
                return f"FEHLER: Aufgabe '{aufgabe_id}' wurde storniert"
            test_flag = bool(auftrag.get("ist_testlauf", False)) if ist_testlauf is None else bool(ist_testlauf)
            ergebnis = beauftrage_agent(
                von_agent=auftrag["von"],
                an_agent=auftrag["an_agent"],
                betrag=float(auftrag["betrag"]),
                aufgabe_id=auftrag["aufgabe_id"],
                leistung=auftrag["leistung"],
                kunde_id=auftrag.get("kunde_id", "KUNDE-01"),
                live_tx=live_tx,
                betrag_eth_live=betrag_eth_live,
                ist_testlauf=test_flag,
            )
            if str(ergebnis).startswith("FEHLER"):
                auftrag["status"] = "fehlgeschlagen"
            else:
                auftrag["status"] = "bezahlt"
            speichere_auftraege()
            return ergebnis
    return f"FEHLER: Aufgabe '{aufgabe_id}' nicht gefunden"


def offene_auftraege_ausfuehren(kunde_id=None, live_tx=False, betrag_eth_live=0.0):
    offene_ids = [
        a.get("aufgabe_id") for a in auftraege_verlauf
        if a.get("status") == "offen"
        and (not kunde_id or a.get("kunde_id") == kunde_id)
    ]
    ergebnisse = []
    for aid in offene_ids:
        ergebnisse.append((aid, auftrag_ausfuehren(aid, live_tx=live_tx, betrag_eth_live=betrag_eth_live)))
    print(f"Pipeline-Lauf: {len(ergebnisse)} offene(r) Auftrag/Aufträge verarbeitet.")
    return ergebnisse


def auftrag_stornieren(aufgabe_id):
    return auftrag_status_setzen(aufgabe_id, "storniert")


def agent_limit_report():
    heutige = zahlungen_heute(nur_bezahlt=True)
    print("\n=== Agenten-Tageslimit heute ===")
    for agent_name in AGENTEN:
        limit = agent_tageslimit(agent_name)
        genutzt = sum(
            float(e.get("gesamtkosten", 0.0))
            for e in heutige if e.get("von") == agent_name
        )
        frei = max(0.0, round(limit - genutzt, 6))
        print(f"  - {agent_name}: genutzt {genutzt:.4f} / {limit:.4f} USDC | frei {frei:.4f} USDC")
    print("================================\n")


def agent_gebuehren_report(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    print("\n=== Agenten-Gebühren & Netto-Auszahlung ===")
    for agent_name in AGENTEN:
        treffer = [e for e in bezahlte if e.get("an_agent") == agent_name]
        netto = sum(float(e.get("auszahlung", 0.0)) for e in treffer)
        geb = sum(float(e.get("gebuehr", 0.0)) for e in treffer)
        print(f"  - {agent_name}: {len(treffer)} Buchung(en) | Netto erhalten {netto:.4f} | Gebühren {geb:.4f} USDC")
    print("============================================\n")


def storno_report():
    stornierte = [e for e in zahlungen_verlauf if e.get("status") == "storniert"]
    abgelehnte = [e for e in zahlungen_verlauf if e.get("status") == "abgelehnt"]
    print(f"\n=== Storno & Ablehnungen ({len(stornierte)} storniert | {len(abgelehnte)} abgelehnt) ===")
    for e in stornierte[-5:]:
        print(f"  - [STORNO] {e.get('id')} | {e.get('aufgabe_id')} | {e.get('grund')}")
    for e in abgelehnte[-5:]:
        print(f"  - [ABGELEHNT] {e.get('id')} | {e.get('aufgabe_id')} | {e.get('grund')}")
    print("=========================================================================\n")


def leistungs_report(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    titel_zusatz = " – nur Echtlauf" if nur_echtlauf else ""
    print(f"\n=== Leistungs-Report (bezahlt{titel_zusatz}) ===")
    for _, paket in PREISLISTE.items():
        titel = paket["titel"]
        treffer = [e for e in bezahlte if e.get("leistung") == titel]
        brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in treffer)
        print(f"  - {titel}: {len(treffer)}x bezahlt | Brutto: {brutto:.4f} USDC")
    print("==================================\n")


def zeitraum_report(von_datum, bis_datum, nur_echtlauf=False):
    bezahlte = zahlungen_zeitraum(von_datum, bis_datum, nur_bezahlt=True, nur_echtlauf=nur_echtlauf)
    brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in bezahlte)
    netto = sum(float(e.get("auszahlung", 0.0)) for e in bezahlte)
    gebuehr = sum(float(e.get("gebuehr", 0.0)) for e in bezahlte)
    zusatz = " [ECHT]" if nur_echtlauf else ""
    print(f"\n=== Zeitraum-Report ({von_datum} bis {bis_datum}{zusatz}) ===")
    print(f"Bezahlt: {len(bezahlte)} | Brutto: {brutto:.4f} USDC | Netto: {netto:.4f} USDC | Gebühren: {gebuehr:.4f} USDC")
    print("========================================================\n")


def preisliste_report():
    print("\n=== Preisliste & Standard-Tarife ===")
    for code, paket in PREISLISTE.items():
        basis = float(paket["preis"])
        print(f"  - {code} ({paket['titel']}): Basis {basis:.4f} USDC | Standard: {paket['standard_agent']}")
        for kid, kdaten in KUNDEN.items():
            effektiv = round(basis * float(kdaten.get("tarif_faktor", 1.0)), 6)
            print(f"      · {kid} ({kdaten['name']}): {effektiv:.4f} USDC")
    print("====================================\n")


def kunden_rechnung(kunde_id, nur_echtlauf=False):
    belege = [
        e for e in suche_zahlungen(kunde_id=kunde_id, status="bezahlt")
        if not nur_echtlauf or not e.get("ist_testlauf", False)
    ]
    brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in belege)
    gebuehr = sum(float(e.get("gebuehr", 0.0)) for e in belege)
    netto = sum(float(e.get("auszahlung", 0.0)) for e in belege)
    kname = KUNDEN.get(kunde_id, {}).get("name", "Mandant")
    print(
        f"Rechnungsstand {kunde_id} ({kname}): {len(belege)} Belege | "
        f"Brutto: {brutto:.4f} USDC | Netto: {netto:.4f} USDC | Gebühren: {gebuehr:.4f} USDC"
    )


def kunden_report(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    print("\n=== Kunden- & Mandantenreport ===")
    for kid, daten in KUNDEN.items():
        auftraege_kunde = [a for a in auftraege_verlauf if a.get("kunde_id", "KUNDE-01") == kid]
        zahlungen_kunde = [e for e in bezahlte if e.get("kunde_id", "KUNDE-01") == kid]
        brutto = sum(
            float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"])))
            for e in zahlungen_kunde
        )
        print(
            f"  - {kid} ({daten['name']}): {len(auftraege_kunde)} Aufträge | "
            f"{len(zahlungen_kunde)} bezahlt | Brutto: {brutto:.4f} USDC"
        )
    print("=================================\n")


def offene_auftraege_report():
    offene = [a for a in auftraege_verlauf if a.get("status") not in ("bezahlt", "storniert")]
    print(f"\n=== Offene / Nicht bezahlte Aufträge: {len(offene)} ===")
    for a in offene:
        print(
            f"  - {a.get('aufgabe_id')} | Status: {a.get('status')} | "
            f"{a.get('von')} -> {a.get('an_agent')} | {a.get('betrag')} USDC"
        )
    print("=============================================\n")


def agent_abrechnung(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    print("\n=== Agenten-Abrechnung (Saldo) ===")
    for agent_name in AGENTEN:
        einnahmen = sum(float(e.get("auszahlung", 0.0)) for e in bezahlte if e.get("an_agent") == agent_name)
        ausgaben = sum(float(e.get("gesamtkosten", 0.0)) for e in bezahlte if e.get("von") == agent_name)
        saldo = round(einnahmen - ausgaben, 6)
        print(
            f"  - {agent_name}: Einnahmen {einnahmen:.4f} | Ausgaben {ausgaben:.4f} | Saldo {saldo:+.4f} USDC"
        )
    print("==================================\n")


def agenten_report(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    print("\n=== Agenten-Leistungsreport ===")
    for agent_name, daten in AGENTEN.items():
        auftraege_count = sum(1 for e in bezahlte if e.get("an_agent") == agent_name)
        einnahmen = sum(float(e["auszahlung"]) for e in bezahlte if e.get("an_agent") == agent_name)
        ausgaben = sum(
            float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"])))
            for e in bezahlte if e.get("von") == agent_name
        )
        print(
            f"  - {agent_name} ({daten['rolle']}): {auftraege_count} Aufträge erledigt | "
            f"Einnahmen: {einnahmen:.4f} USDC | Ausgaben: {ausgaben:.4f} USDC"
        )
    print("===============================\n")


def gewinn_report(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in bezahlte)
    netto_ausgezahlt = sum(float(e["auszahlung"]) for e in bezahlte)
    gebuehren = sum(float(e["gebuehr"]) for e in bezahlte)

    pro_kunde = {}
    for e in bezahlte:
        kid = e.get("kunde_id", "KUNDE-01")
        pro_kunde[kid] = round(pro_kunde.get(kid, 0.0) + float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))), 6)

    print("\n=== AgentPay Gewinn- & Kundenreport ===")
    print(f"Brutto-Umsatz gesamt:     {brutto:.4f} USDC")
    print(f"Ausgezahlt an Agenten:    {netto_ausgezahlt:.4f} USDC")
    print(f"Gebühren-Marge (Plattform): {gebuehren:.4f} USDC")
    if pro_kunde:
        print("Brutto-Volumen je Kunde:")
        for kid, summe in pro_kunde.items():
            kname = KUNDEN.get(kid, {}).get("name", "Mandant")
            print(f"  - {kid} ({kname}): {summe:.4f} USDC")
    print("======================================\n")


def wochen_report(tage=7, nur_echtlauf=False):
    bezahlte_7d = zahlungen_letzte_tage(tage=tage, nur_bezahlt=True, nur_echtlauf=nur_echtlauf)
    brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in bezahlte_7d)
    gebuehren = sum(float(e["gebuehr"]) for e in bezahlte_7d)
    print(f"\n=== Wochenreport (letzte {tage} Tage) ===")
    print(f"Bezahlte Aufträge: {len(bezahlte_7d)} | Brutto: {brutto:.4f} USDC | Gebühren: {gebuehren:.4f} USDC")
    print("========================================\n")


def monats_report(monat=None, nur_echtlauf=False):
    ziel_monat = monat or aktueller_monat()
    bezahlte_monat = zahlungen_im_monat(monat=ziel_monat, nur_bezahlt=True, nur_echtlauf=nur_echtlauf)
    alle_monat = zahlungen_im_monat(monat=ziel_monat, nur_bezahlt=False, nur_echtlauf=nur_echtlauf)
    abgelehnt_monat = [e for e in alle_monat if e.get("status") == "abgelehnt"]
    brutto = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in bezahlte_monat)
    gebuehren = sum(float(e.get("gebuehr")) for e in bezahlte_monat)

    print(f"\n=== Monatsreport ({ziel_monat}) ===")
    print(f"Bezahlte Aufträge: {len(bezahlte_monat)} | Abgelehnte Versuche: {len(abgelehnt_monat)}")
    print(f"Brutto-Volumen:    {brutto:.4f} USDC")
    print(f"Gebühren-Einnahmen:  {gebuehren:.4f} USDC")
    print("===============================\n")


def auswertungs_dashboard(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    abgelehnte = [e for e in zahlungen_verlauf if e.get("status") == "abgelehnt"]
    stornierte = [e for e in zahlungen_verlauf if e.get("status") == "storniert"]
    modi = {}
    for e in bezahlte:
        m = e.get("modus", "SIMULATION")
        modi[m] = modi.get(m, 0) + 1

    gruende = {}
    for e in abgelehnte:
        g = e.get("grund") or "Unbekannt"
        gruende[g] = gruende.get(g, 0) + 1

    print("\n=== AgentPay System-Dashboard ===")
    print(
        f"Einträge gesamt: {len(zahlungen_verlauf)} | Bezahlte: {len(bezahlte)} | "
        f"Abgelehnte: {len(abgelehnte)} | Stornierte: {len(stornierte)}"
    )
    print(f"Modi (bezahlt):  {modi if modi else '{}'}")
    if gruende:
        print("Top Ablehnungsgründe:")
        for grund, anzahl in sorted(gruende.items(), key=lambda x: x[1], reverse=True):
            print(f"  - {grund}: {anzahl}x")
    print("=================================\n")


def umsatz_uebersicht(nur_echtlauf=False):
    bezahlte = bezahlte_zahlungen(nur_echtlauf=nur_echtlauf)
    abgelehnte_heute = [
        e for e in zahlungen_verlauf
        if str(e.get("zeitstempel", "")).startswith(heutiges_datum())
        and e.get("status") == "abgelehnt"
    ]
    brutto_gesamt = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in bezahlte)
    auszahlung_gesamt = sum(float(e["auszahlung"]) for e in bezahlte)
    gebuehren_gesamt = sum(float(e["gebuehr"]) for e in bezahlte)

    print("\n=== AgentPay Abrechnungsübersicht ===")
    print(f"Bezahlte Aufträge gesamt: {len(bezahlte)}")
    print(f"Abgelehnte Versuche heute: {len(abgelehnte_heute)}")
    print(f"Brutto-Volumen gesamt:    {brutto_gesamt:.4f} USDC")
    print(f"Netto-Auszahlungen:       {auszahlung_gesamt:.4f} USDC")
    print(f"Plattform-Gebühren (sum): {gebuehren_gesamt:.4f} USDC")

    pro_agent = {}
    for e in bezahlte:
        empf = e.get("an_agent", "Unbekannt")
        pro_agent[empf] = round(pro_agent.get(empf, 0.0) + float(e["auszahlung"]), 6)

    if pro_agent:
        print("Auszahlungen je Agent:")
        for agent_name, summe in pro_agent.items():
            rolle = AGENTEN.get(agent_name, {}).get("rolle", "Agent")
            print(f"  - {agent_name} ({rolle}): {summe:.4f} USDC")
    print("====================================\n")


def tagesabschluss(nur_echtlauf=False):
    heutige_bezahlt = zahlungen_heute(nur_bezahlt=True, nur_echtlauf=nur_echtlauf)
    heutige_abgelehnt = zahlungen_heute(nur_bezahlt=False, nur_echtlauf=nur_echtlauf)
    nur_abgelehnt = [e for e in heutige_abgelehnt if e.get("status") == "abgelehnt"]
    brutto_heute = sum(float(e.get("gesamtkosten", float(e["auszahlung"]) + float(e["gebuehr"]))) for e in heutige_bezahlt)
    gebuehr_heute = sum(float(e["gebuehr"]) for e in heutige_bezahlt)
    restbudget = max(0.0, round(TAGESLIMIT - brutto_heute, 6))
    export_pfad = exportiere_csv()
    auftraege_pfad = exportiere_auftraege_csv()
    beleg_pfade = [exportiere_kunden_belege(kid) for kid in KUNDEN]
    print(
        f"Tagesabschluss ({heutiges_datum()}): {len(heutige_bezahlt)} bezahlt, "
        f"{len(nur_abgelehnt)} abgelehnt | Brutto heute: {brutto_heute:.4f} USDC | "
        f"Gebühren heute: {gebuehr_heute:.4f} USDC | Restbudget: {restbudget:.4f} USDC | "
        f"CSV: {export_pfad}, {auftraege_pfad} | Belege: {len(beleg_pfade)}"
    )


def betriebs_report(nur_echtlauf=False):
    system_status()
    system_gesundheits_check()
    umsatz_uebersicht(nur_echtlauf=nur_echtlauf)
    agenten_report(nur_echtlauf=nur_echtlauf)
    agent_abrechnung(nur_echtlauf=nur_echtlauf)
    agent_gebuehren_report(nur_echtlauf=nur_echtlauf)
    agent_limit_report()
    kunden_report(nur_echtlauf=nur_echtlauf)
    kunden_detail_report()
    kunden_limit_report()
    for kid in KUNDEN:
        kunden_rechnung(kid, nur_echtlauf=nur_echtlauf)
    preisliste_report()
    leistungs_report(nur_echtlauf=nur_echtlauf)
    gewinn_report(nur_echtlauf=nur_echtlauf)
    wochen_report(nur_echtlauf=nur_echtlauf)
    monats_report(nur_echtlauf=nur_echtlauf)
    auftraege_status_report()
    offene_auftraege_report()
    storno_report()
    letzte_auftraege_report()
    letzte_zahlungen_report()
    auswertungs_dashboard(nur_echtlauf=nur_echtlauf)
    export_uebersicht()
    letztes_paket_report()
    tagesabschluss(nur_echtlauf=nur_echtlauf)


def run_tests(live_test=False, betrag_eth_live=0.0):
    print("Starte geschäftsnahen Agenten-Workflow...")
    time.sleep(0.5)

    check = dry_run_tx(AGENTEN["Agent B"]["adresse"], betrag_eth_live)
    print(
        f"Dry-Run Base Sepolia: Guthaben ausreichend = {check['guthaben_ausreichend']} "
        f"(geschätzte Kosten: {check['geschaetzte_kosten_eth']:.8f} ETH)"
    )

    auftrag_anlegen("TASK-2101", "MARKTDATEN_ANALYSE", von_agent="Agent A", kunde_id="KUNDE-01", ist_testlauf=True)
    auftrag_anlegen("TASK-2102", "QUALITAETS_CHECK", von_agent="Agent B", kunde_id="KUNDE-02", ist_testlauf=True)
    auftrag_anlegen("TASK-2103", "SONDER_AUSWERTUNG", von_agent="Agent A", kunde_id="KUNDE-01", ist_testlauf=True)
    print("Storno-Test Auftrag:", auftrag_stornieren("TASK-2103"))
    print("Pipeline 1:", auftrag_ausfuehren("TASK-2101", live_tx=live_test, betrag_eth_live=betrag_eth_live))
    print("Pipeline 2:", auftrag_ausfuehren("TASK-2102"))
    if zahlungen_verlauf:
        letzte_id = zahlungen_verlauf[-1].get("id")
        if letzte_id and zahlungen_verlauf[-1].get("status") == "bezahlt":
            print("Storno-Test Zahlung:", zahlung_stornieren(letzte_id, "Test-Storno"))
    print("Pipeline 3 (storniert):", auftrag_ausfuehren("TASK-2103"))
    print("Doppel-Test (gleiche Aufgabe):", beauftrage_agent("Agent A", "Agent B", TEST_BETRAG, "TASK-101", "Marktdaten-Analyse", ist_testlauf=True))
    print("Regel-Test (Selbstzahlung):", beauftrage_agent("Agent A", "Agent A", TEST_BETRAG, "TASK-103", "Selbsttest", ist_testlauf=True))
    print("Regel-Test (Einzel-Limit):", beauftrage_agent("Agent A", "Agent B", MAX_EINZELZAHLUNG + 1.0, "TASK-104", "Großauftrag", ist_testlauf=True))
    print("Fehler-Test (ungültige Adresse):", verarbeite_agent_zahlung("0x123", TEST_BETRAG, ist_testlauf=True))
    print("Fehler-Test (Betrag 0):", verarbeite_agent_zahlung(AGENTEN["Agent B"]["adresse"], 0, ist_testlauf=True))
    print("Fehler-Test (zu hoch):", verarbeite_agent_zahlung(AGENTEN["Agent B"]["adresse"], 5.0, ist_testlauf=True))

    paket_pfad = exportiere_paket()
    print("Export-Paket erstellt:", paket_pfad)

    betriebs_report()

    heutige = zahlungen_heute(nur_bezahlt=True)
    gesamt_auszahlung_heute = sum(float(eintrag["auszahlung"]) for eintrag in heutige)
    gesamt_gebuehr_heute = sum(float(eintrag["gebuehr"]) for eintrag in heutige)
    restbudget = max(0.0, round(TAGESLIMIT - (gesamt_auszahlung_heute + gesamt_gebuehr_heute), 6))
    print(f"Restbudget heute: {restbudget:.4f} USDC")

    if pruefe_tageslimit(TEST_BETRAG):
        print(f"Weitere {TEST_BETRAG} USDC Zahlung möglich: JA")
    else:
        print(f"Weitere {TEST_BETRAG} USDC Zahlung möglich: NEIN")

    moegliche_zahlungen = int(restbudget // TEST_BETRAG) if TEST_BETRAG > 0 else 0
    print(f"Noch mögliche {TEST_BETRAG}-USDC-Zahlungen heute: {moegliche_zahlungen}")


def parse_cli_args(argv):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--kurz", action="store_true")
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--alle-offenen", action="store_true")
    parser.add_argument("--nur-echtlauf", action="store_true")
    parser.add_argument("--kunden-limits", action="store_true")
    parser.add_argument("--kunden-details", action="store_true")
    parser.add_argument("--auftraege-status", action="store_true")
    parser.add_argument("--gesundheit", action="store_true")
    parser.add_argument("--tx-check", metavar="TX_HASH")
    parser.add_argument("--live-tx", action="store_true")
    parser.add_argument("--eth", type=float, default=0.0)
    parser.add_argument("--auftrag", nargs=2, metavar=("AUFGABE_ID", "LEISTUNGS_CODE"))
    parser.add_argument("--kunde", default="KUNDE-01")
    parser.add_argument("--kunde-neu", nargs=2, metavar=("KUNDE_ID", "NAME"))
    parser.add_argument("--tarif", nargs=2, metavar=("KUNDE_ID", "FAKTOR"))
    parser.add_argument("--leistung-neu", nargs="+", metavar=("CODE", "PREIS"))
    parser.add_argument("--von", default="Agent A")
    parser.add_argument("--an", default=None)
    parser.add_argument("--ausfuehren", metavar="AUFGABE_ID")
    parser.add_argument("--storno", metavar="AUFGABE_ID")
    parser.add_argument("--auftrag-status", nargs=2, metavar=("AUFGABE_ID", "STATUS"))
    parser.add_argument("--beleg", metavar="KUNDE_ID")
    parser.add_argument("--beleg-id", metavar="ID_ODER_BELEG")
    parser.add_argument("--von-datum", metavar="YYYY-MM-DD")
    parser.add_argument("--bis-datum", metavar="YYYY-MM-DD")
    parser.add_argument("--suche-zahlung", action="store_true")
    parser.add_argument("--suche-auftrag", action="store_true")
    parser.add_argument("--status", default=None)
    parser.add_argument("--agent", default=None)
    args, _ = parser.parse_known_args(argv)
    return args


if __name__ == "__main__":
    cli_args = parse_cli_args(sys.argv[1:])
    if cli_args.kunde_neu:
        print(kunde_anlegen(cli_args.kunde_neu[0], cli_args.kunde_neu[1]))
    if cli_args.tarif:
        print(kunde_tarif_setzen(cli_args.tarif[0], float(cli_args.tarif[1])))
    if cli_args.leistung_neu:
        print(leistung_anlegen_cli(cli_args.leistung_neu))
    if cli_args.auftrag:
        print(auftrag_anlegen(cli_args.auftrag[0], cli_args.auftrag[1], von_agent=cli_args.von, an_agent=cli_args.an, kunde_id=cli_args.kunde))
    if cli_args.auftrag_status:
        print(auftrag_status_setzen(cli_args.auftrag_status[0], cli_args.auftrag_status[1]))
    if cli_args.storno:
        print(auftrag_stornieren(cli_args.storno))
    if cli_args.ausfuehren:
        print(auftrag_ausfuehren(cli_args.ausfuehren, live_tx=cli_args.live_tx, betrag_eth_live=cli_args.eth))
    if cli_args.alle_offenen:
        offene_auftraege_ausfuehren(live_tx=cli_args.live_tx, betrag_eth_live=cli_args.eth)
    if cli_args.beleg:
        print("Beleg exportiert:", exportiere_kunden_belege(cli_args.beleg))
    if cli_args.beleg_id:
        beleg_details(cli_args.beleg_id)
    if cli_args.von_datum and cli_args.bis_datum:
        zeitraum_report(cli_args.von_datum, cli_args.bis_datum, nur_echtlauf=cli_args.nur_echtlauf)
    if cli_args.suche_zahlung:
        zahlungen_suchen_report(kunde_id=cli_args.kunde if cli_args.kunde != "KUNDE-01" or cli_args.status or cli_args.agent else None, status=cli_args.status, agent=cli_args.agent)
    if cli_args.suche_auftrag:
        auftraege_suchen_report(kunde_id=cli_args.kunde if cli_args.kunde != "KUNDE-01" or cli_args.status or cli_args.agent else None, status=cli_args.status, agent=cli_args.agent)
    if cli_args.kunden_limits:
        kunden_limit_report()
    if cli_args.kunden_details:
        kunden_detail_report()
    if cli_args.auftraege_status:
        auftraege_status_report()
    if cli_args.gesundheit:
        system_gesundheits_check()
    if cli_args.tx_check:
        tx_receipt_check(cli_args.tx_check)
    if cli_args.export:
        print("Export-Paket erstellt:", exportiere_paket())
    if cli_args.kurz:
        kurz_status()

    if cli_args.test or RUN_TESTS_DEFAULT:
        run_tests(live_test=cli_args.live_tx, betrag_eth_live=cli_args.eth)
    elif not any([
        cli_args.kurz,
        cli_args.kunde_neu,
        cli_args.tarif,
        cli_args.leistung_neu,
        cli_args.auftrag,
        cli_args.auftrag_status,
        cli_args.ausfuehren,
        cli_args.alle_offenen,
        cli_args.storno,
        cli_args.beleg,
        cli_args.beleg_id,
        cli_args.von_datum and cli_args.bis_datum,
        cli_args.suche_zahlung,
        cli_args.suche_auftrag,
        cli_args.kunden_limits,
        cli_args.kunden_details,
        cli_args.auftraege_status,
        cli_args.gesundheit,
        cli_args.tx_check,
        cli_args.export,
    ]):
        betriebs_report(nur_echtlauf=cli_args.nur_echtlauf)