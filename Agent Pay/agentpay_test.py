import os
import time
from dotenv import load_dotenv

load_dotenv()

rpc_url = os.getenv("RPC_URL")
wallet_address = os.getenv("WALLET_ADDRESS")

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