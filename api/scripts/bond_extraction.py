from bs4 import BeautifulSoup
import re
from typing import Tuple

class BondExtractor:
    def _is_valid_amount(self, amount: float) -> bool:
        """
        Check if the amount is valid (not a year between 2001-2039)
        """
        return not (2001 <= amount <= 2039)

    def _extract_amount_from_text(self, text: str, bond_type: str) -> str:
        """
        Extract bond amount from text using various patterns.
        """
        # Don't extract amounts for ROR bonds
        if "Released on Own Recog" in bond_type:
            return ""

        text = text.strip()
        
        # First, check for "Amount:" pattern after "Bond No:"
        amount_after_bond_no = r'Bond No:.*?Amount:\s*\$?\s*(\d+(?:,\d{3})*(?:\.\d{2})?)'
        amount_match = re.search(amount_after_bond_no, text, re.IGNORECASE)
        if amount_match:
            try:
                amount = float(amount_match.group(1).replace(',', ''))
                if amount >= 100 and self._is_valid_amount(amount):
                    return f"${amount:,.2f}"
            except ValueError:
                pass

        # Then try to find numbers that appear right after "Bond Posted" or similar
        posted_pattern = r'(?:Bond Posted|Bond Set|Posted).*?(\d+(?:,\d{3})*(?:\.\d{2})?|\d+(?:,\d{3})*|\d+)'
        posted_match = re.search(posted_pattern, text, re.IGNORECASE)
        if posted_match:
            try:
                amount = float(posted_match.group(1).replace(',', ''))
                if amount >= 100 and self._is_valid_amount(amount):
                    return f"${amount:,.2f}"
            except ValueError:
                pass

        # List of patterns to try
        patterns = [
            # Pattern for "$X,XXX.XX" or "$XXXX.XX"
            r'\$(\d+(?:,\d{3})*(?:\.\d{2})?)',
            # Pattern for "$X,XXX" or "$XXXX"
            r'\$(\d+(?:,\d{3})*)',
            # Pattern for "X,XXX.XX" or "XXXX.XX" (without $)
            r'(?:^|\s|Posted|Set)(\d+(?:,\d{3})*(?:\.\d{2})?)',
            # Pattern for "X,XXX" or "XXXX" (without $ or cents)
            r'(?:^|\s|Posted|Set)(\d+(?:,\d{3})*)',
            # Pattern for "AMOUNT OF $X,XXX.XX"
            r'AMOUNT OF \$(\d+(?:,\d{3})*(?:\.\d{2})?)',
            # Simple number followed by a period or space
            r'(\d+)(?:\s|\.|$)'
        ]

        for pattern in patterns:
            matches = re.findall(pattern, text)
            if matches:
                # Get the highest amount if multiple matches found
                amounts = []
                for match in matches:
                    try:
                        amount = float(match.replace(',', ''))
                        if amount >= 100 and self._is_valid_amount(amount):
                            amounts.append(amount)
                    except ValueError:
                        continue
                
                if amounts:
                    highest_amount = max(amounts)
                    return f"${highest_amount:,.2f}"

        return "Unknown"

    def extract_bond_details(self, docket_data: BeautifulSoup) -> Tuple[str, str, str, str, str]:
        """Extract bond details from docket data."""
        bond_type = ""
        bond_date = ""
        bond_amount = ""
        revoked = ""
        revoked_date = ""
        
        if not docket_data:
            return bond_type, bond_date, bond_amount, revoked, revoked_date

        rows = docket_data.find_all("tr")
        bond_keywords = ["Bond-Cash Bond Posted Full Amt", "Bond-Surety Bond Posted", "Bond-Released on Own Recog"]
        revoked_keywords = ["Motion to Revoke Bond", "Bond Revoked"]

        current_date = ""
        found_bond = False
        found_revoked = False

        for row in rows:
            if 'dateSeparator' in row.get('class', []):
                date_element = row.find("th")
                if date_element:
                    current_date = date_element.get_text(strip=True)
                continue

            content_cell = row.find("td", attrs={"style": lambda x: x and "width:93%" in x})
            if not content_cell:
                continue

            bond_element = content_cell.find("b")
            if bond_element:
                direct_text = bond_element.get_text(strip=True)
                a_tag = bond_element.find("a")
                a_text = a_tag.get_text(strip=True) if a_tag else ""
                
                # Check for bond information
                if (any(keyword in direct_text for keyword in bond_keywords) or 
                    any(keyword in a_text for keyword in bond_keywords)) and not found_bond:
                    
                    found_bond = True
                    bond_type = a_text if a_text else direct_text
                    bond_date = current_date
                    
                    # Get the full content of the cell
                    full_content = content_cell.get_text(strip=True)
                    
                    # Only extract amount for cash or surety bonds
                    if "Bond-Cash Bond Posted Full Amt" in bond_type or "Bond-Surety Bond Posted" in bond_type:
                        bond_amount = self._extract_amount_from_text(full_content, bond_type)

                # Check for revocation
                if (any(keyword in direct_text for keyword in revoked_keywords) or 
                    any(keyword in a_text for keyword in revoked_keywords)) and not found_revoked:
                    found_revoked = True
                    revoked = "Motion to Revoke Bond"
                    revoked_date = current_date

        return bond_type, bond_date, bond_amount, revoked, revoked_date

    def extract_all_bond_entries(self, docket_data):
        """Extract all bond entries from docket data."""
        all_bonds = []
        
        if not docket_data:
            return all_bonds

        rows = docket_data.find_all("tr")
        current_date = ""

        for row in rows:
            if 'dateSeparator' in row.get('class', []):
                date_th = row.find("th")
                if date_th:
                    current_date = date_th.get_text(strip=True)
                continue

            content_cell = row.find("td", attrs={"style": lambda x: x and "width:93%" in x})
            if not content_cell:
                continue

            bold_element = content_cell.find("b")
            if bold_element:
                text = bold_element.get_text(strip=True)
                full_content = content_cell.get_text(strip=True)
                
                if "Bond-" in text:
                    bond_info = {
                        'type': text,
                        'date': current_date,
                        'amount': self._extract_amount_from_text(full_content, text),
                        'full_content': full_content
                    }
                    all_bonds.append(bond_info)

        return all_bonds
        
    def extract_most_recent_entry(self, docket_data):
        """Extract the most recent docket entry and date."""
        if not docket_data:
            return "", ""

        # Find the first date separator row (most recent date)
        date_separators = docket_data.find_all("tr", class_="dateSeparator")
        if not date_separators:
            return "", ""
            
        first_date_separator = date_separators[0]
        date_th = first_date_separator.find("th")
        if not date_th:
            return "", ""
            
        most_recent_date = date_th.get_text(strip=True)
        
        # Look for the first entry after this date separator
        next_row = first_date_separator.find_next("tr")
        if not next_row:
            return most_recent_date, ""
            
        content_cell = next_row.find("td", attrs={"style": lambda x: x and "width:93%" in x})
        if not content_cell:
            return most_recent_date, ""
            
        # Extract full text with a 300 character limit
        full_entry_text = content_cell.get_text(strip=True)
        if len(full_entry_text) > 300:
            most_recent_entry = full_entry_text[:300] + "..."
        else:
            most_recent_entry = full_entry_text
            
        return most_recent_date, most_recent_entry
        
    def extract_scheduled_for_entry(self, docket_data):
        """Extract the first occurrence of 'Scheduled For' from docket entries."""
        if not docket_data:
            return ""
            
        rows = docket_data.find_all("tr")
        
        for row in rows:
            content_cell = row.find("td", attrs={"style": lambda x: x and "width:93%" in x})
            if not content_cell:
                continue
                
            full_text = content_cell.get_text(strip=True)
            if "Scheduled For:" in full_text:
                # Get the entry title (in bold)
                bold_element = content_cell.find("b")
                title = bold_element.get_text(strip=True) if bold_element else ""
                
                # Create formatted output
                scheduled_entry = f"{title}. Scheduled For:{full_text.split('Scheduled For:')[1].strip()}"
                return scheduled_entry
                
        return ""