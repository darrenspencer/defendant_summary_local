import os
import subprocess
from datetime import datetime
import time

# --- Configuration: Define file and folder paths ---

# Get the absolute path of the project's root directory.
# This assumes the script is located at /api/scripts/
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))

# Path to the input CSV file containing defendant names.
input_csv_path = os.path.join(project_root, "api/data/06_defendant_summary_input.csv")

# Path to the main web scraping script that will be executed.
scraper_script_path = os.path.join(project_root, "api/scripts/06_defendant_summary.py")

# Path to the folder where the output Word documents will be saved.
output_word_folder = os.path.join(project_root, "api/data/06_defendant_summary_output_docs")

# --- CHANGE IS HERE ---
# Path to the Python interpreter.
# Instead of a hardcoded path, we use "python". This tells the system to use
# the Python interpreter from the currently active virtual environment, which
# is much more reliable and portable.
python_executable = "python"


def run_scraper():
    """
    Executes the web scraping process locally.

    This function reads defendant information from a predefined CSV file,
    runs the main scraping script as a separate process, and saves the
    results to a timestamped Word document in the output folder.
    """
    print("--- Starting Local Defendant Summary Process ---")

    # 1. Validate that the input file exists before starting.
    if not os.path.isfile(input_csv_path):
        print(f"\nERROR: Input file not found at the specified path.")
        print(f"Please create the file: {input_csv_path}")
        print("The file should contain columns: 'firstName', 'lastName', and optionally 'middleName' and 'yearOfBirth'.")
        return  # Exit the function if the file doesn't exist.

    print(f"\n[INFO] Reading defendant names from: {input_csv_path}")

    # 2. Prepare the output file path with a unique timestamp.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_word_path = os.path.join(output_word_folder, f"defendant_summary_{timestamp}.docx")

    # Ensure the output directory exists. Create it if it doesn't.
    os.makedirs(output_word_folder, exist_ok=True)
    print(f"[INFO] Output will be saved to: {output_word_path}")

    # 3. Execute the scraper script using a subprocess.
    print("\n[INFO] Launching the web scraping script...")
    print("-" * 50)
    try:
        # The command to run: python /path/to/scraper.py /path/to/output.docx
        # We pass the desired output path as a command-line argument to the scraper script.
        command = [python_executable, scraper_script_path, output_word_path]
        
        # 'check=True' will raise a CalledProcessError if the script returns a non-zero exit code (i.e., if it fails).
        subprocess.run(command, check=True)
        
        print("-" * 50)
        print("[SUCCESS] Scraping script finished execution.")

    except FileNotFoundError:
        # This error is now less likely but kept as a safeguard.
        print(f"\n[ERROR] Could not find the command '{python_executable}'.")
        print("Please ensure your virtual environment is active and Python is in your PATH.")
        return
        
    except subprocess.CalledProcessError as e:
        # This block catches errors from within the scraper script itself.
        print(f"\n[ERROR] The scraping script failed with an error.")
        print(f"Error details: {e}")
        return
        
    except Exception as e:
        # Catch any other unexpected errors during the subprocess execution.
        print(f"\n[ERROR] An unexpected error occurred while trying to run the scraper: {e}")
        return

    # 4. Verify that the output document was created.
    print("\n[INFO] Verifying output...")
    time.sleep(1)  # Give the filesystem a moment to catch up.

    if os.path.isfile(output_word_path) and os.path.getsize(output_word_path) > 0:
        print(f"[SUCCESS] The defendant summary document was created successfully!")
        print(f"Location: {output_word_path}")
    else:
        print(f"[WARNING] The output document was not found or is empty.")
        print("Please check the logs from the scraping script for errors.")

    print("\n--- Process Complete ---")


if __name__ == "__main__":
    # When this script is run directly, it calls the main function.
    run_scraper()