import re
import os
import time
import datetime
import csv
import json
import pandas as pd
import ast
from docx import Document
from docx.shared import Pt
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.shared import OxmlElement
from docx.oxml.ns import qn

def create_hyperlink(paragraph, url, text):
    # Clean up the URL by replacing HTML entities
    cleaned_url = url.replace('&amp;', '&')
    
    part = paragraph.part
    r_id = part.relate_to(cleaned_url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)

    hyperlink = OxmlElement('w:hyperlink')
    hyperlink.set(qn('r:id'), r_id)

    new_run = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')

    color = OxmlElement('w:color')
    color.set(qn('w:val'), '0000FF')
    rPr.append(color)

    u = OxmlElement('w:u')
    u.set(qn('w:val'), 'single')
    rPr.append(u)

    new_run.append(rPr)
    new_run.text = text
    hyperlink.append(new_run)

    paragraph._p.append(hyperlink)

def extract_charge_code(description):
    """Extract charge code in format xxx.xxx from charge descriptions."""
    if not description:
        return None
    
    # Patterns to extract xxx.xxx format, considering common variations
    patterns = [
        r'(?:RSMo:?\s*)?(\d{3}\.\d{3})',  # Matches 195.226 after "RSMo:" or standalone
        r'(\d{3}\.\d{3})(?:\s|$)',        # Matches 302.321 followed by space or end of string
        r':\s*(\d{3}\.\d{3})',            # Matches 565.050 after a colon and space
        r'(?:RSMo:?\s*)?(\d{3,})(?:\s|$)', # Matches numeric code without decimal
    ]
    
    for pattern in patterns:
        match = re.search(pattern, description)
        if match:
            code = match.group(1)
            
            # Format to ensure xxx.xxx format
            if '.' not in code and len(code) >= 6:
                formatted_code = f"{code[:3]}.{code[3:6]}"
                return formatted_code
            return code
    
    return None

def create_word_document(csv_file_path, output_word_path):
    print(f"Reading CSV from: {csv_file_path}")
    print(f"Output Word document will be saved to: {output_word_path}")
    
    output_folder = os.path.dirname(output_word_path)
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)
        print(f"Created output folder: {output_folder}")
    
    # If file exists, wait until it's not in use
    if os.path.exists(output_word_path):
        max_attempts = 5
        attempt = 0
        while attempt < max_attempts:
            try:
                with open(output_word_path, 'a'):
                    break
            except IOError:
                print(f"File is locked, waiting... Attempt {attempt + 1}/{max_attempts}")
                time.sleep(2)
                attempt += 1
    
    try:
        with open(csv_file_path, 'r') as csv_file:
            csv_reader = csv.DictReader(csv_file)
            cases = list(csv_reader)
        print(f"Successfully read {len(cases)} cases from CSV")
    except Exception as e:
        print(f"Error reading CSV file: {str(e)}")
        return
    
    # Group cases by displayed name from HTML
    grouped_cases = {}
    search_results_count = {}
    for case in cases:
        # Use the HTML displayed name, falling back to constructed name if not available
        displayed_name = case.get('DisplayedName', f"{case['LastName']}, {case['FirstName']} {case.get('MiddleName', '')}".strip())
        
        # Create search key for counting results
        search_key = f"{case['FirstName']} {case.get('MiddleName', '')} {case['LastName']} - {case['YearOfBirth']}".strip()
        search_results_count[search_key] = search_results_count.get(search_key, set())
        search_results_count[search_key].add(displayed_name)
        
        # Create key with displayed name and year of birth
        person_key = (displayed_name, case['YearOfBirth'], 
                     f"[{case['FirstName']} {case.get('MiddleName', '')} {case['LastName']}]".strip())  # Store searched name
        
        if person_key not in grouped_cases:
            grouped_cases[person_key] = []
        grouped_cases[person_key].append(case)
    
    # Count cases for each person for sorting
    case_counts = {}
    for person_key, cases in grouped_cases.items():
        normalized_cases = set()
        for case in cases:
            if case.get('Charges', []):
                normalized_cases.add(normalize_case_number(case['CaseNumber']))
        case_counts[person_key] = len(normalized_cases)
    
    # Sort grouped cases by case count (descending) and then by displayed name
    sorted_grouped_cases = sorted(
        grouped_cases.items(),
        key=lambda x: (-case_counts[x[0]], x[0][0])  # Sort by -case_count (descending) then name
    )
    print(f"Grouped into {len(sorted_grouped_cases)} unique persons")
    
    # Define function to get filing value for sorting
    def get_filing_value(case):
        # Try to parse full filing date if available
        if case.get('FilingDate'):
            filing_date = case['FilingDate']
            # Try different date formats
            formats = [
                "%m/%d/%Y",      # 05/14/2025
                "%B %d, %Y",      # May 14, 2025
                "%Y-%m-%d",       # 2025-05-14
            ]
            
            for fmt in formats:
                try:
                    dt = datetime.datetime.strptime(filing_date, fmt)
                    # Return negative timestamp for newest-first sorting
                    return -dt.timestamp()
                except ValueError:
                    continue
        
        # Fall back to filing year
        if case.get('FilingYear') and case['FilingYear'].isdigit():
            return -int(case['FilingYear'])  # Negative to sort newest first
        
        # If no filing year, try to extract year from case number
        case_number = case['CaseNumber']
        
        # 1. Try to match common case number formats with year prefix
        match = re.match(r'(\d{2})[A-Z]+', case_number)
        if match:
            year_prefix = match.group(1)
            # Convert two-digit year to four-digit year
            century = "19" if int(year_prefix) >= 90 else "20"
            year = int(f"{century}{year_prefix}")
            return -year  # Negative to sort newest first
        
        # 2. Try to extract YYYY from the case number
        year_match = re.search(r'(19|20)\d{2}', case_number)
        if year_match:
            year = int(year_match.group(0))
            return -year
        
        # 3. Numeric-only case numbers should be sorted by their numerical value
        if case_number.isdigit():
            try:
                # Most older cases have lower numbers
                return -int(case_number) / 1000000  # Scale down large numbers
            except ValueError:
                pass
        
        # 4. Last resort: use very early year (1900) to place at end
        return -1900
    
    # Create Word document
    doc = Document()
    
    # Add search results summary at the top
    summary_para = doc.add_paragraph()
    summary_para.add_run("Search Results Summary").bold = True
    for search_key, unique_names in search_results_count.items():
        doc.add_paragraph(f"Number of defendants found in your search for '{search_key}': {len(unique_names)}")
    
    doc.add_paragraph()  # Add blank line after summary
    
    # Set up styles
    styles = doc.styles
    if 'Name Header' not in styles:
        style = styles.add_style('Name Header', WD_STYLE_TYPE.PARAGRAPH)
        style.font.size = Pt(14)
        style.font.bold = True
    
    # Process each person's cases
    for person_key, case_group in sorted_grouped_cases:
        displayed_name, year_of_birth, searched_name = person_key
        
        # Add header with displayed name, birth year, and searched name
        header = f"{displayed_name} (DOB: {year_of_birth}) {searched_name}"
        doc.add_paragraph(header, style='Name Header')
    
        # Calculate summary for bond hearings and charges
        summary_data = calculate_summary(case_group)
        bond_hearing_summary = summary_data["bond_hearing_summary"]
        charges_summary = summary_data["charges_summary"]
    
        # Add "Info for Bond Hearings" table
        bond_heading = doc.add_paragraph()
        bond_heading_run = bond_heading.add_run("Info for Bond Hearings")
        bond_heading_run.bold = True
        
        bond_table = doc.add_table(rows=1, cols=2)
        bond_table.style = 'Table Grid'
    
        # Add header row for bond table
        hdr_cells = bond_table.rows[0].cells
        hdr_cells[0].text = 'Metric'
        hdr_cells[1].text = 'Count'
        for cell in hdr_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
    
        # Count unique cases with charges
        normalized_cases = set()
        for case in case_group:
            if case.get('Charges', []):  # Updated to check for new Charges format
                normalized_cases.add(normalize_case_number(case['CaseNumber']))
        case_count = len(normalized_cases)
    
        # Add counts to bond hearing table
        row_cells = bond_table.add_row().cells
        row_cells[0].text = 'Total Number of Cases'
        row_cells[1].text = str(case_count)
    
        for key, value in bond_hearing_summary.items():
            row_cells = bond_table.add_row().cells
            row_cells[0].text = key
            row_cells[1].text = str(value)

        # Add Previous Bond Amounts row
        row_cells = bond_table.add_row().cells
        row_cells[0].text = 'Previous Bond Amounts'
        
        # Collect all bond amounts
        bond_amounts = []
        for case in case_group:
            if case.get('AllBonds'):
                bonds = case.get('AllBonds')
                if isinstance(bonds, str):
                    try:
                        bonds = ast.literal_eval(bonds) # FIXED
                    except (ValueError, SyntaxError):
                        bonds = []
                
                for bond in bonds:
                    if isinstance(bond, dict):
                        amount = bond.get('amount')
                        if amount and amount not in ["Unknown", "ROR"]:
                            bond_amounts.append(amount)
        
        row_cells[1].text = '; '.join(sorted(set(bond_amounts))) if bond_amounts else "None found"

        doc.add_paragraph()  # Add a blank line after the table
        
        # Add "Charges Summary" table
        charges_heading = doc.add_paragraph()
        charges_heading_run = charges_heading.add_run("Charges Summary")
        charges_heading_run.bold = True
        
        charges_table = doc.add_table(rows=1, cols=2)
        charges_table.style = 'Table Grid'
        
        # Add header row for charges table
        hdr_cells = charges_table.rows[0].cells
        hdr_cells[0].text = 'Charge Type'
        hdr_cells[1].text = 'Details'
        for cell in hdr_cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
        
        # Add charge summary data
        for key, value in charges_summary.items():
            row_cells = charges_table.add_row().cells
            row_cells[0].text = key
            row_cells[1].text = str(value)

        doc.add_paragraph()

        # --- Potential Open Warrants Section ---
        warrants_heading = doc.add_paragraph()
        warrants_heading_run = warrants_heading.add_run("Potential Outstanding Warrants")
        warrants_heading_run.bold = True

        all_open_warrants = []
        for case in case_group:
            warrants_str = case.get('PotentialOpenWarrants')
            # Check for a non-empty string that looks like a list from the CSV
            if warrants_str and isinstance(warrants_str, str) and warrants_str.strip().startswith('['):
                try:
                    # Safely evaluate the string into a list of dictionaries
                    warrants_list = ast.literal_eval(warrants_str) # FIXED
                    if isinstance(warrants_list, list) and warrants_list:
                        for warrant in warrants_list:
                            all_open_warrants.append({
                                'case_number': case['CaseNumber'],
                                'warrant_info': warrant
                            })
                except (ValueError, SyntaxError) as e:
                    print(f"Could not parse PotentialOpenWarrants for case {case['CaseNumber']}: {warrants_str}, Error: {e}")

        if all_open_warrants:
            for warrant_data in all_open_warrants:
                warrant_info = warrant_data['warrant_info']
                # Add the case number and date as a main bullet point
                warrant_para = doc.add_paragraph(style='List Bullet')
                warrant_para.add_run(f"Case {warrant_data['case_number']}").bold = True
                warrant_para.add_run(f" — Date: {warrant_info.get('date', 'N/A')}")
                
                entry_text = warrant_info.get('entry', 'No details available.')
                # Add the full docket entry as a nested bullet point
                doc.add_paragraph(entry_text, style='List Bullet 2')
        else:
            doc.add_paragraph("None found")
            
        doc.add_paragraph()  # Add a blank line after the warrants section
        
        # --- Potential Probation Violations Section --- (MOVED)
        violations_para = doc.add_paragraph()
        violations_run = violations_para.add_run("Potential active probation cases: ")
        violations_run.bold = True

        potential_violations = []
        for case in case_group:
            charges = case.get('Charges', [])
            if isinstance(charges, str):
                try:
                    charges = ast.literal_eval(charges) # FIXED
                except (ValueError, SyntaxError):
                    charges = []
            
            for charge in charges:
                programs = charge.get('programs', [])
                for program in programs:
                    if isinstance(program, str):
                        program_info = program
                        if 'PROBATION' in program_info.upper() and 'END DATE' not in program_info.upper():
                            potential_violations.append(f"{case['CaseNumber']} - {program_info}")
                    elif isinstance(program, dict):
                        if ('PROBATION' in program.get('type', '').upper() and 
                            not program.get('end_date')):
                            program_info = []
                            if program.get('type'):
                                program_info.append(program['type'])
                            if program.get('length'):
                                program_info.append(program['length'])
                            if program.get('start_date'):
                                program_info.append(f"Start date: {program['start_date']}")
                            potential_violations.append(
                                f"{case['CaseNumber']} - {' - '.join(program_info)}")

        if potential_violations:
            for violation in potential_violations:
                doc.add_paragraph(violation, style='List Bullet')
        else:
            violations_para.add_run("None found")

        doc.add_paragraph()
        
        # --- Upcoming Dates Section --- (Original position)
        upcoming_dates_heading = doc.add_paragraph()
        upcoming_dates_heading_run = upcoming_dates_heading.add_run("Upcoming Dates")
        upcoming_dates_heading_run.bold = True
        
        # --- Date filtering logic ---
        one_year_ago = datetime.datetime.now() - datetime.timedelta(days=365)

        def is_date_recent(date_str, date_format="%m/%d/%Y"):
            """Check if a date string is within the last 365 days."""
            if not date_str:
                return False
            try:
                entry_date = datetime.datetime.strptime(date_str, date_format)
                return entry_date.date() >= one_year_ago.date()
            except (ValueError, TypeError):
                # If date can't be parsed, include it to be safe
                return True

        def is_scheduled_entry_recent(entry_str):
            """Extracts date from 'Scheduled For' string and checks if recent."""
            if not entry_str:
                return False
            match = re.search(r'Scheduled For:(\d{1,2}/\d{1,2}/\d{4})', entry_str)
            if not match:
                return True # Default to showing if date can't be parsed
            return is_date_recent(match.group(1))
        
        # Group cases by normalized case number (to prefer -01 versions)
        normalized_case_dict = {}
        for case in case_group:
            case_number = case['CaseNumber']
            norm_number = normalize_case_number(case_number)
            
            if norm_number in normalized_case_dict:
                existing_case = normalized_case_dict[norm_number]
                if case_number.endswith('-01') and not existing_case['CaseNumber'].endswith('-01'):
                    normalized_case_dict[norm_number] = case
            else:
                normalized_case_dict[norm_number] = case
        
        sorted_cases_for_dates = sorted(
            list(normalized_case_dict.values()),
            key=get_filing_value
        )
        
        for case in sorted_cases_for_dates:
            scheduled_entry = case.get('ScheduledForEntry')
            most_recent_date = case.get('MostRecentDate')
            
            is_scheduled_recent = is_scheduled_entry_recent(scheduled_entry)
            is_docket_recent = is_date_recent(most_recent_date)

            if not is_scheduled_recent and not is_docket_recent:
                continue

            case_para = doc.add_paragraph(style='List Bullet')
            case_para.add_run(f"{case['CaseNumber']}").bold = True
            
            if is_scheduled_recent and scheduled_entry:
                scheduled_para = doc.add_paragraph(style='List Bullet 2')
                scheduled_para.add_run("Newest \"Scheduled for\": ").bold = True
                scheduled_para.add_run(scheduled_entry)
            
            if is_docket_recent and most_recent_date and case.get('MostRecentEntry'):
                recent_para = doc.add_paragraph(style='List Bullet 2')
                recent_para.add_run("Most recent docket entry: ").bold = True
                recent_para.add_run(f"{most_recent_date}. {case['MostRecentEntry']}")
        
        doc.add_paragraph()
    
        # Sort cases by filing year/case number (newest first) for the detailed case information
        sorted_cases = sorted(
            case_group, 
            key=get_filing_value
        )
    
        # Add case details
        for case in sorted_cases:
            case_number_para = doc.add_paragraph()
            case_number_run = case_number_para.add_run("Case Number: ")
            case_number_run.bold = True
            create_hyperlink(case_number_para, case['CaseLink'], case['CaseNumber'])

            if case.get('FilingDate'):
                filing_para = doc.add_paragraph()
                filing_run = filing_para.add_run("Filing Date: ")
                filing_run.bold = True
                filing_para.add_run(case['FilingDate'])
            elif case.get('FilingYear'):
                filing_para = doc.add_paragraph()
                filing_run = filing_para.add_run("Filing Year: ")
                filing_run.bold = True
                filing_para.add_run(case['FilingYear'])

            if case.get('Disposition'):
                disp_para = doc.add_paragraph()
                disp_run = disp_para.add_run("Disposition: ")
                disp_run.bold = True
                disp_para.add_run(f"{case['Disposition']}" + 
                                (f" ({case['DateOfDisposition']})" if case.get('DateOfDisposition') else ""))

            if case.get('Location'):
                loc_para = doc.add_paragraph()
                loc_run = loc_para.add_run("Location: ")
                loc_run.bold = True
                loc_para.add_run(case['Location'])
            
            bond_para = doc.add_paragraph()
            bond_run = bond_para.add_run("Bond:")
            bond_run.bold = True
            
            if case.get('AllBonds'):
                bonds = case['AllBonds']
                if isinstance(bonds, str):
                    try:
                        bonds = ast.literal_eval(bonds) # FIXED
                    except (ValueError, SyntaxError):
                        bonds = [b.strip() for b in bonds.split(';') if b.strip()]

                for bond in bonds:
                    if isinstance(bond, dict):
                        bond_details = []
                        if bond.get('type'):
                            bond_details.append(bond['type'])
                        if bond.get('amount') and bond['amount'] != "Unknown":
                            bond_details.append(bond['amount'])
                        if bond.get('date'):
                            bond_details.append(bond['date'])
                        if bond.get('full_content'):
                            bond_details.append(bond['full_content'])
                        if bond_details:
                            doc.add_paragraph(" - ".join(bond_details), style='List Bullet')

            if case.get('Charges'):
                print(f"\nProcessing charges for case {case['CaseNumber']}")
                
                charges_header = doc.add_paragraph()
                charges_header_run = charges_header.add_run("Charges, Sentences, Program Info:")
                charges_header_run.bold = True

                charges = case['Charges']
                if isinstance(charges, str):
                    try:
                        charges = ast.literal_eval(charges) # FIXED
                    except Exception as e:
                        print(f"Error parsing charges: {str(e)}")
                        charges = []

                for charge in charges:
                    try:
                        charge_para = doc.add_paragraph(style='List Bullet')
                        charge_run = charge_para.add_run(f"Charge {charge.get('charge_number', '?')}:")
                        charge_run.bold = True

                        if charge.get('description'):
                            desc_para = doc.add_paragraph(style='List Bullet 2')
                            desc_run = desc_para.add_run("Charge: ")
                            desc_run.bold = True
                            desc_para.add_run(charge['description'])

                        if charge.get('sentences'):
                            for sentence in charge['sentences']:
                                sent_para = doc.add_paragraph(style='List Bullet 2')
                                sent_run = sent_para.add_run("Sentence: ")
                                sent_run.bold = True
                                sentence_parts = []
                                if isinstance(sentence, dict):
                                    if sentence.get('Description'):
                                        sentence_parts.append(sentence['Description'])
                                    if sentence.get('Length'):
                                        sentence_parts.append(sentence['Length'])
                                    if sentence.get('Text'):
                                        sentence_parts.append(sentence['Text'])
                                    dates = []
                                    if sentence.get('Start Date'):
                                        dates.append(f"Start date: {sentence['Start Date']}")
                                    if sentence.get('End Date'):
                                        dates.append(f"End date: {sentence['End Date']}")
                                    if dates:
                                        sentence_parts.append('; '.join(dates))
                                    sent_para.add_run(' - '.join(sentence_parts))
                                else:
                                    sent_para.add_run(str(sentence))

                        if charge.get('programs'):
                            for program in charge['programs']:
                                prog_para = doc.add_paragraph(style='List Bullet 2')
                                prog_run = prog_para.add_run("Program Info: ")
                                prog_run.bold = True
                                program_parts = []
                                if isinstance(program, dict):
                                    if program.get('Facility Name'):
                                        program_parts.append(program['Facility Name'])
                                    if program.get('Classification'):
                                        program_parts.append(program['Classification'])
                                    if program.get('Assigned Length'):
                                        program_parts.append(program['Assigned Length'])
                                    dates = []
                                    if program.get('Start Date'):
                                        dates.append(f"Start date: {program['Start Date']}")
                                    if program.get('End Date'):
                                        dates.append(f"End date: {program['End Date']}")
                                    if dates:
                                        program_parts.append('; '.join(dates))
                                    if program.get('Outcome'):
                                        program_parts.append(program['Outcome'])
                                    prog_para.add_run(' - '.join(program_parts))
                                else:
                                    prog_para.add_run(str(program))
                    except Exception as e:
                        print(f"Error processing charge: {str(e)}")

            fta_para = doc.add_paragraph()
            fta_run = fta_para.add_run("Failures to Appear:")
            fta_run.bold = True
            if case.get('FailureToAppearIssued'):
                fta_dates = case['FailureToAppearIssued'].split(';')
                for date in fta_dates:
                    if date.strip():
                        doc.add_paragraph(date.strip(), style='List Bullet')

            bv_para = doc.add_paragraph()
            bv_run = bv_para.add_run("Motions to Revoke Bond and Bond Violations Filed:")
            bv_run.bold = True
            if case.get('NoticeOfBondViolation'):
                bond_violations = case['NoticeOfBondViolation'].split(';')
                for date in bond_violations:
                    if date.strip():
                        doc.add_paragraph(date.strip(), style='List Bullet')

            pv_para = doc.add_paragraph()
            pv_run = pv_para.add_run("Probation Violations Filed:")
            pv_run.bold = True
            if case.get('ProbationViolationFiled'):
                prob_violations = case['ProbationViolationFiled'].split(';')
                for date in prob_violations:
                    if date.strip():
                        doc.add_paragraph(date.strip(), style='List Bullet')
            
            if case.get('ProsecutingAttorney') and case['ProsecutingAttorney'] != "Not found":
                pa_para = doc.add_paragraph()
                pa_run = pa_para.add_run("Prosecuting Attorney: ")
                pa_run.bold = True
                pa_para.add_run(case['ProsecutingAttorney'])
            
            doc.add_paragraph()

        doc.add_page_break()
    
    try:
        doc.save(output_word_path)
        
        with open(output_word_path, 'rb') as f:
            os.fsync(f.fileno())
        
        max_attempts = 5
        attempt = 0
        wait_time = 1
        
        while attempt < max_attempts:
            if os.path.exists(output_word_path) and os.path.getsize(output_word_path) > 0:
                print(f"Successfully created and verified document: {output_word_path}")
                break
            print(f"Waiting for file to be fully written... Attempt {attempt + 1}/{max_attempts}")
            time.sleep(wait_time)
            wait_time *= 2
            attempt += 1
            
        if attempt == max_attempts:
            print(f"Warning: Could not verify file creation at {output_word_path}")
            
    except Exception as e:
        print(f"Error saving document: {str(e)}")

def normalize_case_number(case_number):
    """Remove suffixes like '-01' from case numbers for comparison."""
    if case_number.endswith('-01'):
        return case_number[:-3]
    return case_number

def sort_case_numbers(case_number):
    """Custom sorting key for case numbers."""
    base_number = normalize_case_number(case_number)
    return (-int(''.join(filter(str.isdigit, base_number))), case_number)

def calculate_summary(case_group):
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
    
    charge_names_csv_path = os.path.join(project_root, 'api/data/charge_names.csv')
    try:
        charge_names_df = pd.read_csv(charge_names_csv_path, dtype={'Code': str})
        
        charge_names_df['Code'] = charge_names_df['Code'].astype(str).str.strip()
        
        charge_categories = {}
        for _, row in charge_names_df.iterrows():
            code = row['Code'].strip()
            
            categories = {
                'drug': pd.notna(row.get('drug')) and row.get('drug') == 1,
                'assault': pd.notna(row.get('assault')) and row.get('assault') == 1,
                'sexual': pd.notna(row.get('sexual')) and row.get('sexual') == 1,
                'dwi': pd.notna(row.get('dwi')) and row.get('dwi') == 1,
                'weapon': pd.notna(row.get('weapon')) and row.get('weapon') == 1,
                'property': pd.notna(row.get('property')) and row.get('property') == 1
            }
            
            charge_categories[code] = categories
            
            if '.' in code:
                no_decimal_code = code.replace('.', '')
                charge_categories[no_decimal_code] = categories
            
    except Exception as e:
        print(f"Error loading charge names CSV: {str(e)}")
        charge_categories = {}

    bond_hearing_summary = {
        "Total Number of Failures to Appear": 0,
        "Cases with Failure to Appear": [],
        "Cases with Motions to Revoke Bond and Bond Violations Filed": [],
        "Cases with 'Probation Violation Filed'": []
    }
    
    charges_summary = {
        "Total Felony, Misdemeanor Charges": "0 felonies (0 convicted), 0 misdemeanors (0 convicted)",
        "Assaults (convicted)": [],
        "Drugs (convicted)": [],
        "Sexual Offenses (convicted)": [],
        "DWIs (convicted)": [],
        "Unlawful Weapons (convicted)": [],
        "Property Crimes (convicted)": []
    }

    norm_to_original_map = {}
    for case in case_group:
        norm_num = normalize_case_number(case['CaseNumber'])
        if norm_num not in norm_to_original_map or case['CaseNumber'].endswith('-01'):
            norm_to_original_map[norm_num] = case['CaseNumber']

    all_fta_dates_str = []
    cases_with_fta = set()
    cases_with_bond_violations = set()
    cases_with_prob_violations = set()
    
    for case in case_group:
        norm_case_num = normalize_case_number(case['CaseNumber'])
        
        if case.get('FailureToAppearIssued'):
            dates = [d.strip() for d in case['FailureToAppearIssued'].split(';') if d.strip()]
            if dates:
                all_fta_dates_str.extend(dates)
                cases_with_fta.add(norm_case_num)
        
        if case.get('NoticeOfBondViolation'):
            if [d.strip() for d in case['NoticeOfBondViolation'].split(';') if d.strip()]:
                cases_with_bond_violations.add(norm_case_num)

        if case.get('ProbationViolationFiled'):
            if [d.strip() for d in case['ProbationViolationFiled'].split(';') if d.strip()]:
                cases_with_prob_violations.add(norm_case_num)
    
    fta_dates = []
    for date_str in all_fta_dates_str:
        try:
            fta_dates.append(datetime.datetime.strptime(date_str, "%m/%d/%Y"))
        except ValueError:
            continue

    grouped_fta_count = 0
    if fta_dates:
        sorted_unique_dates = sorted(list(set(fta_dates)))
        grouped_fta_count = 1
        cluster_start_date = sorted_unique_dates[0]
        for date in sorted_unique_dates[1:]:
            if (date - cluster_start_date).days > 7:
                grouped_fta_count += 1
                cluster_start_date = date

    bond_hearing_summary["Total Number of Failures to Appear"] = grouped_fta_count
    
    felony_count = 0
    misdemeanor_count = 0
    convicted_felony_count = 0
    convicted_misdemeanor_count = 0
    
    for category in charges_summary:
        if isinstance(charges_summary[category], list):
            charges_summary[category] = set()

    for case in case_group:
        norm_case_num = normalize_case_number(case['CaseNumber'])
        charges = case.get('Charges', [])
        if isinstance(charges, str):
            try:
                charges = ast.literal_eval(charges) # FIXED
            except (ValueError, SyntaxError): 
                charges = []
        
        for charge in charges:
            if isinstance(charge, dict):
                description = charge.get('description', '')
                has_sentence = bool(charge.get('sentences', []))
                
                charge_class = None
                if 'Felony' in description: charge_class = 'Felony'
                elif 'Misdemeanor' in description: charge_class = 'Misdemeanor'
                
                if charge_class:
                    if charge_class == 'Felony': felony_count += 1
                    if charge_class == 'Misdemeanor': misdemeanor_count += 1
                    
                    if has_sentence:
                        if charge_class == 'Felony': convicted_felony_count += 1
                        if charge_class == 'Misdemeanor': convicted_misdemeanor_count += 1

                        charge_code = extract_charge_code(description)
                        if charge_code:
                            code_to_check = [charge_code]
                            if '.' in charge_code: code_to_check.append(charge_code.replace('.', ''))
                            
                            for code in code_to_check:
                                if code in charge_categories:
                                    categories = charge_categories[code]
                                    if categories['assault']: charges_summary["Assaults (convicted)"].add(norm_case_num)
                                    if categories['drug']: charges_summary["Drugs (convicted)"].add(norm_case_num)
                                    if categories['sexual']: charges_summary["Sexual Offenses (convicted)"].add(norm_case_num)
                                    if categories['dwi']: charges_summary["DWIs (convicted)"].add(norm_case_num)
                                    if categories['weapon']: charges_summary["Unlawful Weapons (convicted)"].add(norm_case_num)
                                    if categories['property']: charges_summary["Property Crimes (convicted)"].add(norm_case_num)
                                    break
            elif isinstance(charge, str):
                if 'Felony' in charge: felony_count += 1
                elif 'Misdemeanor' in charge: misdemeanor_count += 1

    def format_summary(count, cases_set):
        original_cases = sorted([norm_to_original_map.get(c, c) for c in cases_set])
        return f"{count} - {'; '.join(original_cases)}" if original_cases else "0 - None"

    bond_hearing_summary["Cases with Failure to Appear"] = format_summary(len(cases_with_fta), cases_with_fta)
    bond_hearing_summary["Cases with Motions to Revoke Bond and Bond Violations Filed"] = format_summary(len(cases_with_bond_violations), cases_with_bond_violations)
    bond_hearing_summary["Cases with 'Probation Violation Filed'"] = format_summary(len(cases_with_prob_violations), cases_with_prob_violations)
    
    charges_summary["Total Felony, Misdemeanor Charges"] = f"{felony_count} felonies ({convicted_felony_count} convicted), {misdemeanor_count} misdemeanors ({convicted_misdemeanor_count} convicted)"
    
    for category in ["Assaults (convicted)", "Drugs (convicted)", "Sexual Offenses (convicted)", 
                     "DWIs (convicted)", "Unlawful Weapons (convicted)", "Property Crimes (convicted)"]:
        cases_set = charges_summary[category]
        charges_summary[category] = format_summary(len(cases_set), cases_set)
    
    return {
        "bond_hearing_summary": bond_hearing_summary,
        "charges_summary": charges_summary
    }

if __name__ == "__main__":
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
    csv_file_path = os.path.join(project_root, "api/data/06_defendant_summary_results/defendant_summary_results.csv")
    output_word_path = os.path.join(project_root, "api/data/06_defendant_summary_output_docs", "defendant_summary.docx")
    create_word_document(csv_file_path, output_word_path)