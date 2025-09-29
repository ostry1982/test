import uvicorn
from fastapi import FastAPI, HTTPException, Body
from fastapi.responses import JSONResponse, FileResponse
from typing import Dict, Any, List

# Import core components
from sm5_core import AppConfig, DatabaseManager, BusinessLogic
from sm5_report import ReportGenerator
from sm5_print import LabelPrinter

# --- Application Setup ---
app = FastAPI(
    title="SM5 Machine Data API",
    description="API for accessing machine data, generating reports, and printing labels.",
    version="1.0.0"
)

# Initialize core components
app_config = AppConfig()
db_manager = DatabaseManager(app_config)
logic = BusinessLogic(app_config)
report_generator = ReportGenerator(app_config)
label_printer = LabelPrinter(app_config)

# --- API Endpoints ---

@app.get("/api/health", tags=["General"])
def get_health():
    """
    Checks the health of the API and its connection to the database.
    """
    db_healthy = db_manager.check_db_health()
    status = "ok" if db_healthy else "database_error"
    return {"status": status, "db_connection": "healthy" if db_healthy else "unhealthy"}

@app.get("/api/kpi/{machine_name}", tags=["Data"])
def get_kpis(machine_name: str):
    """
    Calculates and returns KPIs for the latest roll on a given machine.
    """
    latest_roll = db_manager.get_latest_roll_info(machine_name)
    if not latest_roll:
        raise HTTPException(status_code=404, detail=f"No recent roll data found for machine {machine_name}")

    roll_id = latest_roll.get("roll_id")
    if not roll_id:
        raise HTTPException(status_code=500, detail="Could not determine roll ID from latest data.")

    measurements = db_manager.get_roll_measurements(machine_name, roll_id)
    if not measurements:
        return {"roll_id": roll_id, "kpis": {}}

    kpis = logic.calculate_kpis(measurements)
    return {"roll_id": roll_id, "kpis": kpis}

@app.get("/api/measurements/{machine_name}/{roll_id}", tags=["Data"])
def get_measurements(machine_name: str, roll_id: int):
    """
    Retrieves all measurements for a specific roll.
    """
    measurements = db_manager.get_roll_measurements(machine_name, roll_id)
    if not measurements:
        raise HTTPException(status_code=404, detail=f"No measurements found for machine {machine_name}, roll {roll_id}")
    return measurements

@app.get("/api/alarms/{machine_name}/{register}/{value}", tags=["Data"])
def get_decoded_alarms(machine_name: str, register: str, value: int):
    """
    Decodes an alarm integer and returns the corresponding descriptions.
    """
    decoded = logic.decode_alarms(machine_name, register, value)
    return {"machine": machine_name, "register": register, "value": value, "decoded_alarms": decoded}

@app.post("/api/report", tags=["Actions"])
def create_report(report_data: Dict[str, Any] = Body(...)):
    """
    Generates a PDF report and appends to the CSV log from the provided data.
    """
    try:
        pdf_path = report_generator.generate_pdf_report(report_data)
        report_generator.append_to_csv_log(report_data)
        # To allow downloading the file via API, we could return a FileResponse
        # For now, we just confirm creation.
        return {"message": "Report generated successfully", "pdf_path": pdf_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate report: {e}")

@app.post("/api/print", tags=["Actions"])
def print_label(label_data: Dict[str, Any] = Body(...), profile: str = "default"):
    """
    Generates a ZPL label and sends it to the printer.
    """
    try:
        zpl_string = label_printer.generate_zpl(label_data, profile_name=profile)
        if not zpl_string:
            raise HTTPException(status_code=400, detail="Failed to generate ZPL. Check data and template.")

        # In a real scenario, printing might be an async task.
        # For now, we do it synchronously.
        label_printer.print_label(zpl_string, profile_name=profile)
        return {"message": "Print command sent", "zpl_preview": zpl_string}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to print label: {e}")

# --- Main Execution ---
if __name__ == "__main__":
    print("Starting FastAPI server...")
    # Note: The database connection will fail if credentials are not set in config/sql.json
    uvicorn.run(app, host="0.0.0.0", port=8000)