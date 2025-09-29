import json
import os
from typing import Dict, Any, List
import pyodbc
import pandas as pd
from datetime import datetime
from office365.runtime.auth.authentication_context import AuthenticationContext
from office365.sharepoint.client_context import ClientContext

class AppConfig:
    """
    Handles loading and accessing configuration from JSON files.
    """
    def __init__(self, config_dir: str = "config"):
        self.config_dir = config_dir
        self.settings: Dict[str, Any] = self._load_json("settings.json")
        self.sql: Dict[str, str] = self._load_json("sql.json")
        self.alarms: Dict[str, Any] = self._load_json("alarms.json")
        self.printers: Dict[str, Any] = self._load_json("printers.json")
        self.sharepoint: Dict[str, Any] = self._load_json("sharepoint.json")
        self.column_mapping: Dict[str, Any] = self._load_json("column_mapping.json")
        self.i18n: Dict[str, Any] = {}
        self._load_languages()

    def _load_json(self, filename: str) -> Dict[str, Any]:
        path = os.path.join(self.config_dir, filename)
        try:
            with open(path, 'r', encoding='utf-8') as f: return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"Warning loading {filename}: {e}")
            return {}

    def _load_languages(self):
        lang_files = [f for f in os.listdir(self.config_dir) if f.endswith(".json") and len(f.split('.')[0]) == 2]
        for lang_file in lang_files: self.i18n[lang_file.split('.')[0]] = self._load_json(lang_file)

    def get_text(self, key: str, lang_override: str = None) -> str:
        lang = lang_override if lang_override else self.settings.get("language", "en")
        return self.i18n.get(lang, {}).get(key, key)

class DatabaseManager:
    """Handles database connection and queries."""
    def __init__(self, config: AppConfig):
        self.config = config
        self.connection = None

    def _build_connection_string(self) -> str:
        sql_config = self.config.sql
        return f"DRIVER={{{sql_config.get('driver')}}};SERVER={sql_config.get('server')};DATABASE={sql_config.get('database')};UID={sql_config.get('uid')};PWD={sql_config.get('pwd')};TrustServerCertificate=yes;"

    def connect(self):
        if self.connection: return
        try:
            self.connection = pyodbc.connect(self._build_connection_string())
        except pyodbc.Error as ex:
            self.connection = None
            print(f"Database Connect Error: {ex}")

    def disconnect(self):
        if self.connection: self.connection.close(); self.connection = None

    def execute_query(self, query: str, params=None) -> List[Dict[str, Any]]:
        self.connect()
        if not self.connection: return []
        try:
            cursor = self.connection.cursor()
            rows = cursor.execute(query, params) if params else cursor.execute(query)
            columns = [column[0] for column in cursor.description]
            return [dict(zip(columns, row)) for row in rows.fetchall()]
        except pyodbc.Error as e:
            print(f"Database Query Error: {e}")
            return []

class BusinessLogic:
    """Contains core business logic for processing data."""
    def __init__(self, config: AppConfig): self.config = config
    def decode_alarms(self, machine_name: str, register_name: str, value: int) -> list[str]:
        if not isinstance(value, int) or value == 0: return []
        alarm_map = self.config.alarms.get(machine_name, {}).get(register_name, {})
        return [desc for key, desc in alarm_map.items() if (value & int(key)) == int(key)]
    def calculate_kpis(self, measurements: list[Dict[str, Any]]) -> Dict[str, Any]:
        if not measurements: return {}
        df = pd.DataFrame(measurements)
        if 'timestamp' not in df.columns or df['timestamp'].isnull().all(): return {}
        df['timestamp'] = pd.to_datetime(df['timestamp'], errors='coerce')
        df.dropna(subset=['timestamp'], inplace=True)
        if df.empty: return {}
        kpis = {}
        for col, prefix in {'speed_real': 'speed', 'tension_real': 'tension', 'lf_real': 'lf'}.items():
            if col in df.columns and pd.api.types.is_numeric_dtype(df[col]):
                series = df[col][df[col] > 0] if col == 'speed_real' else df[col]
                if not series.empty:
                    kpis.update({ f'{prefix}_avg': series.mean(), f'{prefix}_std': series.std(), f'{prefix}_min': series.min(), f'{prefix}_max': series.max(), f'{prefix}_p05': series.quantile(0.05), f'{prefix}_median': series.quantile(0.5), f'{prefix}_p95': series.quantile(0.95) })
        kpis['winding_time_min'] = (df['timestamp'].max() - df['timestamp'].min()).total_seconds() / 60
        if 'length_real' in df.columns: kpis['length_max'] = df['length_real'].max()
        return kpis

class SharePointManager:
    """Handles SharePoint integration."""
    def __init__(self, config: AppConfig):
        self.sp_config = config.sharepoint
        self.ctx = self._connect()

    def _connect(self):
        site_url = self.sp_config.get("site_url", "")
        client_id = self.sp_config.get("client_id", "")
        if "YOUR" in site_url or "YOUR" in client_id:
            print("SharePoint connection skipped: Using placeholder credentials.")
            return None
        try:
            ctx_auth = AuthenticationContext(site_url)
            ctx_auth.acquire_token_for_app(client_id=client_id, client_secret=self.sp_config.get("client_secret"))
            ctx = ClientContext(site_url, ctx_auth)
            print("SharePoint connection successful.")
            return ctx
        except Exception as e:
            print(f"SharePoint connection failed: {e}")
            return None

    def upload_file(self, local_path: str, library_name: str) -> str:
        if not self.ctx or not os.path.exists(local_path): return ""
        try:
            target_folder = self.ctx.web.lists.get_by_title(library_name).root_folder
            with open(local_path, 'rb') as content_file:
                file_content = content_file.read()
            file_name = os.path.basename(local_path)
            target_file = target_folder.upload_file(file_name, file_content).execute_query()
            print(f"File '{file_name}' uploaded successfully.")
            return target_file.serverRelativeUrl
        except Exception as e:
            print(f"Failed to upload file '{local_path}': {e}")
            return ""

    def create_list_item(self, list_name: str, item_data: Dict) -> bool:
        if not self.ctx: return False
        try:
            target_list = self.ctx.web.lists.get_by_title(list_name)
            item = target_list.add_item(item_data).execute_query()
            print(f"Created new item in list '{list_name}'.")
            return True
        except Exception as e:
            print(f"Failed to create list item in '{list_name}': {e}")
            return False

if __name__ == "__main__":
    config = AppConfig()
    print("\n--- SharePoint Test (simulation) ---")
    sp_manager = SharePointManager(config)

    mock_report_path = "reports/mock_sp_report.txt"
    if not os.path.exists("reports"): os.makedirs("reports")
    with open(mock_report_path, "w") as f: f.write("Mock report for SharePoint upload.")

    print("\nAttempting to upload file...")
    # This will be skipped if using placeholder credentials, as intended
    upload_library = config.sharepoint.get("libraries", {}).get("report_uploads")
    uploaded_url = sp_manager.upload_file(mock_report_path, upload_library)

    print("\nAttempting to create list item...")
    metadata_list = config.sharepoint.get("lists", {}).get("report_metadata")
    success = sp_manager.create_list_item(
        metadata_list,
        {"Title": "Mock Report", "FileUrl": uploaded_url, "Machine": "SM-TEST"}
    )
    print(f"SharePoint item creation status: {success}")