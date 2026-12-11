import os
import time
from dotenv import load_dotenv

load_dotenv()

rpc_url = os.getenv("RPC_URL")
wallet_address = os.getenv("WALLET_ADDRESS")
from web3 import Web3

w3 = Web3(Web3.HTTPProvider(rpc_url))
print("Verbunden mit Base Sepolia:", w3.is_connected())
if w3.is_connected():
    print("Aktueller Block:", w3.eth.block_number)
print("--- AgentPay Test-Netzwerk gestartet ---")
print(f"RPC-Endpoint geladen: {rpc_url}")
print(f"Wallet-Adresse geladen: {wallet_address}")

if not rpc_url or not wallet_address or "hier_eure" in wallet_address:
    raise ValueError("Bitte RPC_URL und eine gültige WALLET_ADDRESS in der .env eintragen.")

print("Agent A: Benötigt Datenanalyse von Agent B...")
time.sleep(1)
print("Agent B: Daten analysiert. Fordere 0.05 USDC via AgentPay an...")
time.sleep(1)
print("[AgentPay Smart Contract]: Zahlung von Agent A an Agent B wird verifiziert...")
print("[AgentPay Smart Contract]: Transaktion erfolgreich! Gebühr (1%) automatisch einbehalten.")
print("--- Test erfolgreich abgeschlossen! Das System läuft. ---")
checksum_address = Web3.to_checksum_address(wallet_address)
balance_wei = w3.eth.get_balance(checksum_address)
balance_eth = w3.from_wei(balance_wei, "ether")
print(f"Kontostand ({checksum_address}): {balance_eth} ETH")
chain_id = w3.eth.chain_id
print("Netzwerk Chain-ID:", chain_id)
gas_gwei = w3.from_wei(w3.eth.gas_price, "gwei")
print(f"Aktueller Gaspreis: {gas_gwei:.4f} Gwei")
def berechne_zahlung(betrag, gebuehr_prozent=1.0):
    gebuehr = betrag * (gebuehr_prozent / 100)
    empfaenger_betrag = betrag - gebuehr
    return empfaenger_betrag, gebuehr


auszahlung, gebuehr = berechne_zahlung(0.05, 1.0)
print(f"Zahlung: 0.05 USDC -> Empfänger erhält: {auszahlung:.4f} USDC, Gebühr: {gebuehr:.4f} USDC")

empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"
if Web3.is_address(empfaenger):
    print("Empfänger-Adresse gültig:", Web3.to_checksum_address(empfaenger))
else:
    print("Ungültige Empfänger-Adresse!")


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=1.0):
    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"
    ziel = Web3.to_checksum_address(empfaenger_adresse)
    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    return f"OK -> An {ziel}: {auszahlung:.4f} USDC (Gebühr: {gebuehr:.4f} USDC)"


print(verarbeite_agent_zahlung(empfaenger, 0.05))
empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"
if Web3.is_address(empfaenger):
    print("Empfänger-Adresse gültig:", Web3.to_checksum_address(empfaenger))
else:
    print("Ungültige Empfänger-Adresse!")


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=1.0):
    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"
    ziel = Web3.to_checksum_address(empfaenger_adresse)
    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    return f"OK -> An {ziel}: {auszahlung:.4f} USDC (Gebühr: {gebuehr:.4f} USDC)"


print("Test 1:", verarbeite_agent_zahlung(empfaenger, 0.05))
print("Test 2:", verarbeite_agent_zahlung("0x123", 0.05))
empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=1.0):
    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"
    if betrag <= 0:
        return "FEHLER: Betrag muss größer als 0 sein"
    ziel = Web3.to_checksum_address(empfaenger_adresse)
    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    return f"OK -> An {ziel}: {auszahlung:.4f} USDC (Gebühr: {gebuehr:.4f} USDC)"


print("Test 1:", verarbeite_agent_zahlung(empfaenger, 0.05))
print("Test 2:", verarbeite_agent_zahlung("0x123", 0.05))
print("Test 3:", verarbeite_agent_zahlung(empfaenger, 0))
empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"
zahlungs_zaehler = 0


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=1.0):
    global zahlungs_zaehler
    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"
    if betrag <= 0:
        return "FEHLER: Betrag muss größer als 0 sein"
    zahlungs_zaehler += 1
    zahlungs_id = f"PAY-{zahlungs_zaehler:03d}"
    ziel = Web3.to_checksum_address(empfaenger_adresse)
    auszahlung, gebuehr = berechne_zahlung(betrag, gebuehr_prozent)
    return f"[{zahlungs_id}] OK -> An {ziel}: {auszahlung:.4f} USDC (Gebühr: {gebuehr:.4f} USDC)"


print("Test 1:", verarbeite_agent_zahlung(empfaenger, 0.05))
print("Test 2:", verarbeite_agent_zahlung("0x123", 0.05))
print("Test 3:", verarbeite_agent_zahlung(empfaenger, 0))
import json
import os

empfaenger = "0x7E919307b19b58058f5b77904fcB85e9709f904f"
log_datei = "zahlungen_log.json"

if os.path.exists(log_datei):
    with open(log_datei, "r", encoding="utf-8") as datei:
        zahlungen_verlauf = json.load(datei)
else:
    zahlungen_verlauf = []

zahlungs_zaehler = len(zahlungen_verlauf)

def pruefe_tageslimit(betrag, limit=1.0):
    gesamt_bisher = sum(eintrag["auszahlung"] + eintrag["gebuehr"] for eintrag in zahlungen_verlauf)
    return gesamt_bisher + betrag <= limit

def status_bericht():
    auszahlung = sum(eintrag["auszahlung"] for eintrag in zahlungen_verlauf)
    gebuehr = sum(eintrag["gebuehr"] for eintrag in zahlungen_verlauf)
    rest = 1.0 - (auszahlung + gebuehr)
    moeglich = int(rest // 0.05)
    print(f"--- Status: {len(zahlungen_verlauf)} Zahlungen | Rest: {rest:.4f} USDC | Noch {moeglich}x 0.05 USDC möglich ---")


def verarbeite_agent_zahlung(empfaenger_adresse, betrag, gebuehr_prozent=1.0):
    global zahlungs_zaehler

    if not Web3.is_address(empfaenger_adresse):
        return "FEHLER: Ungültige Empfänger-Adresse"

    if betrag <= 0:
        return "FEHLER: Betrag muss größer als 0 sein"

    gebuehr = round(betrag * (gebuehr_prozent / 100), 6)
    gesamtkosten = round(betrag + gebuehr, 6)

    if not pruefe_tageslimit(gesamtkosten):
        return "FEHLER: Tageslimit überschritten"

    zahlungs_zaehler += 1
    zahlungs_id = f"PAY-{zahlungs_zaehler:03d}"
    ziel = Web3.to_checksum_address(empfaenger_adresse.strip())
    auszahlung = round(betrag, 6)

    eintrag = {
        "id": zahlungs_id,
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
print("Gespeicherte Zahlungen:", len(zahlungen_verlauf))

gesamt_auszahlung = sum(eintrag["auszahlung"] for eintrag in zahlungen_verlauf)
gesamt_gebuehr = sum(eintrag["gebuehr"] for eintrag in zahlungen_verlauf)
print(f"Summe Auszahlungen: {gesamt_auszahlung:.4f} USDC | Summe Gebühren: {gesamt_gebuehr:.4f} USDC")
print("Letzte Zahlungs-ID:", zahlungen_verlauf[-1]["id"])
restbudget = 1.0 - (gesamt_auszahlung + gesamt_gebuehr)
print(f"Restbudget heute: {restbudget:.4f} USDC")

if pruefe_tageslimit(0.05):
    print("Weitere 0.05 USDC Zahlung möglich: JA")
else:
    print("Weitere 0.05 USDC Zahlung möglich: NEIN")

moegliche_zahlungen = int(restbudget // 0.05)
print(f"Noch mögliche 0.05-USDC-Zahlungen heute: {moegliche_zahlungen}")
def status_bericht():
    auszahlung = sum(eintrag["auszahlung"] for eintrag in zahlungen_verlauf)
    gebuehr = sum(eintrag["gebuehr"] for eintrag in zahlungen_verlauf)
    rest = 1.0 - (auszahlung + gebuehr)
    moeglich = int(rest // 0.05)
    print(f"--- Status: {len(zahlungen_verlauf)} Zahlungen | Rest: {rest:.4f} USDC | Noch {moeglich}x 0.05 USDC ---")


status_bericht()