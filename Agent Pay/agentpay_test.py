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
TAGESLIMIT = float(os.getenv("TAGESLIMIT", "1.0"))
GEBUEHR_PROZENT = float(os.getenv("GEBUEHR_PROZENT", "1.0"))

w3 = Web3(Web3.HTTPProvider(RPC_URL))
print("Verbunden mit Base Sepolia:", w3.is_connected())
if w3.is_connected():
    print("Aktueller Block:", w3.eth.block_number)
print("--- AgentPay Test-Netzwerk gestartet ---")
print(f"RPC-Endpoint geladen: {RPC_URL}")
print(f"Wallet-Adresse geladen: {WALLET_ADDRESS}")

if not RPC_URL or not WALLET_ADDRESS or "hier_eure" in WALLET_ADDRESS:
    raise ValueError("Bitte RPC_URL und eine gültige WALLET_ADDRESS in der .env eintragen.")

print("Agent A: Benötigt Datenanalyse von Agent B...")
time.sleep(1)
print("Agent B: Daten analysiert. Fordere 0.05 USDC via AgentPay an...")
time.sleep(1)
print("[AgentPay Smart Contract]: Zahlung von Agent A an Agent B wird verifiziert...")
print(f"[AgentPay Smart Contract]: Transaktion erfolgreich! Gebühr ({GEBUEHR_PROZENT}%) automatisch einbehalten.")
print("--- Test erfolgreich abgeschlossen! Das System läuft. ---")

checksum_address = Web3.to_checksum_address(WALLET_ADDRESS)
balance_wei = w3.eth.get_balance(checksum_address)
balance_eth = w3.from_wei(balance_wei, "ether")
print(f"Kontostand ({checksum_address}): {balance_eth} ETH")

chain_id = w3.eth.chain_id
print("Netzwerk Chain-ID:", chain_id)

gas_gwei = w3.from_wei(w3.eth.gas_price, "gwei")
print(f"Aktueller Gaspreis: {gas_gwei:.4f} Gwei")

empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"
log_datei = "zahlungen_log.json"

if os.path.exists(log_datei):
    with open(log_datei, "r", encoding="utf-8") as datei:
        zahlungen_verlauf = json.load(datei)
else:
    zahlungen_verlauf = []

zahlungs_zaehler = len(zahlungen_verlauf)


def heutiges_datum():
    return datetime.now().strftime("%Y-%m-%d")


def zahlungen_heute():
    heute = heutiges_datum()
    return [
        eintrag for eintrag in zahlungen_verlauf
        if str(eintrag.get("zeitstempel", "")).startswith(heute)
    ]


def berechne_zahlung(betrag, gebuehr_prozent=GEBUEHR_PROZENT):
    gebuehr = round(betrag * (gebuehr_prozent / 100), 6)
    empfaenger_betrag = round(betrag - gebuehr, 6)
    return empfaenger_betrag, gebuehr


def pruefe_tageslimit(betrag, limit=TAGESLIMIT):
    heutige = zahlungen_heute()
    gesamt_heute = sum(eintrag.get("gesamtkosten", eintrag["auszahlung"] + eintrag["gebuehr"]) for eintrag in heutige)
    return round(gesamt_heute + betrag, 6) <= round(limit, 6)


def status_bericht():
    heutige = zahlungen_heute()
    auszahlung_heute = sum(eintrag["auszahlung"] for eintrag in heutige)
    gebuehr_heute = sum(eintrag["gebuehr"] for eintrag in heutige)
    rest = max(0.0, round(TAGESLIMIT - (auszahlung_heute + gebuehr_heute), 6))
    moeglich = int(rest // 0.05)
    print(f"--- Status ({heutiges_datum()}): {len(heutige)} Zahlungen heute | Rest: {rest:.4f} USDC | Noch {moeglich}x 0.05 USDC möglich ---")


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=GEBUEHR_PROZENT):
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

    eintrag = {
        "id": zahlungs_id,
        "zeitstempel": datetime.now().isoformat(timespec="seconds"),
        "an": ziel,
        "auszahlung": auszahlung,
        "gebuehr": gebuehr,
        "gesamtkosten": gesamtkosten,
    }

    zahlungen_verlauf.append(eintrag)
    with open(log_datei, "w", encoding="utf-8") as datei:
        json.dump(zahlungen_verlauf, datei, indent=2)

    meldung = f"[{zahlungs_id}] OK -> An {ziel}: {auszahlung:.4f} USDC (Gebühr: {gebuehr:.4f} USDC)"
    status_bericht()
    return meldung


print("Test 1:", verarbeite_agent_zahlung(empfaenger, 0.05))
print("Test 2:", verarbeite_agent_zahlung("0x123", 0.05))
print("Test 3:", verarbeite_agent_zahlung(empfaenger, 0))
print("Test 4 (zu hoch):", verarbeite_agent_zahlung(empfaenger, 5.0))
print("Gespeicherte Zahlungen gesamt:", len(zahlungen_verlauf))

heutige_zahlungen = zahlungen_heute()
gesamt_auszahlung_heute = sum(eintrag["auszahlung"] for eintrag in heutige_zahlungen)
gesamt_gebuehr_heute = sum(eintrag["gebuehr"] for eintrag in heutige_zahlungen)
print(f"Summe Auszahlungen heute: {gesamt_auszahlung_heute:.4f} USDC | Summe Gebühren heute: {gesamt_gebuehr_heute:.4f} USDC")
if zahlungen_verlauf:
    print("Letzte Zahlungs-ID:", zahlungen_verlauf[-1]["id"])
restbudget = max(0.0, round(TAGESLIMIT - (gesamt_auszahlung_heute + gesamt_gebuehr_heute), 6))
print(f"Restbudget heute: {restbudget:.4f} USDC")

if pruefe_tageslimit(0.05):
    print("Weitere 0.05 USDC Zahlung möglich: JA")
else:
    print("Weitere 0.05 USDC Zahlung möglich: NEIN")

moegliche_zahlungen = int(restbudget // 0.05)
print(f"Noch mögliche 0.05-USDC-Zahlungen heute: {moegliche_zahlungen}")
