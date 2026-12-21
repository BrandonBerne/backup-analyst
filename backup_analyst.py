import os
import re
import glob
import json
from datetime import datetime
from openai import OpenAI


class BackupAnalyst:
    def __init__(self, lm_studio_url="http://localhost:1234/v1", api_key="lm-studio"):
        self.client = OpenAI(base_url=lm_studio_url, api_key=api_key)

        self.system_prompt = """
        You are a Senior Site Reliability Engineer analyzing a multi-tier backup system.

        CONTEXT:
        1. HOT STORAGE: AOMEI system images (.adi) saved to the primary SSD.
        2. WARM STORAGE (Optional): Secondary network location or internal drive.
        3. COLD STORAGE: Robocopy mirror to an offline WD Green drive.

        INSTRUCTIONS:
        1. Analyze the provided telemetry for all available storage tiers.
        2. Diagnose the overall health using these STRICT thresholds:
           - Size 0.0 GB = FAIL (Indicates a corrupted or interrupted backup)
           - Age 0 to 8 days = OK
           - Age 9 to 30 days = WARN (Stale backups)
           - Age > 30 days or Missing = FAIL
           - Robocopy > 0 FAILED = FAIL
           Set the overall status to the worst condition found across all tiers (e.g., if one is WARN and the rest are OK, overall is WARN).
        3. You MUST respond with ONLY a raw, valid JSON object. Do not include markdown formatting.

        JSON SCHEMA:
        {
            "status": "OK", "WARN", or "FAIL",
            "notes": "A concise, plain-English summary of the health of all scanned tiers."
        }
        """

    def get_storage_state(self, directory, file_extension):
        """Scans a directory (Hot or Warm) recursively for the newest backup file and its age."""
        try:
            if not directory or not os.path.exists(directory):
                return "Skipped/Not Configured"

            search_pattern = os.path.join(directory, "**", f"*{file_extension}")
            files = glob.glob(search_pattern, recursive=True)

            if not files:
                return f"ERROR: No {file_extension} files found in {directory} or its subfolders."

            latest_file = max(files, key=os.path.getctime)
            file_age_days = (datetime.now() - datetime.fromtimestamp(os.path.getctime(latest_file))).days
            file_size_gb = os.path.getsize(latest_file) / (1024**3)

            return f"Latest File: {os.path.basename(latest_file)} | Age: {file_age_days} days | Size: {file_size_gb:.1f} GB"
        except Exception as e:
            return f"Error reading {directory}: {str(e)}"

    def get_latest_log(self, log_dir):
        search_pattern = os.path.join(log_dir, "*.log")
        list_of_files = glob.glob(search_pattern)
        if not list_of_files:
            return None
        return max(list_of_files, key=os.path.getctime)

    def extract_robocopy_summary(self, log_path):
        try:
            with open(log_path, "r") as file:
                content = file.read()
            match = re.search(
                r"(Total\s+Copied\s+Skipped\s+Mismatch\s+FAILED\s+Extras.*?Ended\s+:.*)",
                content,
                re.DOTALL,
            )
            if match:
                return match.group(1).strip()
            return "Could not parse Robocopy summary table."
        except Exception as e:
            return f"Error reading log: {str(e)}"

    def analyze_system(self, log_dir, hot_dir, warm_dir=None):
        latest_log = self.get_latest_log(log_dir)
        if latest_log:
            print(f"Reading latest log: {os.path.basename(latest_log)}...")
            cold_snippet = self.extract_robocopy_summary(latest_log)
        else:
            cold_snippet = "ERROR: No Robocopy logs found in Cold Storage."

        print(f"Scanning Hot Storage: {hot_dir}...")
        hot_snippet = self.get_storage_state(hot_dir, ".adi")

        warm_snippet = "No Warm Storage configured."
        if warm_dir:
            print(f"Scanning Warm Storage: {warm_dir}...")
            warm_snippet = self.get_storage_state(warm_dir, ".adi")

        print("Sending combined telemetry to local LM Studio model...")

        prompt_data = (
            f"HOT STORAGE STATE:\n{hot_snippet}\n\n"
            f"WARM STORAGE STATE:\n{warm_snippet}\n\n"
            f"COLD STORAGE LOG (Robocopy):\n{cold_snippet}"
        )

        response = self.client.chat.completions.create(
            model="local-model",
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": prompt_data},
            ],
            temperature=0.1,
            max_tokens=200,
        )

        raw_output = response.choices[0].message.content.strip()

        if raw_output.startswith("```json"):
            raw_output = raw_output[7:-3].strip()
        elif raw_output.startswith("```"):
            raw_output = raw_output[3:-3].strip()

        return raw_output

    def update_dashboard(self, json_data, js_file_path):
        try:
            parsed_data = json.loads(json_data)
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            parsed_data["lastRun"] = now_str

            js_content = f"window.WDBackupStatus = {json.dumps(parsed_data)};\n"

            with open(js_file_path, "w", encoding="utf-8") as f:
                f.write(js_content)

            print(f"Dashboard successfully updated at {js_file_path}")

        except json.JSONDecodeError:
            print("ERROR: The AI did not return valid JSON.")
            print(f"Raw Output was:\n{json_data}")
        except Exception as e:
            print(f"ERROR: Failed to write to dashboard file: {str(e)}")


if __name__ == "__main__":
    analyst = BackupAnalyst()

    log_directory = r"C:\Scripts\WDGreen_Backup_Scripts\Logs"
    hot_directory = r"D:\AOMEI_Backups"
    warm_directory = None  # Optional: e.g. r"\\NAS\Backups\AOMEI"
    js_file_path = r"C:\Scripts\WDGreen_Backup_Scripts\wd_status.js"

    json_result = analyst.analyze_system(log_directory, hot_directory, warm_directory)

    print("\n=== AI TRIAGE JSON ===")
    print(json_result)
    print("========================\n")

    analyst.update_dashboard(json_result, js_file_path)
