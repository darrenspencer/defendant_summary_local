import sys
import os
import time
import logging
import datetime
import re
import json
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
from api.scripts.bond_extraction import BondExtractor

# Add the project root directory to the system path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
if project_root not in sys.path:
    sys.path.append(project_root)

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def format_date(date_str):
    """Format date string to MM/DD/YYYY."""
    if not date_str:
        return ""
    try:
        date_obj = datetime.datetime.strptime(date_str, "%m/%d/%Y")
        return date_obj.strftime("%m/%d/%Y")
    except ValueError:
        try:
            date_obj = datetime.datetime.strptime(date_str, "%B %d, %Y")
            return date_obj.strftime("%m/%d/%Y")
        except ValueError:
            return date_str

def extract_case_header_info(soup):
    """Extract location, disposition, and date of disposition from case header."""
    try:
        case_header = soup.find(id="caseHeaderDataContainer")
        if not case_header:
            return '', '', ''

        location = ''
        disposition = ''
        date_of_disposition = ''

        # Find all strong tags and their corresponding values
        for strong_tag in case_header.find_all('strong'):
            label = strong_tag.get_text(strip=True)
            value_div = strong_tag.parent.find_next_sibling('div', class_='even')
            
            if not value_div:
                continue
                
            value = value_div.get_text(strip=True)
            
            if label == 'Location':
                location = value
            elif label == 'Disposition':
                disposition = value
            elif label == 'Date of Disposition':
                date_of_disposition = format_date(value)

        return location, disposition, date_of_disposition

    except Exception as e:
        logging.error(f"Error extracting case header info: {str(e)}")
        return '', '', ''

def extract_person_name(case_header):
    """Extract person name from case header."""
    try:
        case_id_desc_panel = case_header.find(id="caseIdDescPanel")
        if case_id_desc_panel:
            case_title = case_id_desc_panel.get_text(strip=True)
            person_name = " ".join(case_title.split(" - ")[-1].split()[2:])
            if " (" in person_name:
                person_name = person_name.split(" (")[0]
            return person_name
    except Exception as e:
        logging.error(f"Error extracting person name: {str(e)}")
    return ""

def extract_charges_data(driver):
    """Extract charges data from the charges tab."""
    try:
        logging.info("\n=== Starting Charge Extraction ===")
        driver.find_element(By.ID, "chargesTabLink").click()
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "actualChargesData"))
        )
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, 'html.parser')
        charges_data = soup.find(id="actualChargesData")
        charges_list = []

        if charges_data:
            # Find top-level charge cards
            charge_cards = charges_data.find_all(class_="card card_sub_info", recursive=False)
            logging.info(f"Found {len(charge_cards)} charge cards")
            
            for idx, charge_card in enumerate(charge_cards, 1):
                logging.info(f"\n--- Processing Charge {idx} ---")
                
                # Initialize charge info with default values
                charge_info = {
                    'charge_number': idx,
                    'description': '',
                    'sentences': [],
                    'programs': []
                }
                
                # Extract description and date
                desc_div = charge_card.find("div", string=lambda x: x and "Description" in x)
                if desc_div:
                    desc_value_div = desc_div.find_next_sibling("div", class_="even")
                    if desc_value_div:
                        description = desc_value_div.get_text(strip=True)
                        main_desc = description.split('\n')[0].strip()
                        classification = None
                        
                        italic_text = desc_value_div.find('i')
                        if italic_text:
                            italic_content = italic_text.get_text(strip=True)
                            for class_type in ["Felony", "Misdemeanor", "Infraction", "Ordinance"]:
                                if class_type in italic_content:
                                    classification = class_type
                                    break
                        
                        final_description = f"{main_desc} - {classification}" if classification else main_desc
                        charge_info['description'] = final_description
                        logging.info(f"Description: {final_description}")
                
                # Add date to description if present
                date_div = charge_card.find("div", string=lambda x: x and "Date" in x)
                if date_div:
                    date_value_div = date_div.find_next_sibling("div", class_="even")
                    if date_value_div:
                        charge_date = format_date(date_value_div.get_text(strip=True))
                        if charge_date:
                            charge_info['description'] += f" [{charge_date}]"
                            logging.info(f"Added date: {charge_date}")

                # Find sentence section
                logging.info("Looking for sentence section")
                sentence_sections = charge_card.find_all("div", {"class": "card card_sub_info"})
                
                for section in sentence_sections:
                    # Check if it's a sentence section
                    sentence_title = section.find("span", class_="sentenceTitle")
                    if sentence_title and ("Sentence" in sentence_title.get_text() or "Status" in sentence_title.get_text()):
                        logging.info("Found sentence section")
                        sentences = extract_sentence_data(section)
                        if sentences:
                            charge_info['sentences'] = sentences
                            logging.info(f"Added sentences: {sentences}")
                        
                        # Look for program section within this sentence section
                        program_section = section.find("div", {"class": "card card_sub_info"})
                        if program_section:
                            program_title = program_section.find("span", class_="programTitle")
                            if program_title and "Program Info" in program_title.get_text():
                                logging.info("Found program section")
                                programs = extract_program_data(program_section)
                                if programs:
                                    charge_info['programs'] = programs
                                    logging.info(f"Added programs: {programs}")
                
                charges_list.append(charge_info)
                logging.info(f"Completed charge {idx}: {json.dumps(charge_info, indent=2)}")

        return charges_list

    except Exception as e:
        logging.error(f"Error extracting charges data: {str(e)}")
        return []

def extract_sentence_data(card):
    """Extract sentence information from a charge card."""
    logging.info("\n=== Starting Sentence Extraction ===")
    sentences = []
    
    try:
        # Debug the input
        logging.info(f"Card HTML: {card.prettify()}")
        
        # Find all rows in the card body
        card_body = card.find("div", class_="card-body g_cardBody")
        if not card_body:
            logging.info("No card body found")
            return sentences
            
        logging.info("Found card body")
        
        # Process main data rows
        rows = card_body.find_all("div", class_="row", recursive=False)
        logging.info(f"Found {len(rows)} rows")
        
        sentence_info = {}
        for row in rows:
            label_divs = row.find_all("div", class_="odd")
            for label_div in label_divs:
                label = label_div.find("strong")
                if not label:
                    continue
                    
                label_text = label.get_text(strip=True)
                value_div = label_div.find_next_sibling("div", class_="even")
                
                if value_div:
                    value = value_div.get_text(strip=True)
                    logging.info(f"Found field - {label_text}: {value}")
                    
                    if label_text in ["Description", "Text"]:
                        sentence_info[label_text] = value
                    elif label_text == "Length":
                        sentence_info["Length"] = value
                    elif label_text == "Start Date":
                        sentence_info["Start Date"] = format_date(value)
                    elif label_text == "End Date":
                        sentence_info["End Date"] = format_date(value)
        
        if sentence_info:
            # Format sentence information
            parts = []
            if sentence_info.get("Description"):
                parts.append(sentence_info["Description"])
            if sentence_info.get("Length"):
                parts.append(sentence_info["Length"])
            if sentence_info.get("Text"):
                parts.append(sentence_info["Text"])
                
            dates = []
            if sentence_info.get("Start Date"):
                dates.append(f"Start date: {sentence_info['Start Date']}")
            if sentence_info.get("End Date"):
                dates.append(f"End date: {sentence_info['End Date']}")
            if dates:
                parts.append("; ".join(dates))
            
            if parts:
                formatted = " - ".join(parts)
                sentences.append(formatted)
                logging.info(f"Added sentence: {formatted}")
        
    except Exception as e:
        logging.error(f"Error in sentence extraction: {str(e)}", exc_info=True)
    
    logging.info(f"Returning {len(sentences)} sentences")
    return sentences

def extract_program_data(card):
    """Extract program information from a program card."""
    logging.info("\n=== Starting Program Extraction ===")
    programs = []
    
    try:
        # Debug the input
        logging.info(f"Card HTML: {card.prettify()}")
        
        # Find program body
        program_body = card.find("div", class_="card-body g_cardBody")
        if not program_body:
            logging.info("No program body found")
            return programs
            
        logging.info("Found program body")
        
        program_info = {}
        rows = program_body.find_all("div", class_="row")
        logging.info(f"Found {len(rows)} program rows")
        
        for row in rows:
            for label_div in row.find_all("div", class_="odd"):
                label = label_div.find("strong")
                if not label:
                    continue
                
                label_text = label.get_text(strip=True)
                value_div = label_div.find_next_sibling("div", class_="even")
                
                if value_div:
                    value = value_div.get_text(strip=True)
                    logging.info(f"Found program field - {label_text}: {value}")
                    
                    if label_text in ["Facility Name", "Classification", "Assigned Length", "Outcome"]:
                        program_info[label_text] = value
                    elif label_text == "Start Date":
                        program_info["Start Date"] = format_date(value)
                    elif label_text == "End Date":
                        program_info["End Date"] = format_date(value)
        
        if program_info:
            parts = []
            if program_info.get("Facility Name"):
                parts.append(program_info["Facility Name"])
            if program_info.get("Classification"):
                parts.append(program_info["Classification"])
            if program_info.get("Assigned Length"):
                parts.append(program_info["Assigned Length"])
                
            dates = []
            if program_info.get("Start Date"):
                dates.append(f"Start date: {program_info['Start Date']}")
            if program_info.get("End Date"):
                dates.append(f"End date: {program_info['End Date']}")
            if dates:
                parts.append("; ".join(dates))
                
            if program_info.get("Outcome"):
                parts.append(program_info["Outcome"])
            
            if parts:
                formatted = " - ".join(parts)
                programs.append(formatted)
                logging.info(f"Added program: {formatted}")
    
    except Exception as e:
        logging.error(f"Error in program extraction: {str(e)}", exc_info=True)
    
    logging.info(f"Returning {len(programs)} programs")
    return programs

def extract_case_details(driver, case_url):
    """Main function to extract all case details."""
    logging.info(f"\n{'='*50}\nProcessing case URL: {case_url}\n{'='*50}")
    
    try:
        driver.get(case_url)
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "keyValueSection"))
        )
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, 'html.parser')
        logging.info("Page loaded and parsed with BeautifulSoup")

        # Extract displayed name from case header
        displayed_name = ""
        case_header = soup.find(id="caseHeaderDataContainer")
        if case_header:
            case_style = case_header.find(string=lambda text: text and "Style of Case:" in text)
            if case_style:
                style_div = case_style.find_parent("div")
                if style_div:
                    value_div = style_div.find_next_sibling("div", class_="even")
                    if value_div:
                        full_style = value_div.get_text(strip=True)
                        # Extract name from style (usually in format "ST V NAME")
                        if " V " in full_style:
                            displayed_name = full_style.split(" V ")[-1].strip()

        # Click on Charges tab and wait for content
        try:
            driver.find_element(By.ID, "chargesTabLink").click()
            WebDriverWait(driver, 10).until(
                EC.presence_of_element_located((By.ID, "actualChargesData"))
            )
            time.sleep(2)
            soup = BeautifulSoup(driver.page_source, 'html.parser')
            logging.info("Charges tab clicked and content loaded")
        except Exception as e:
            logging.error(f"Error accessing charges tab: {str(e)}")
            return None

        # Extract all the required information
        location, disposition, date_of_disposition = extract_case_header_info(soup)
        logging.info(f"Header info - Location: {location}, Disposition: {disposition}, Date: {date_of_disposition}")
        
        case_header = soup.find(id="caseHeaderDataContainer")
        person_name = extract_person_name(case_header)
        logging.info(f"Person name: {person_name}")

        # Extract charges with their associated sentences and programs
        charges_list = extract_charges_data(driver)
        logging.info(f"Extracted {len(charges_list)} charges")

        # Extract docket information
        bond_info = extract_docket_data(driver)
        bond_type, bond_date, bond_amount = bond_info['bond']
        all_bonds = bond_info['all_bonds']
        failure_to_appear_dates = bond_info['fta_dates']
        notice_of_bond_violation_dates = bond_info['bond_violation_dates']
        probation_violation_dates = bond_info['probation_violation_dates']
        potential_open_warrants = bond_info['potential_open_warrants'] # NEW
        
        # New fields
        scheduled_for_entry = bond_info['scheduled_for_entry']
        most_recent_date = bond_info['most_recent_date']
        most_recent_entry = bond_info['most_recent_entry']

        prosecuting_attorney, year_of_birth = extract_prosecuting_attorney_and_year_of_birth(driver)

        # For backward compatibility, create flattened lists of sentences and programs
        all_sentences = []
        all_programs = []
        for charge in charges_list:
            all_sentences.extend(charge.get('sentences', []))
            all_programs.extend(charge.get('programs', []))

        return (location, disposition, date_of_disposition,
                person_name, charges_list, bond_type, bond_date, bond_amount,
                failure_to_appear_dates, notice_of_bond_violation_dates,
                probation_violation_dates, all_sentences, all_programs,
                prosecuting_attorney, year_of_birth, all_bonds, displayed_name,
                scheduled_for_entry, most_recent_date, most_recent_entry,
                potential_open_warrants) # ADDED new field

    except Exception as e:
        logging.error(f"Error in extract_case_details: {str(e)}", exc_info=True)
        return None

def extract_docket_data(driver):
    """Extract docket information."""
    try:
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "docketTabLink"))
        ).click()
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, 'html.parser')
        docket_data = soup.find(id="dockets") or soup.find(id="docketTab")

        # Initialize bond extractor
        bond_extractor = BondExtractor()
        
        # Initialize empty lists and variables
        fta_dates = []
        bond_violation_dates = []
        probation_violation_dates = []
        potential_open_warrants = []

        if docket_data:
            # Extract all bond entries
            all_bond_entries = bond_extractor.extract_all_bond_entries(docket_data)
            
            # Get most recent bond info for backward compatibility
            bond_type, bond_date, bond_amount, revoked, revoked_date = bond_extractor.extract_bond_details(docket_data)
            
            # Extract most recent entry
            most_recent_date, most_recent_entry = bond_extractor.extract_most_recent_entry(docket_data)
            
            # Extract scheduled for entry
            scheduled_for_entry = bond_extractor.extract_scheduled_for_entry(docket_data)
            
            # If bond was revoked, add to bond violation dates
            if revoked and revoked_date:
                bond_violation_dates.append(revoked_date)
            
            rows = docket_data.find_all("tr")

            # --- Combined Loop for Warrants, FTAs, and Violations ---
            warrant_check_active = True
            current_date = None
            
            # Keywords for FTA matching
            FTA_TITLE_KEYWORDS = ["FAILURE TO APPEAR", "WARRANT ISSD FAILURE TO APPEAR", "FTA", "FAILED TO APPEAR"]
            FTA_DETAIL_KEYWORDS = ["FTA", "FAILURE TO APPEAR", "FAILED TO APPEAR", "WARRANT ISSD FAILURE TO APPEAR"]

            for row in rows:
                if 'dateSeparator' in row.get('class', []):
                    date_th = row.find("th")
                    if date_th:
                        current_date = date_th.get_text(strip=True)
                    continue

                if not current_date:
                    continue

                content_cell = row.find("td", attrs={"style": lambda x: x and "width:93%" in x})
                if not content_cell:
                    continue
                
                # --- Open Warrant Check (runs until a warrant event is found) ---
                if warrant_check_active:
                    # Check the entire text of the cell, not just the bolded part.
                    full_cell_text_upper = content_cell.get_text(strip=True).upper()
                    
                    # Check for resolved status first, as some entries might mention both.
                    is_resolved = "WARRANT SERVED" in full_cell_text_upper or "WARRANT RECALLED/WITHDRAWN" in full_cell_text_upper or "Bond-Released on Own Recog" in full_cell_text_upper or "Defendant Sentenced" in full_cell_text_upper or "Bond-Surety Bond Posted" in full_cell_text_upper or "Bndover Circ-Waive Prel Hrng" in full_cell_text_upper
                    is_issued = "WARRANT ISSUED" in full_cell_text_upper or "WARRANT ISSD" in full_cell_text_upper or "WARRANT ISSD FAILURE TO APPEAR" in full_cell_text_upper
                    
                    if is_resolved:
                        warrant_check_active = False # Found resolution, stop warrant check.
                    elif is_issued:
                        potential_open_warrants.append({
                            'date': current_date,
                            'entry': content_cell.get_text(strip=True)
                        })
                        warrant_check_active = False # Found issuance, stop warrant check.

                # --- FTA and Violation Checks (run for all rows) ---
                # This check requires bold text, so we conditionally perform it.
                first_bold = content_cell.find('b')
                if first_bold:
                    bold_text = first_bold.get_text(strip=True).upper()
                    full_cell_text_for_fta = content_cell.get_text(strip=True).upper()
                    
                    is_fta = False
                    if any(keyword in bold_text for keyword in FTA_TITLE_KEYWORDS):
                        is_fta = True
                    elif "WARRANT ISSUED" in bold_text:
                        if any(keyword in full_cell_text_for_fta for keyword in FTA_DETAIL_KEYWORDS):
                            is_fta = True
                    
                    if is_fta:
                        fta_dates.append(current_date)
                    elif any(keyword in bold_text for keyword in ["NOTICE OF BOND VIOLATION", "MOTION TO REVOKE BOND", "BOND REVOKED", "BOND VIOLATION", "VIOLATION OF BOND", "MOTION FOR BOND REVOCATION"]):
                        bond_violation_dates.append(current_date)
                    elif any(keyword in bold_text for keyword in ["PROBATION VIOLATION FILED", "VIOLATION OF PROBATION", "PROB VIOL", "P.V.", "MOTION TO REVOKE PROBATION"]):
                        probation_violation_dates.append(current_date)

        return {
            'bond': (bond_type, bond_date, bond_amount),
            'all_bonds': all_bond_entries,
            'fta_dates': '; '.join(sorted(set(fta_dates), reverse=True)),
            'bond_violation_dates': '; '.join(sorted(set(bond_violation_dates), reverse=True)),
            'probation_violation_dates': '; '.join(sorted(set(probation_violation_dates), reverse=True)),
            'scheduled_for_entry': scheduled_for_entry,
            'most_recent_date': most_recent_date,
            'most_recent_entry': most_recent_entry,
            'potential_open_warrants': potential_open_warrants
        }

    except Exception as e:
        print(f"Error in extract_docket_data: {str(e)}")
        return {
            'bond': ('', '', ''),
            'all_bonds': [],
            'fta_dates': '',
            'bond_violation_dates': '',
            'probation_violation_dates': '',
            'scheduled_for_entry': '',
            'most_recent_date': '',
            'most_recent_entry': '',
            'potential_open_warrants': []
        }

def extract_prosecuting_attorney_and_year_of_birth(driver):
    """Extract prosecuting attorney and year of birth information."""
    try:
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "partyTabLink"))
        ).click()
        time.sleep(2)

        soup = BeautifulSoup(driver.page_source, 'html.parser')
        party_data = soup.find(id="actualPartytData")

        prosecuting_attorneys = []
        year_of_birth = "Not found"

        if party_data:
            # First try finding it directly after "Year of Birth:" text
            for strong_tag in party_data.find_all('strong'):
                if "Year of Birth:" in strong_tag.get_text():
                    year = strong_tag.next_sibling
                    if year and year.strip().isdigit():
                        year_of_birth = year.strip()
                        break
            
            # If not found, try other formats
            if year_of_birth == "Not found":
                for element in party_data.find_all(['p', 'div']):
                    text = element.get_text(strip=True)
                    if "Year of Birth:" in text:
                        year = text.split("Year of Birth:")[-1].strip()
                        if year.isdigit():
                            year_of_birth = year
                            break

            # Extract prosecuting attorneys
            for element in party_data.find_all(["div", "p"]):
                p_desc = element.find("span", class_="pDesc")
                if p_desc and "Prosecuting Attorney" in p_desc.get_text(strip=True):
                    p_name = element.find("span", class_="pName")
                    if p_name:
                        name = p_name.get_text(strip=True)
                        if name not in prosecuting_attorneys:
                            prosecuting_attorneys.append(name)

        return ", ".join(prosecuting_attorneys) if prosecuting_attorneys else "Not found", year_of_birth

    except Exception as e:
        logging.error(f"Error extracting prosecuting attorney and year of birth: {str(e)}")
        return "Error", "Error"