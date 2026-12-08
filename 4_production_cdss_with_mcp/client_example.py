"""
Reference Model Context Protocol (MCP) Client for VogueVital CDSS.
Demonstrates end-to-end communication over stdio subprocess:
Handshake -> List Tools -> Invoke Tools -> Read Resources -> Fetch Prompts.
"""
import json
import subprocess
import sys
from pathlib import Path

SERVER_SCRIPT = Path(__file__).resolve().parent / "server.py"


class VogueVitalMCPClient:
    def __init__(self):
        self.process = subprocess.Popen(
            [sys.executable, str(SERVER_SCRIPT), "--transport", "stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.msg_id = 0

    def send_request(self, method: str, params: dict = None) -> dict:
        self.msg_id += 1
        req = {
            "jsonrpc": "2.0",
            "id": self.msg_id,
            "method": method,
            "params": params or {},
        }
        line = json.dumps(req) + "\n"
        self.process.stdin.write(line)
        self.process.stdin.flush()

        response_line = self.process.stdout.readline()
        if not response_line:
            err = self.process.stderr.read()
            raise RuntimeError(f"Server closed connection unexpectedly: {err}")
        return json.loads(response_line.strip())

    def send_notification(self, method: str, params: dict = None):
        notif = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
        }
        self.process.stdin.write(json.dumps(notif) + "\n")
        self.process.stdin.flush()

    def close(self):
        if self.process:
            self.process.stdin.close()
            self.process.terminate()
            self.process.wait()


def main():
    print("=" * 80)
    print("VogueVital MCP Client Reference Demo")
    print("=" * 80)

    client = VogueVitalMCPClient()
    try:
        # 1. Initialize Handshake
        print("\n[Step 1] Initializing handshake with MCP server...")
        init_resp = client.send_request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "voguevital-client-demo", "version": "1.0.0"},
            },
        )
        server_info = init_resp["result"]["serverInfo"]
        print(f"Connected to: {server_info['name']} v{server_info['version']}")
        print(f"Capabilities: {list(init_resp['result']['capabilities'].keys())}")

        # Send initialized notification
        client.send_notification("notifications/initialized")

        # 2. List Tools
        print("\n[Step 2] Querying available MCP tools...")
        tools_resp = client.send_request("tools/list")
        tools = tools_resp["result"]["tools"]
        print(f"Registered Tools ({len(tools)}):")
        for i, t in enumerate(tools, 1):
            print(f"  {i}. {t['name']}: {t['description']}")

        # 3. Call Tool: calculate_hearts_score_tool
        print("\n[Step 3] Calling Tool 'calculate_hearts_score_tool' (Emergency chest pain case)...")
        call_resp = client.send_request(
            "tools/call",
            {
                "name": "calculate_hearts_score_tool",
                "arguments": {
                    "history": 2,      # Highly suspicious chest pain
                    "ekg": 1,          # Non-specific repolarization disturbance
                    "age": 1,          # 55 years old
                    "risk_factors": 2, # Smoker, diabetic, hypertensive
                    "troponin": 1,     # 1.5x normal limit
                },
            },
        )
        result_text = call_resp["result"]["content"][0]["text"]
        print("Result:")
        print(result_text)

        # 4. Call Tool: check_contraindications_tool
        print("\n[Step 4] Calling Tool 'check_contraindications_tool' (Lisinopril in pregnancy)...")
        call_contra = client.send_request(
            "tools/call",
            {
                "name": "check_contraindications_tool",
                "arguments": {
                    "condition": "Pregnancy 24 weeks",
                    "medication": "Lisinopril",
                },
            },
        )
        print("Result:")
        print(call_contra["result"]["content"][0]["text"])

        # 5. List and Read Resources
        print("\n[Step 5] Listing MCP Resources...")
        res_list = client.send_request("resources/list")["result"]["resources"]
        for r in res_list:
            print(f"  - {r['uri']}: {r['name']}")

        print("\nReading resource 'guidelines://summary'...")
        summary_resp = client.send_request("resources/read", {"uri": "guidelines://summary"})
        print(summary_resp["result"]["contents"][0]["text"])

        # 6. List and Render Prompts
        print("\n[Step 6] Listing MCP Prompts...")
        prompts = client.send_request("prompts/list")["result"]["prompts"]
        for p in prompts:
            print(f"  - {p['name']}: {p['description']}")

        print("\nRendering prompt 'clinical_case_intake'...")
        prompt_rendered = client.send_request(
            "prompts/get",
            {
                "name": "clinical_case_intake",
                "arguments": {
                    "chief_complaint": "Acute severe epigastric pain radiating to back",
                    "patient_age": "48",
                    "sex": "Male",
                    "vital_signs": "BP 145/90, HR 105, SpO2 97%, Temp 38.2C",
                },
            },
        )
        print("Rendered Prompt Output:")
        print(prompt_rendered["result"]["messages"][0]["content"]["text"])

        print("\n" + "=" * 80)
        print("All client verification tests completed successfully!")
        print("=" * 80)

    finally:
        client.close()


if __name__ == "__main__":
    main()
