import os
from datetime import datetime
import pandas as pd
from reportlab.lib.pagesizes import landscape, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from typing import Dict, Any, Optional

# Import SharePointManager to be used for uploads
from sm5_core import SharePointManager

class ReportGenerator:
    def __init__(self, config, sp_manager: Optional[SharePointManager] = None):
        self.config = config
        self.sp_manager = sp_manager

    def generate_pdf_report(self, report_data: Dict[str, Any], output_path: str = "reports") -> Optional[str]:
        """
        Generates a PDF report, and if SharePoint is configured, uploads it.
        """
        if not os.path.exists(output_path):
            os.makedirs(output_path)

        order_info = report_data.get("order_info", {})
        filename = f"report_{order_info.get('order', 'NA')}_{order_info.get('roll_db', 'NA')}_{datetime.now():%Y%m%d%H%M%S}.pdf"
        filepath = os.path.join(output_path, filename)

        doc = SimpleDocTemplate(filepath, pagesize=landscape(A4))
        styles = getSampleStyleSheet()
        story = []

        # --- Report Content (as before) ---
        title = f"Raport Produkcyjny Rolki: {order_info.get('roll_db', 'N/A')}"
        story.append(Paragraph(title, styles['h1']))
        story.append(Spacer(1, 12))
        header_data = [['Zlecenie:', order_info.get('order', ''), 'Operator:', order_info.get('operator', '')], ['Data:', datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'Maszyna:', report_data.get('machine_name', '')]]
        header_table = Table(header_data, colWidths=[100, 250, 100, 250])
        header_table.setStyle(TableStyle([('FONTNAME', (0,0), (0,-1), 'Helvetica-Bold'), ('FONTNAME', (2,0), (2,-1), 'Helvetica-Bold'), ('ALIGN', (0,0), (-1,-1), 'LEFT')]))
        story.append(header_table)
        story.append(Spacer(1, 24))
        kpis = report_data.get("kpis", {})
        stats_data = [['Statystyki', 'Prędkość [m/min]', 'Naciąg [N]'], ['Średnia', f"{kpis.get('speed_avg', 0):.2f}", f"{kpis.get('tension_avg', 0):.2f}"], ['Min', f"{kpis.get('speed_min', 0):.2f}", f"{kpis.get('tension_min', 0):.2f}"], ['Max', f"{kpis.get('speed_max', 0):.2f}", f"{kpis.get('tension_max', 0):.2f}"], ['Mediana', f"{kpis.get('speed_median', 0):.2f}", f"{kpis.get('tension_median', 0):.2f}"]]
        stats_table = Table(stats_data)
        stats_table.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,0), colors.grey), ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke), ('ALIGN', (0,0), (-1,-1), 'CENTER'), ('GRID', (0,0), (-1,-1), 1, colors.black)]))
        story.append(stats_table)
        story.append(Spacer(1, 24))
        story.append(Paragraph("Zarejestrowane Alarmy", styles['h2']))
        alarms = report_data.get("alarms", [])
        if alarms:
            alarm_data = [['Czas', 'Typ', 'Opis']] + [[a.get('time', ''), a.get('type', ''), a.get('desc', '')] for a in alarms]
            alarm_table = Table(alarm_data, colWidths=[150, 100, 500])
            alarm_table.setStyle(TableStyle([('BACKGROUND', (0,0), (-1,0), colors.grey),('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),('GRID', (0,0), (-1,-1), 1, colors.black)]))
            story.append(alarm_table)

        try:
            doc.build(story)
            print(f"PDF report generated successfully at {filepath}")
        except Exception as e:
            print(f"Error generating PDF: {e}")
            return None

        # --- SharePoint Integration ---
        if self.sp_manager and self.sp_manager.ctx:
            print("SharePoint Manager is configured. Attempting to upload report.")
            upload_library = self.config.sharepoint.get("libraries", {}).get("report_uploads")
            if upload_library:
                file_url = self.sp_manager.upload_file(filepath, upload_library)
                if file_url:
                    print(f"File uploaded to SharePoint. URL: {file_url}")
                    metadata_list = self.config.sharepoint.get("lists", {}).get("report_metadata")
                    if metadata_list:
                        list_item_data = {
                            "Title": order_info.get('roll_db', filename),
                            "Order": order_info.get('order'),
                            "Machine": report_data.get('machine_name'),
                            "Operator": order_info.get('operator'),
                            "FileUrl": file_url
                        }
                        self.sp_manager.create_list_item(metadata_list, list_item_data)
        else:
            print("SharePoint Manager not configured. Skipping upload.")

        return filepath

    def append_to_csv_log(self, report_data: Dict[str, Any], log_file: str = "reports/rolls_log.csv"):
        """
        Appends a summary of the roll to a CSV log file.
        """
        if not self.config.settings.get("enable_csv_log", True): return

        order_info = report_data.get("order_info", {})
        kpis = report_data.get("kpis", {})
        log_entry = {'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'order': order_info.get('order'), 'roll_id': order_info.get('roll_db'), 'operator_no': order_info.get('operator'), 'length_m': kpis.get('length_max'), 'avg_speed_mpm': kpis.get('speed_avg'), 'winding_time_min': kpis.get('winding_time_min'), 'alarm_count': len(report_data.get("alarms", [])), 'quality': report_data.get("quality_info", {}).get('grade')}
        df = pd.DataFrame([log_entry])

        output_dir = os.path.dirname(log_file)
        if not os.path.exists(output_dir): os.makedirs(output_dir)
        df.to_csv(log_file, mode='a', header=not os.path.exists(log_file), index=False)
        print(f"Log entry appended to {log_file}")


if __name__ == "__main__":
    from sm5_core import AppConfig

    # Mock data for testing
    mock_report_data = {
        "machine_name": "SM5-TEST",
        "order_info": {"order": "ZLE-SP-TEST", "roll_db": "ROL-SP-TEST", "operator": "SP-OP"},
        "kpis": {"speed_avg": 150.5, "tension_avg": 80.1, "length_max": 5000, "winding_time_min": 33.2},
        "alarms": [{'time': '2023-10-27 10:05:15', 'type': 'alarm1', 'desc': 'Test alarm.'}],
        "quality_info": {"grade": "A"}
    }

    app_config = AppConfig()
    sp_manager = SharePointManager(app_config)
    report_gen = ReportGenerator(config=app_config, sp_manager=sp_manager)

    print("--- Testing Integrated Report Generation & SharePoint Upload ---")
    # This will generate the report and attempt to upload to SharePoint.
    # The upload will be skipped gracefully if credentials in config are placeholders.
    report_gen.generate_pdf_report(mock_report_data)

    print("\n--- Testing CSV Log Appending ---")
    report_gen.append_to_csv_log(mock_report_data)