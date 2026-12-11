import json
import os
import time
from datetime import datetime
from web3 import Web3

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

RPC_URL = os.getenv("RPC_URL", "https://sepolia.base.org")
WALLET_ADDRESS = os.getenv("WALLET_ADDRESS", "")
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "")
TAGESLIMIT = float(os.getenv("TAGESLIMIT", "1.0"))
GEBUEHR_PROZENT = float(os.getenv("GEBUEHR_PROZENT", "1.0"))
TEST_BETRAG = float(os.getenv("TEST_BETRAG", "0.05"))
LIVE_MODE = os.getenv("LIVE_MODE", "false").strip().lower() in ("1", "true", "yes", "ja")

w3 = Web3(Web3.HTTPProvider(RPC_URL))
print("Verbunden mit Base Sepolia:", w3.is_connected())
if w3.is_connected():
    print("Aktueller Block:", w3.eth.block_number)
print("--- AgentPay Geschäfts- & Test-Netzwerk gestartet ---")
print(f"RPC-Endpoint geladen: {RPC_URL}")
print(f"Wallet-Adresse geladen: {WALLET_ADDRESS}")
print(f"Modus: {'LIVE (Base Sepolia)' if LIVE_MODE else 'SIMULATION'}")

if not RPC_URL or not WALLET_ADDRESS or "hier_eure" in WALLET_ADDRESS:
    raise ValueError("Bitte RPC_URL und eine gültige WALLET_ADDRESS in der .env eintragen.")

checksum_address = Web3.to_checksum_address(WALLET_ADDRESS)
balance_wei = w3.eth.get_balance(checksum_address)
balance_eth = w3.from_wei(balance_wei, "ether")
print(f"Kontostand ({checksum_address}): {balance_eth} ETH")

chain_id = w3.eth.chain_id
print("Netzwerk Chain-ID:", chain_id)

gas_gwei = w3.from_wei(w3.eth.gas_price, "gwei")
print(f"Aktueller Gaspreis: {gas_gwei:.4f} Gwei")

# Feste Agenten-Profile für den Geschäftsablauf
AGENTEN = {
    "Agent A": {
        "rolle": "Auftraggeber / Koordinator",
        "adresse": checksum_address,
    },
    "Agent B": {
        "rolle": "Datenanalyse",
        "adresse": "0x7E919307b19b58058f5b77904fcB85e9709f904f",
    },
    "Agent C": {
        "rolle": "Qualitätscheck & Report",
        "adresse": "0x7E919307b19b58058f5b77904fcB85e9709f904f",
    },
}

log_datei = "zahlungen_log.json"

if os.path.exists(log_datei):
    with open(log_datei, "r", encoding="utf-8") as datei:
        zahlungen_verlauf = json.load(datei)
else:
    zahlungen_verlauf = []

zahlungs_zaehler = len(zahlungen_verlauf)


def speichere_log():
    with open(log_datei, "w", encoding="utf-8") as datei:
        json.dump(zahlungen_verlauf, datei, indent=2, ensure_ascii=False)


def reset_log():
    global zahlungen_verlauf, zahlungs_zaehler
    zahlungen_verlauf = []
    zahlungs_zaehler = 0
    speichere_log()
    print("Zahlungslog wurde zurückgesetzt.")


def heutiges_datum():
    return datetime.now().strftime("%Y-%m-%d")


def zahlungen_heute():
    heute = heutiges_datum()
    return [
        eintrag for eintrag in zahlungen_verlauf
        if str(eintrag.get("zeitstempel", "")).startswith(heute)
        and eintrag.get("status", "bezahlt") == "bezahlt"
    ]


def berechne_zahlung(betrag, gebuehr_prozent=GEBUEHR_PROZENT):
    gebuehr = round(betrag * (gebuehr_prozent / 100), 6)
    empfaenger_betrag = round(betrag - gebuehr, 6)
    return empfaenger_betrag, gebuehr


def pruefe_tageslimit(betrag, limit=TAGESLIMIT):
    heutige = zahlungen_heute()
    gesamt_heute = sum(
        eintrag.get("gesamtkosten", eintrag["auszahlung"] + eintrag["gebuehr"])
        for eintrag in heutige
    )
    return round(gesamt_heute + betrag, 6) <= round(limit, 6)


def status_bericht(schritt_betrag=TEST_BETRAG):
    heutige = zahlungen_heute()
    auszahlung_heute = sum(eintrag["auszahlung"] for eintrag in heutige)
    gebuehr_heute = sum(eintrag["gebuehr"] for eintrag in heutige)
    rest = max(0.0, round(TAGESLIMIT - (auszahlung_heute + gebuehr_heute), 6))
    moeglich = int(rest // schritt_betrag) if schritt_betrag > 0 else 0
    print(
        f"--- Status ({heutiges_datum()}): {len(heutige)} bezahlte Aufträge heute | "
        f"Rest: {rest:.4f} USDC | Noch {moeglich}x {schritt_betrag:.2f} USDC möglich ---"
    )


def sende_base_sepolia_tx(ziel_adresse, betrag_eth):
    if not LIVE_MODE:
        return "SIMULATION (LIVE_MODE ist deaktiviert)"
    if not PRIVATE_KEY:
        raise ValueError("PRIVATE_KEY fehlt in der .env für LIVE_MODE=true.")
    if not w3.is_connected():
        raise ConnectionError("Keine Verbindung zu Base Sepolia.")

    sender = Web3.to_checksum_address(WALLET_ADDRESS)
    ziel = Web3.to_checksum_address(ziel_adresse)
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
    tx_hash = w3.eth.send_raw_transaction(signed_tx.raw_transaction)
    return w3.to_hex(tx_hash)


def verarbeite_agent_zahlung(
    empfaenger_adresse,
    betrag,
    gebuehr_prozent=GEBUEHR_PROZENT,
    von_agent="Agent A",
    an_agent="Agent B",
    aufgabe_id="TASK-001",
    leistung="Datenanalyse",
    live_tx=False,
):
    global zahlungs_zaehler

    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"

    if betrag <= 0:
        return "FEHLER: Betrag muss größer als 0 sein"

    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    gesamtkosten = round(auszahlung + gebuehr, 6)

    if not pruefe_tageslimit(gesamtkosten):
        return "FEHLER: Tageslimit überschritten"

    zahlungs_zaehler += 1
    zahlungs_id = f"PAY-{zahlungs_zaehler:03d}"
    ziel = Web3.to_checksum_address(empfaenger_adresse.strip())

    tx_status = "SIMULATION"
    if live_tx and LIVE_MODE:
        tx_status = sende_base_sepolia_tx(ziel, 0.0)

    eintrag = {
        "id": zahlungs_id,
        "zeitstempel": datetime.now().isoformat(timespec="seconds"),
        "aufgabe_id": aufgabe_id,
        "leistung": leistung,
        "status": "bezahlt",
        "von": von_agent,
        "an_agent": an_agent,
        "an": ziel,
        "auszahlung": auszahlung,
        "gebuehr": gebuehr,
        "gesamtkosten": gesamtkosten,
        "modus": tx_status,
    }

    zahlungen_verlauf.append(eintrag)
    speichere_log()

    meldung = (
        f"[{zahlungs_id} | {aufgabe_id}] {von_agent} -> {an_agent} ({leistung}): "
        f"{auszahlung:.4f} USDC netto (Gebühr: {gebuehr:.4f} USDC) [{tx_status}]"
    )
    status_bericht()
    return meldung


def beauftrage_agent(von_agent, an_agent, betrag, aufgabe_id, leistung):
    if an_agent not in AGENTEN:
        return f"FEHLER: Unbekannter Agent '{an_agent}'"
    ziel_adresse = AGENTEN[an_agent]["adresse"]
    return verarbeite_agent_zahlung(
        empfaenger_adresse=ziel_adresse,
        betrag=betrag,
        gebuehr_prozent=GEBUEHR_PROZENT,
        von_agent=von_agent,
        an_agent=an_agent,
        aufgabe_id=aufgabe_id,
        leistung=leistung,
    )


def umsatz_uebersicht():
    bezahlte = [e for e in zahlungen_verlauf if e.get("status", "bezahlt") == "bezahlt"]
    brutto_gesamt = sum(e.get("gesamtkosten", e["auszahlung"] + e["gebuehr"]) for e in bezahlte)
    auszahlung_gesamt = sum(e["auszahlung"] for e in bezahlte)
    gebuehren_gesamt = sum(e["gebuehr"] for e in bezahlte)

    print("\n=== AgentPay Abrechnungsübersicht ===")
    print(f"Bezahlte Aufträge gesamt: {len(bezahlte)}")
    print(f"Brutto-Volumen gesamt:    {brutto_gesamt:.4f} USDC")
    print(f"Netto-Auszahlungen:       {auszahlung_gesamt:.4f} USDC")
    print(f"Plattform-Gebühren (sum): {gebuehren_gesamt:.4f} USDC")

    pro_agent = {}
    for e in bezahlte:
        empf = e.get("an_agent", "Unbekannt")
        pro_agent[empf] = round(pro_agent.get(empf, 0.0) + e["auszahlung"], 6)

    if pro_agent:
        print("Auszahlungen je Agent:")
        for agent_name, summe in pro_agent.items():
            rolle = AGENTEN.get(agent_name, {}).get("rolle", "Agent")
            print(f"  - {agent_name} ({rolle}): {summe:.4f} USDC")
    print("====================================\n")


def run_tests():
    print("Starte geschäftsnahen Agenten-Workflow...")
    time.sleep(0.5)

    print("Schritt 1:", beauftrage_agent("Agent A", "Agent B", TEST_BETRAG, "TASK-101", "Marktdaten-Analyse"))
    print("Schritt 2:", beauftrage_agent("Agent B", "Agent C", TEST_BETRAG, "TASK-102", "Qualitätscheck & Zusammenfassung"))
    print("Fehler-Test (ungültige Adresse):", verarbeite_agent_zahlung("0x123", TEST_BETRAG))
    print("Fehler-Test (Betrag 0):", verarbeite_agent_zahlung(AGENTEN["Agent B"]["adresse"], 0))
    print("Fehler-Test (zu hoch):", verarbeite_agent_zahlung(AGENTEN["Agent B"]["adresse"], 5.0))

    umsatz_uebersicht()

    heutige = zahlungen_heute()
    gesamt_auszahlung_heute = sum(eintrag["auszahlung"] for eintrag in heutige)
    gesamt_gebuehr_heute = sum(eintrag["gebuehr"] for eintrag in heutige)
    restbudget = max(0.0, round(TAGESLIMIT - (gesamt_auszahlung_heute + gesamt_gebuehr_heute), 6))
    print(f"Restbudget heute: {restbudget:.4f} USDC")

    if pruefe_tageslimit(TEST_BETRAG):
        print(f"Weitere {TEST_BETRAG} USDC Zahlung möglich: JA")
    else:
        print(f"Weitere {TEST_BETRAG} USDC Zahlung möglich: NEIN")

    moegliche_zahlungen = int(restbudget // TEST_BETRAG) if TEST_BETRAG > 0 else 0
    print(f"Noch mögliche {TEST_BETRAG}-USDC-Zahlungen heute: {moegliche_zahlungen}")


if __name__ == "__main__":
    run_tests()