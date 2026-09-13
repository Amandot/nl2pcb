import requests
import time
import json

base_url = "http://localhost:8000"

def test_synthesis():
    print("Submitting synthesis job...")
    spec = {
        "topology": "buck",
        "vin": "12V",
        "vout": "5V",
        "current": "1A",
        "frequency": "500kHz"
    }
    
    response = requests.post(f"{base_url}/api/synthesis/generate", json=spec)
    if response.status_code != 200:
        print("Failed to start job:", response.text)
        return
        
    data = response.json()
    job_id = data["job_id"]
    print("Job ID:", job_id)
    
    while True:
        status_resp = requests.get(f"{base_url}/api/synthesis/status/{job_id}")
        if status_resp.status_code != 200:
            print("Failed to get status:", status_resp.text)
            break
            
        status_data = status_resp.json()
        status = status_data["status"]
        print("Status:", status)
        
        if status == "completed":
            print("Job completed successfully!")
            print("Schematic Graph:")
            print(json.dumps(status_data["graph"], indent=2))
            print("Files:", status_data["sch_url"], status_data["pcb_url"])
            break
        elif status.startswith("failed"):
            print("Job failed!")
            break
            
        time.sleep(1)

if __name__ == "__main__":
    test_synthesis()
