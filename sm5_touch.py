import sys
import os
import json
from datetime import datetime
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtCore import QUrl, pyqtSlot
from PyQt6.QtWebChannel import QWebChannel

# Import all core components for full integration
from sm5_core import AppConfig, DatabaseManager, BusinessLogic, SharePointManager
from sm5_report import ReportGenerator
from sm5_print import LabelPrinter

class WebAppController(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SM5 Operator Panel")
        self.setGeometry(100, 100, 1280, 720)

        # --- 1. Instantiate all core components ---
        self.config = AppConfig()
        self.db_manager = DatabaseManager(self.config)
        self.logic = BusinessLogic(self.config)
        self.sp_manager = SharePointManager(self.config)
        # Pass the sp_manager to the report generator for integrated uploads
        self.report_generator = ReportGenerator(self.config, self.sp_manager)
        self.label_printer = LabelPrinter(self.config)

        # This will hold the data for the currently displayed roll
        self.current_data = None

        # --- Setup WebEngine ---
        self.view = QWebEngineView()
        self.channel = QWebChannel()
        self.page = QWebEnginePage(self)

        # Expose this main controller object to JavaScript under the name "backend"
        self.channel.registerObject("backend", self)

        self.page.setWebChannel(self.channel)
        self.view.setPage(self.page)
        file_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "ui", "index.html"))
        self.view.setUrl(QUrl.fromLocalFile(file_path))
        self.setCentralWidget(self.view)
        self.page.loadFinished.connect(self.on_load_finished)

    def on_load_finished(self, ok):
        if ok:
            machine_names = list(self.config.column_mapping.keys())
            js_array = str(machine_names).replace("'", '"')
            self.page.runJavaScript(f"populateMachineButtons({js_array});")

    @pyqtSlot(str)
    def get_and_process_data(self, machine_name: str):
        print(f"Attempting to fetch live data for machine: {machine_name}")

        latest_roll = self.db_manager.get_latest_roll_info(machine_name)

        if not latest_roll:
            print("Live data fetch failed (as expected in sandbox). Using mock data.")
            self.page.runJavaScript("showError('Live data not available. Using mock data for demonstration.');")
            latest_roll = {"roll_id": 12345, "timestamp": datetime.now()}
            measurements = [
                {'timestamp': datetime.now(), 'speed_real': 100, 'tension_real': 50, 'length_real': 10},
                {'timestamp': datetime.now(), 'speed_real': 110, 'tension_real': 52, 'length_real': 20}
            ]
        else:
            print("Live data fetch successful.")
            measurements = self.db_manager.get_roll_measurements(machine_name, latest_roll['roll_id'])

        kpis = self.logic.calculate_kpis(measurements)
        alarms = self.logic.decode_alarms(machine_name, "alarm1", 6)

        self.current_data = {
            "machine_name": machine_name,
            "order_info": {"roll_db": latest_roll.get("roll_id"), "operator": "101", "order": "ZLE-LIVE"},
            "kpis": kpis,
            "alarms": alarms,
            "quality_info": {"grade": "A"}
        }

        js_data_string = json.dumps(self.current_data, default=str)
        self.page.runJavaScript(f"displayData({js_data_string});")

    @pyqtSlot(str)
    def machine_selected(self, machine_name: str):
        print(f"Machine selected from UI: {machine_name}")
        self.get_and_process_data(machine_name)

    @pyqtSlot(str)
    def check_pin(self, pin: str):
        correct_pin = self.config.settings.get("pin", "1234")
        if pin == correct_pin:
            self.page.runJavaScript("showSettings();")
        else:
            self.page.runJavaScript("alert('Incorrect PIN');")

    @pyqtSlot()
    def generate_report(self):
        if not self.current_data:
            self.page.runJavaScript("showError('No data available to generate a report.');")
            return
        print("Generating report for current data...")
        filepath = self.report_generator.generate_pdf_report(self.current_data)
        if filepath:
            self.page.runJavaScript(f"alert('Report successfully generated at {filepath}');")
        else:
            self.page.runJavaScript("showError('Failed to generate report.');")

    @pyqtSlot()
    def print_label(self):
        if not self.current_data:
            self.page.runJavaScript("showError('No data available to print a label.');")
            return

        print("Printing label for current data...")
        label_data = {
            "order": self.current_data.get("order_info", {}).get("order"),
            "roll_id": self.current_data.get("order_info", {}).get("roll_db"),
            "length": self.current_data.get("kpis", {}).get("length_max", 0)
        }
        zpl_string = self.label_printer.generate_zpl(label_data)
        if zpl_string:
            self.label_printer.print_label(zpl_string)
            self.page.runJavaScript(f"alert('Print command sent for roll {label_data['roll_id']}');")
        else:
            self.page.runJavaScript("showError('Failed to generate ZPL for label.');")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    controller = WebAppController()
    controller.show()
    sys.exit(app.exec())