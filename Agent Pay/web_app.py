import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import agentpay_test as core

HOST = os.getenv("WEB_HOST", "127.0.0.1")
PORT = int(os.getenv("WEB_PORT", "8080"))


class AgentPayHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload, status_code=200):
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            try:
                with open("index.html", "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except FileNotFoundError:
                self._send_json({"error": "index.html nicht gefunden"}, status_code=404)
                return

        if path == "/api/health":
            self._send_json({
                "ok": True,
                "modus": "LIVE" if core.LIVE_MODE else "SIMULATION",
                "chain_id": core.chain_id,
                "auftrag_anzahl": len(core.auftraege_verlauf),
                "zahlung_anzahl": len(core.zahlungen_verlauf),
            })
            return

        if path == "/api/dashboard":
            bezahlte = core.bezahlte_zahlungen()
            brutto = round(sum(float(e.get("gesamtkosten", 0.0)) for e in bezahlte), 6)
            gebuehren = round(sum(float(e.get("gebuehr", 0.0)) for e in bezahlte), 6)
            self._send_json({
                "kunden": core.KUNDEN,
                "leistungen": core.PREISLISTE,
                "agenten": core.AGENTEN,
                "auftraege": core.auftraege_verlauf[-20:],
                "zahlungen": core.zahlungen_verlauf[-20:],
                "summen": {
                    "bezahlte_anzahl": len(bezahlte),
                    "brutto_usdc": brutto,
                    "gebuehren_usdc": gebuehren,
                },
            })
            return

        self._send_json({"error": "Endpoint nicht gefunden"}, status_code=404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            data = self._read_json_body()
        except json.JSONDecodeError:
            self._send_json({"error": "Ungültiges JSON im Request-Body"}, status_code=400)
            return

        if path == "/api/kunden":
            kunde_id = str(data.get("kunde_id", "")).strip().upper()
            name = str(data.get("name", "")).strip()
            tageslimit = float(data.get("tageslimit", 1.0))
            max_zahlung = float(data.get("max_zahlung", 0.25))

            if not kunde_id or not name:
                self._send_json({"error": "kunde_id und name sind erforderlich"}, status_code=400)
                return

            core.KUNDEN[kunde_id] = {
                "name": name,
                "tageslimit": tageslimit,
                "max_zahlung": max_zahlung,
            }
            if hasattr(core, "speichere_kunden"):
                core.speichere_kunden()
            self._send_json({"ok": True, "kunde_id": kunde_id, "kunde": core.KUNDEN[kunde_id]}, status_code=201)
            return

        if path == "/api/leistungen":
            code = str(data.get("code", "")).strip().upper()
            bezeichnung = str(data.get("bezeichnung", "")).strip()
            preis = float(data.get("preis", 0.0))
            agent = str(data.get("agent", "Agent B")).strip()

            if not code or not bezeichnung or preis <= 0:
                self._send_json({"error": "code, bezeichnung und preis (> 0) sind erforderlich"}, status_code=400)
                return

            core.PREISLISTE[code] = {
                "bezeichnung": bezeichnung,
                "preis": preis,
                "agent": agent,
            }
            if hasattr(core, "speichere_leistungen"):
                core.speichere_leistungen()
            self._send_json({"ok": True, "code": code, "leistung": core.PREISLISTE[code]}, status_code=201)
            return
        if path == "/api/auftraege":
            aufgabe_id = str(data.get("aufgabe_id", "")).strip()
            leistungs_code = str(data.get("leistungs_code", "")).strip().upper()
            kunde_id = str(data.get("kunde_id", "KUNDE-01")).strip()
            von_agent = str(data.get("von_agent", "Agent A")).strip()
            an_agent = data.get("an_agent")

            if not aufgabe_id or not leistungs_code:
                self._send_json({"error": "aufgabe_id und leistungs_code sind erforderlich"}, status_code=400)
                return

            ergebnis = core.auftrag_anlegen(
                aufgabe_id=aufgabe_id,
                leistungs_code=leistungs_code,
                von_agent=von_agent,
                an_agent=an_agent,
                kunde_id=kunde_id,
            )
            if isinstance(ergebnis, str) and ergebnis.startswith("FEHLER"):
                self._send_json({"ok": False, "meldung": ergebnis}, status_code=400)
                return

            self._send_json({"ok": True, "auftrag": ergebnis}, status_code=201)
            return

        if path == "/api/auftraege/ausfuehren":
            aufgabe_id = str(data.get("aufgabe_id", "")).strip()
            if not aufgabe_id:
                self._send_json({"error": "aufgabe_id ist erforderlich"}, status_code=400)
                return

            ergebnis = core.auftrag_ausfuehren(
                aufgabe_id=aufgabe_id,
                live_tx=bool(data.get("live_tx", False)),
                betrag_eth_live=float(data.get("betrag_eth_live", 0.0)),
            )
            ist_fehler = isinstance(ergebnis, str) and ergebnis.startswith("FEHLER")
            self._send_json({"ok": not ist_fehler, "meldung": ergebnis}, status_code=400 if ist_fehler else 200)
            return

        self._send_json({"error": "Endpoint nicht gefunden"}, status_code=404)

    def log_message(self, format, *args):
        print(f"[WEB] {self.address_string()} - {format % args}")


def run_server():
    server = ThreadingHTTPServer((HOST, PORT), AgentPayHandler)
    print(f"AgentPay B2B API läuft auf http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer gestoppt.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()