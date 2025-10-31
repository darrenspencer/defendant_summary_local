import sys
import os
import time
import pandas as pd
import logging
import json
import re
import shutil
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.webdriver.support.ui import Select
from bs4 import BeautifulSoup
import datetime
from selenium.webdriver.chrome.options import Options
import uuid

# Define Chrome options globally, so they can be configured in one place.
chrome_options = Options()
# chrome_options.add_argument("--headless=new")
chrome_options.add_argument("--no-sandbox")
chrome_options.add_argument("--disable-dev-shm-usage")
chrome_options.add_argument("--disable-gpu")
chrome_options.add_argument("--remote-debugging-port=9222")
chrome_options.add_argument("--disable-software-rasterizer")
chrome_options.add_argument("--disable-extensions")
chrome_options.add_argument("--window-size=1920x1080")

# Add the project root directory to the system path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
if project_root not in sys.path:
    sys.path.append(project_root)

from api.scripts.data_extraction_defendant_summary import extract_case_details, extract_prosecuting_attorney_and_year_of_birth
# We no longer need chromedriver_path from config
from api.scripts.config import url
from api.scripts.create_word_doc_defendant_summary import create_word_document

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('defendant_summary.log'),
        logging.StreamHandler()
    ]
)

def format_sentence_details(sentences, programs):
    """Format sentence and program details into strings."""
    sentence_details = []
    for sentence in sentences:
        details = []
        if sentence.get('Description'):
            details.append(sentence['Description'])
        
        # Add Length or Fine
        if sentence.get('Length'):
            details.append(sentence['Length'])
        elif sentence.get('Fine'):
            details.append(f"Fine: {sentence['Fine']}")
            
        if sentence.get('Text'):
            details.append(sentence['Text'])
            
        # Add dates
        dates = []
        if sentence.get('Start Date'):
            dates.append(f"Start date: {sentence['Start Date']}")
        if sentence.get('End Date'):
            dates.append(f"End date: {sentence['End Date']}")
            
        if dates:
            details.append('; '.join(dates))
            
        if details:
            sentence_details.append(" - ".join(details))
    
    program_details = []
    for program in programs:
        details = []
        if program.get('Facility Name'):
            details.append(program['Facility Name'])
        if program.get('Classification'):
            details.append(program['Classification'])
        if program.get('Assigned Length'):
            details.append(program['Assigned Length'])
            
        # Add dates
        dates = []
        if program.get('Start Date'):
            dates.append(f"Start date: {program['Start Date']}")
        if program.get('End Date'):
            dates.append(f"End date: {program['End Date']}")
            
        if dates:
            details.append('; '.join(dates))
            
        if program.get('Outcome'):
            details.append(program['Outcome'])
            
        if details:
            program_details.append(" - ".join(details))
    
    return {
        'sentences': sentence_details,
        'programs': program_details
    }

def process_case(driver, case_number, case_url, person_info, display_name):
    logging.info(f"Processing case {case_number}")
    logging.info(f"Person info: {json.dumps(person_info)}")
    
    result = extract_case_details(driver, case_url)
    if not result:
        logging.info("No result from extract_case_details")
        return None

    # Unpack the values returned by extract_case_details
    location, disposition, date_of_disposition, person_name, charges_list, \
    bond_type, bond_date, bond_amount, failure_to_appear_dates, \
    notice_of_bond_violation_dates, probation_violation_dates, sentence_list, \
    program_list, prosecuting_attorney, year_of_birth, all_bonds, displayed_name, \
    scheduled_for_entry, most_recent_date, most_recent_entry, potential_open_warrants = result
    
    # Extract filing date from case header
    filing_date = ""
    try:
        # Look for "Date Filed" in the case header
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        case_header = soup.find(id="caseHeaderDataContainer")
        if case_header:
            for div in case_header.find_all("div", class_="odd"):
                if div.find("strong") and "Date Filed" in div.find("strong").text:
                    value_div = div.find_next_sibling("div", class_="even")
                    if value_div:
                        filing_date = value_div.get_text(strip=True)
                        logging.info(f"Found filing date: {filing_date}")
                        break
    except Exception as e:
        logging.error(f"Error extracting filing date: {str(e)}")
    
    # Extract filing year from case number if no filing date found
    filing_year = ""
    if not filing_date:
        match = re.match(r'(\d{2})[A-Z]+', case_number)
        if match:
            year_prefix = match.group(1)
            # Convert two-digit year to four-digit year
            century = "19" if int(year_prefix) >= 90 else "20"
            filing_year = f"{century}{year_prefix}"
            logging.info(f"Extracted filing year from case number: {filing_year}")

    logging.info(f"Raw charges list: {json.dumps(charges_list, indent=2)}")

    # Format charges with their associated sentences and programs
    formatted_charges = []
    for i, charge in enumerate(charges_list, 1):
        charge_info = {
            'charge_number': i,
            'description': charge['description'],
            'sentences': charge.get('sentences', []),
            'programs': charge.get('programs', [])
        }
        formatted_charges.append(charge_info)
        logging.info(f"Formatted charge {i}: {json.dumps(charge_info, indent=2)}")

    result_dict = {
        'FirstName': person_info['firstName'],
        'MiddleName': person_info.get('middleName', ''),
        'LastName': person_info['lastName'],
        'DisplayedName': display_name,
        'CaseNumber': case_number,
        'CaseLink': case_url,
        'Location': location,
        'Disposition': disposition,
        'DateOfDisposition': date_of_disposition,
        'PersonName': person_name,
        'Charges': formatted_charges,
        'BondType': bond_type,
        'BondDate': bond_date,
        'BondAmount': bond_amount,
        'AllBonds': all_bonds,
        'FailureToAppearIssued': failure_to_appear_dates,
        'NoticeOfBondViolation': notice_of_bond_violation_dates,
        'ProbationViolationFiled': probation_violation_dates,
        'SentenceDetails': [],
        'ProgramDetails': [],
        'ProsecutingAttorney': prosecuting_attorney,
        'YearOfBirth': year_of_birth,
        'ScheduledForEntry': scheduled_for_entry,
        'MostRecentDate': most_recent_date,
        'MostRecentEntry': most_recent_entry,
        'FilingYear': filing_year,
        'FilingDate': filing_date,
        'PotentialOpenWarrants': potential_open_warrants  # NEW
    }
    
    logging.info("Successfully created result dictionary")
    return result_dict

def wait_for_search_results(driver, timeout=120, retry_interval=10):
    """
    Wait for search results with retry logic.
    Returns True if results found, False if timeout reached.
    """
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            rows = driver.find_elements(By.XPATH, "//table[@id='nameSearchResult']//tbody//tr")
            content = driver.page_source
            if 'dataTables_empty' not in content or len(rows) > 1:
                logging.info("Valid search results found")
                return True
            logging.info(f"No valid results yet, waiting {retry_interval} seconds...")
            time.sleep(retry_interval)
        except Exception as e:
            logging.warning(f"Error checking results: {e}")
            time.sleep(retry_interval)
    
    logging.warning("Timeout reached waiting for valid search results")
    return False

def search_cases(driver, person_info, use_middle_name=True):
    """
    Search for cases using person's name without year restriction and handle pagination.
    """
    logging.info(f"Navigating to {url}")
    driver.get(url)
    
    logging.info("Waiting for firstName field")
    try:
        WebDriverWait(driver, 20).until(  # Increased timeout
            EC.presence_of_element_located((By.ID, "firstName"))
        )
    except Exception as e:
        logging.error(f"Error waiting for firstName: {str(e)}")
        logging.error(f"Current URL: {driver.current_url}")
        logging.error(f"Page source: {driver.page_source[:500]}")
        raise

    middle_name = person_info.get('middleName') if isinstance(person_info.get('middleName'), str) else ''
    logging.info(f"Searching for: First={person_info['firstName']}, Middle={'None' if not middle_name else middle_name}, Last={person_info['lastName']}")

    # Enter search criteria
    logging.info("Entering search criteria")
    driver.find_element(By.ID, "firstName").send_keys(person_info['firstName'])
    if use_middle_name and middle_name:
        driver.find_element(By.ID, "middleName").send_keys(middle_name)
    driver.find_element(By.ID, "lastName").send_keys(person_info['lastName'])

    # Select Criminal case type
    logging.info("Selecting Criminal case type")
    case_type_select = driver.find_element(By.ID, "caseType")
    for option in case_type_select.find_elements(By.TAG_NAME, 'option'):
        if option.text.strip() == 'Criminal':
            option.click()
            logging.info("Criminal option selected")
            break

    logging.info("Clicking search button")
    driver.find_element(By.ID, "findButton").click()
    logging.info("Search button clicked")

    # Wait for results with retry logic
    if not wait_for_search_results(driver):
        logging.error("Failed to get search results after retries")
        return []

    time.sleep(2)
    
    # Try to set results per page to 100
    try:
        logging.info("Attempting to set results per page to 100")
        results_length_element = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.NAME, "nameSearchResult_length"))
        )
        Select(results_length_element).select_by_value("100")
        logging.info("Selected '100' in results per page dropdown")
        time.sleep(2)  # Wait for table to refresh
    except Exception as e:
        logging.warning(f"Failed to set results per page to 100: {e}")

    # Dictionary to group cases by displayed name
    grouped_results = {}
    current_display_name = None

    while True:
        # Extract current page results
        try:
            logging.info("Extracting results from current page")
            rows = driver.find_elements(By.XPATH, "//table[@id='nameSearchResult']//tbody//tr")
            logging.info(f"Found {len(rows)} rows on current page")
            
            for idx, row in enumerate(rows, 1):
                logging.info(f"\nAnalyzing row {idx}:")
                try:
                    logging.info(f"Row class: {row.get_attribute('class')}")
                    logging.info(f"Row HTML: {row.get_attribute('innerHTML')}")
                    if 'group' in row.get_attribute("class"):
                        header_text = row.find_element(By.TAG_NAME, "th").text.strip()
                        logging.info(f"Group header found: {header_text}")
                        current_display_name = header_text
                        # Initialize group if not exists
                        if current_display_name not in grouped_results:
                            grouped_results[current_display_name] = []
                        continue

                    try:
                        case_link = row.find_element(By.CLASS_NAME, "stretched-link")
                        case_number = case_link.text.strip()
                        case_url = case_link.get_attribute("href")
                        if current_display_name:
                            # Add case to the current group
                            grouped_results[current_display_name].append((case_number, case_url))
                            logging.info(f"Added case: {case_number} for {current_display_name}")
                        else:
                            logging.warning(f"Found case {case_number} but no display name available")
                    except NoSuchElementException:
                        logging.warning(f"No case link found in row {idx}")
                        logging.info(f"Row content: {row.text}")
                except Exception as e:
                    logging.error(f"Error processing row {idx}: {str(e)}")

        except NoSuchElementException:
            logging.info("No more results found")
            break

        # Check for next page button
        try:
            next_button = driver.find_element(By.ID, "nameSearchResult_next")
            if 'disabled' in next_button.get_attribute("class"):
                logging.info("No more pages available")
                break
            
            logging.info("Moving to next page")
            driver.execute_script("arguments[0].scrollIntoView();", next_button)
            time.sleep(1)
            driver.execute_script("arguments[0].click();", next_button)
            time.sleep(3)
            logging.info("Moved to next page")
            
        except Exception as e:
            logging.warning(f"Error navigating to next page: {e}")
            break

    if not grouped_results and use_middle_name and middle_name and len(middle_name) == 1:
        logging.info("No valid results with middle initial, retrying without it")
        return search_cases(driver, person_info, use_middle_name=False)

    return grouped_results

def get_birth_year_for_case(driver, case_url):
    """Quickly navigates to a case and scrapes only the birth year."""
    try:
        driver.get(case_url)
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "partyTabLink"))
        ).click()
        time.sleep(1)
        # Re-use the function from the data extraction module
        _, year_of_birth = extract_prosecuting_attorney_and_year_of_birth(driver)
        return year_of_birth
    except Exception as e:
        logging.error(f"Could not extract birth year for {case_url}: {e}")
        return "Not found"

def automate_courts_search(csv_file, output_word_path):
    """
    Main function to automate court searches and generate reports.
    """
    logging.info(f"Starting court search automation with file: {csv_file}")
    
    # Create output directory if it doesn't exist
    output_dir = os.path.dirname(output_word_path)
    os.makedirs(output_dir, exist_ok=True)
    
    driver = None
    safe_profile_dir = None
    try:
        safe_profile_dir = f"/tmp/profile_{uuid.uuid4()}"
        os.makedirs(safe_profile_dir, exist_ok=True)
        chrome_options.add_argument(f"--user-data-dir={safe_profile_dir}")

        logging.info("Initializing Chrome driver with automatic driver management...")
        driver = webdriver.Chrome(options=chrome_options)
        logging.info("Chrome driver initialized successfully.")

        df = pd.read_csv(csv_file)
        results = []

        for _, person in df.iterrows():
            person_info = person.to_dict()
            logging.info(f"\nProcessing search for {person_info['firstName']} {person_info['lastName']}")
            
            expected_year = person_info.get('yearOfBirth')
            if expected_year and not pd.isna(expected_year):
                try:
                    # Standardize expected year to string for comparison
                    expected_year = str(int(float(str(expected_year))))
                    logging.info(f"User provided birth year: {expected_year}")
                except (ValueError, TypeError):
                    expected_year = None
            else:
                expected_year = None

            grouped_cases = search_cases(driver, person_info)
            if not grouped_cases:
                logging.warning("Search returned no results.")
                continue

            person_level_results = []
            initial_match_found = False

            # === PASS 1 & 2: COMBINED LOGIC ===
            for display_name, cases in grouped_cases.items():
                logging.info(f"Analyzing group '{display_name}' with {len(cases)} cases.")
                
                # --- Refined Preliminary Check ---
                presumed_birth_year = "Not found"
                for case_number, case_url in cases:
                    logging.info(f"Quick check for DOB on case {case_number}...")
                    year = get_birth_year_for_case(driver, case_url)
                    if year != "Not found":
                        presumed_birth_year = year
                        logging.info(f"Found presumed DOB for group: {presumed_birth_year}")
                        break # Stop after finding the first valid one
                
                # --- Initial Group-Level Decision ---
                # This group is a candidate for deep scraping if no year was expected,
                # or if the presumed year matches the expected year.
                is_candidate_group = not expected_year or (presumed_birth_year == expected_year)

                if is_candidate_group:
                    initial_match_found = True
                    logging.info(f"Group '{display_name}' is a candidate. Proceeding to per-case verification.")
                    
                    # --- Per-Case Filtering and Deep Scrape ---
                    for case_number, case_url in cases:
                        case_data = process_case(driver, case_number, case_url, person_info, display_name)
                        
                        if not case_data:
                            continue

                        # Final verification before adding to results
                        scraped_birth_year = case_data.get('YearOfBirth', "Not found")
                        
                        # Add case if (A) no year was expected OR (B) the case's year matches
                        if not expected_year or scraped_birth_year == expected_year:
                            person_level_results.append(case_data)
                            logging.info(f"OK: Case {case_number} (DOB: {scraped_birth_year}) added to results.")
                        else:
                            logging.warning(f"SKIPPED: Case {case_number} (DOB: {scraped_birth_year}) excluded due to birth year mismatch (expected {expected_year}).")
                else:
                    logging.info(f"Group '{display_name}' (Presumed DOB: {presumed_birth_year}) does not match expected DOB {expected_year}. Skipping group.")

            # === PASS 3: CONDITIONAL EXHAUSTIVE SEARCH ===
            if not initial_match_found and expected_year:
                total_cases = sum(len(c) for c in grouped_cases.values())
                EXHAUSTIVE_SEARCH_THRESHOLD = 50

                logging.warning(f"No initial group match found for DOB {expected_year}.")
                if total_cases < EXHAUSTIVE_SEARCH_THRESHOLD:
                    logging.info(f"Total cases ({total_cases}) is below threshold ({EXHAUSTIVE_SEARCH_THRESHOLD}). Starting exhaustive per-case search.")
                    for display_name, cases in grouped_cases.items():
                        for case_number, case_url in cases:
                            # In exhaustive mode, we process first, then check.
                            case_data = process_case(driver, case_number, case_url, person_info, display_name)
                            if case_data and case_data.get('YearOfBirth') == expected_year:
                                person_level_results.append(case_data)
                                logging.info(f"OK (Exhaustive): Found matching case {case_number} (DOB: {case_data.get('YearOfBirth')}).")
                else:
                    logging.warning(f"Skipping exhaustive search because total cases ({total_cases}) exceeds threshold.")

            results.extend(person_level_results)

        # --- FINAL REPORT GENERATION ---
        logging.info(f"Total results collected: {len(results)}")
        if results:
            base_name = os.path.splitext(output_word_path)[0]
            csv_output_file = f"{base_name}.csv"
            
            results_df = pd.DataFrame(results)
            results_df.to_csv(csv_output_file, index=False)
            logging.info(f"Results saved to {csv_output_file}")

            create_word_document(csv_output_file, output_word_path)
            
            # File existence check
            if os.path.isfile(output_word_path) and os.path.getsize(output_word_path) > 0:
                logging.info(f"Word document successfully created at {output_word_path}")
            else:
                logging.error(f"Failed to create Word document at {output_word_path}")
        else:
            logging.warning("No results found to process")

    except Exception as e:
        logging.error(f"Error during court search: {str(e)}", exc_info=True)
    finally:
        if driver:
            driver.quit()
            logging.info("Browser closed")
        if safe_profile_dir and os.path.exists(safe_profile_dir):
            shutil.rmtree(safe_profile_dir)
            logging.info(f"Temporary profile directory {safe_profile_dir} removed.")


if __name__ == "__main__":
    input_csv = os.path.join(project_root, "api/data/06_defendant_summary_input.csv")
    
    if len(sys.argv) > 1:
        output_word_path = sys.argv[1]
    else:
        output_dir = os.path.join(project_root, "api/data/06_defendant_summary_output_docs")
        output_word_path = os.path.join(output_dir, "defendant_summary.docx")
    
    automate_courts_search(input_csv, output_word_path)
    print(f"Document saved to: {output_word_path}")