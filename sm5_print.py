import socket
import subprocess
from typing import Dict, Any
from sm5_core import AppConfig

class LabelPrinter:
    def __init__(self, config: AppConfig):
        self.config = config
        self.printers = config.printers

    def generate_zpl(self, label_data: Dict[str, Any], profile_name: str = None) -> str:
        """
        Generates a ZPL string by populating a template with label data.
        """
        if profile_name is None:
            profile_name = self.config.settings.get("printer_profile", "default")

        profile = self.printers.get(profile_name)
        if not profile:
            print(f"Error: Printer profile '{profile_name}' not found.")
            return ""

        # Basic template, this should be moved to printers.json for real use
        zpl_template = profile.get("zpl_template", """
^XA
^FO50,50^A0N,50,50^FDOrder: {order}^FS
^FO50,110^A0N,50,50^FDRoll ID: {roll_id}^FS
^FO50,170^A0N,50,50^FDLength: {length}m^FS
^FO50,230^BCN,100,Y,N,N^FD{roll_id}^FS
^XZ
""")

        try:
            return zpl_template.format(**label_data)
        except KeyError as e:
            print(f"Error generating ZPL: Missing key {e} in label_data")
            return ""

    def print_label(self, zpl_data: str, profile_name: str = None):
        """
        Sends the ZPL data to the configured printer.
        """
        if not zpl_data:
            print("Cannot print, ZPL data is empty.")
            return

        if profile_name is None:
            profile_name = self.config.settings.get("printer_profile", "default")

        profile = self.printers.get(profile_name)
        if not profile:
            print(f"Error: Printer profile '{profile_name}' not found.")
            return

        print(f"Printing with profile: {profile_name}")
        printer_type = profile.get("type")

        if printer_type == "tcp":
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.connect((profile["address"], profile["port"]))
                    s.sendall(zpl_data.encode('utf-8'))
                print(f"ZPL data sent to TCP printer at {profile['address']}:{profile['port']}")
            except (socket.error, KeyError) as e:
                print(f"Error sending ZPL to TCP printer: {e}")

        elif printer_type == "spooler":
            try:
                # Use 'lp' command on Linux/macOS to print to a system printer
                # The printer name must be known to the CUPS system
                printer_name = profile["address"]
                p = subprocess.run(
                    ["lp", "-d", printer_name, "-o", "raw"],
                    input=zpl_data.encode('utf-8'),
                    check=True,
                    capture_output=True
                )
                print(f"ZPL data sent to system spooler '{printer_name}'.")
                print(f"lp stdout: {p.stdout.decode()}")
            except (subprocess.CalledProcessError, FileNotFoundError, KeyError) as e:
                print(f"Error sending ZPL to system spooler: {e}")

        else:
            print(f"Error: Unsupported printer type '{printer_type}' in profile '{profile_name}'")


if __name__ == "__main__":
    # Mock data for testing
    mock_label_data = {
        "order": "ZLE-12345",
        "roll_id": "ROL-67890",
        "length": 5000
    }

    # We need a mock AppConfig to run this standalone
    from sm5_core import AppConfig
    app_config = AppConfig()

    label_printer = LabelPrinter(config=app_config)

    print("--- Testing ZPL Generation ---")
    zpl_string = label_printer.generate_zpl(mock_label_data, profile_name="default")
    print("Generated ZPL:\n", zpl_string)

    print("\n--- Simulating Printing ---")
    # This will likely fail if the printer is not available, which is expected.
    # It serves to demonstrate the logic.
    if zpl_string:
        label_printer.print_label(zpl_string, profile_name="default")
        # Test the spooler profile (this will fail if 'ZDesigner...' is not a known printer)
        label_printer.print_label(zpl_string, profile_name="system_spooler")