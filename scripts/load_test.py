import os
import sys
import time
import httpx
from dotenv import load_dotenv

# Load env variables
load_dotenv()

PSEUDOGRAM_BASE_URL = os.getenv("PSEUDOGRAM_BASE_URL", "https://pseudogram-api.onrender.com")
PSEUDOGRAM_API_KEY = os.getenv("PSEUDOGRAM_API_KEY")

if not PSEUDOGRAM_API_KEY:
    print("Error: PSEUDOGRAM_API_KEY env variable must be set.")
    sys.exit(1)

def run_load_test(app_url: str, count: int = 500, duration: int = 10):
    app_url = app_url.rstrip("/")
    print(f"Starting load test on {app_url}...")
    print(f"PseudoGram API Base: {PSEUDOGRAM_BASE_URL}")

    # 1. Create a matching rule on our application
    rule_url = f"{app_url}/rules"
    rule_payload = {
        "keyword": "PRICE",
        "dm_message": "Here is the price list: https://example.com/prices"
    }

    try:
        res = httpx.post(rule_url, json=rule_payload, timeout=10.0)
        if res.status_code not in (200, 201):
            print(f"Failed to create rule on our app. Status: {res.status_code}, Body: {res.text}")
            sys.exit(1)
        rule_data = res.json()
        print(f"Created rule on app. Rule ID: {rule_data['rule_id']} for keyword: {rule_data['keyword']}")
    except Exception as e:
        print(f"Error calling POST /rules on {app_url}: {e}")
        sys.exit(1)

    # 2. Trigger the simulation on the PseudoGram API
    sim_start_url = f"{PSEUDOGRAM_BASE_URL.rstrip('/')}/v1/simulate/start"
    sim_payload = {
        "webhook_url": f"{app_url}/webhook",
        "count": count,
        "duration_seconds": duration
    }
    headers = {
        "X-API-Key": PSEUDOGRAM_API_KEY,
        "Content-Type": "application/json"
    }

    print(f"Triggering simulation of {count} events over {duration}s...")
    try:
        res = httpx.post(sim_start_url, json=sim_payload, headers=headers, timeout=15.0)
        if res.status_code != 200:
            print(f"Failed to start simulation. Status: {res.status_code}, Body: {res.text}")
            sys.exit(1)
        sim_data = res.json()
        run_id = sim_data.get("run_id")
        if not run_id:
            print(f"Simulation response did not contain run_id: {sim_data}")
            sys.exit(1)
        print(f"Simulation started. Run ID: {run_id}")
    except Exception as e:
        print(f"Error starting simulation: {e}")
        sys.exit(1)

    # 3. Wait for the simulation and background processing to complete
    # Wait for the duration + 40 seconds to allow the queue to finish processing
    wait_time = duration + 40
    print(f"Waiting {wait_time} seconds for processing to complete...")
    for remaining in range(wait_time, 0, -10):
        print(f"  {remaining} seconds remaining...")
        # Print intermediate stats
        try:
            stats_res = httpx.get(f"{app_url}/stats", timeout=5.0)
            if stats_res.status_code == 200:
                print(f"    Current local stats: {stats_res.json()}")
        except Exception:
            pass
        time.sleep(10)

    # 4. Query our stats
    try:
        stats_res = httpx.get(f"{app_url}/stats", timeout=10.0)
        if stats_res.status_code != 200:
            print(f"Failed to query stats from our app. Status: {stats_res.status_code}")
            sys.exit(1)
        local_stats = stats_res.json()
    except Exception as e:
        print(f"Error querying our app stats: {e}")
        sys.exit(1)

    # 5. Query simulator ground truth stats
    sim_truth_url = f"{PSEUDOGRAM_BASE_URL.rstrip('/')}/v1/simulate/{run_id}/truth"
    try:
        truth_res = httpx.get(sim_truth_url, headers=headers, timeout=15.0)
        if truth_res.status_code != 200:
            print(f"Failed to query simulation truth. Status: {truth_res.status_code}, Body: {truth_res.text}")
            sys.exit(1)
        truth_stats = truth_res.json()
    except Exception as e:
        print(f"Error querying simulation truth stats: {e}")
        sys.exit(1)

    # 6. Compare expected and actual behavior
    print("\n================== LOAD TEST RESULTS ==================")
    print(f"Simulation Run ID: {run_id}")
    print(f"Total events simulated: {count}")
    print("\nComparison Table:")
    print(f"{'Metric':<25} | {'Local App Stats':<15} | {'Simulator Ground Truth':<25}")
    print("-" * 75)
    
    # Map metrics
    local_sent = local_stats.get("sent", 0)
    local_failed = local_stats.get("failed", 0)
    local_queued = local_stats.get("queued", 0)
    local_blocked = local_stats.get("duplicates_blocked", 0)

    truth_sent = truth_stats.get("sent", 0)
    truth_failed = truth_stats.get("failed", 0)
    truth_queued = truth_stats.get("queued", 0)
    truth_blocked = truth_stats.get("duplicates_blocked", 0)

    print(f"{'sent':<25} | {local_sent:<15} | {truth_sent:<25}")
    print(f"{'failed':<25} | {local_failed:<15} | {truth_failed:<25}")
    print(f"{'queued':<25} | {local_queued:<15} | {truth_queued:<25}")
    print(f"{'duplicates_blocked':<25} | {local_blocked:<15} | {truth_blocked:<25}")
    print("=======================================================")

    # Checks for correctness
    mismatches = 0
    # Note: Reconciliation might take some time, so local_queued could still be > 0.
    # But sent, failed, and duplicates_blocked must align eventually.
    # Allow small tolerance for pending reconciliation if the API is slow.
    if abs(local_sent - truth_sent) > 5:
        print(f"WARNING: Significant sent count mismatch! Local: {local_sent}, Truth: {truth_sent}")
        mismatches += 1
    if abs(local_blocked - truth_blocked) > 5:
        print(f"WARNING: Significant duplicates_blocked mismatch! Local: {local_blocked}, Truth: {truth_blocked}")
        mismatches += 1
    if abs(local_failed - truth_failed) > 5:
        print(f"WARNING: Significant failed count mismatch! Local: {local_failed}, Truth: {truth_failed}")
        mismatches += 1

    if mismatches == 0:
        print("\nSUCCESS: Load test results match ground truth expectations!")
        sys.exit(0)
    else:
        print(f"\nFAILURE: Found {mismatches} mismatching statistics metrics.")
        sys.exit(1)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/load_test.py <LOCAL_OR_DEPLOYED_URL> [count] [duration]")
        sys.exit(1)
    
    url = sys.argv[1]
    count_val = int(sys.argv[2]) if len(sys.argv) > 2 else 500
    duration_val = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    run_load_test(url, count_val, duration_val)
