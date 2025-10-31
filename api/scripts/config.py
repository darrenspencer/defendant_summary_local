import os
import platform

# The URL for the court's name search portal.
url = "https://www.courts.mo.gov/cnet/nameSearch.do?newSearch=Y"

# Platform-specific paths for templates and output folders.
if platform.system() == 'Darwin':  # macOS specific paths
    template_path = "/Users/darren/Documents/Businesses/Missouri_law/api/data/Template_Notice_of_Bond_Violation_and_Motion_to_Revoke_Bond.docx"
    csv_results_folder = "/Users/darren/Documents/Businesses/Missouri_law/api/data/CSV_results"
    doc_results_folder = "/Users/darren/Documents/Businesses/Missouri_law/api/data/Notices_of_Bond_Violations_and_Motions_to_Revoke_Bond"
    division_table_path = "/Users/darren/Documents/Businesses/Missouri_law/api/data/division_judgecommissioner.csv"
    # chromedriver_path is no longer needed here for macOS either.
    
else:  # Linux (EC2) specific paths
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
    template_path = os.path.join(project_root, "api/data/Template_Notice_of_Bond_Violation_and_Motion_to_Revoke_Bond.docx")
    csv_results_folder = os.path.join(project_root, "api/data/CSV_results")
    doc_results_folder = os.path.join(project_root, "api/data/Notices_of_Bond_Violations_and_Motions_to_Revoke_Bond")
    division_table_path = os.path.join(project_root, "api/data/division_judgecommissioner.csv")

# Note: The 'chromedriver_path' has been removed as it is no longer required.
# Selenium's "Selenium Manager" will automatically handle downloading and
# managing the appropriate chromedriver for the installed version of Chrome.
