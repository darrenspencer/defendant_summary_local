import sys
import os
import pandas as pd

def transform_charges_descriptions(charges_list):
    # Add the project root directory to the system path
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../'))
    if project_root not in sys.path:
        sys.path.append(project_root)

    # Load the charge_names.csv with Code column as string
    charge_names_csv_path = os.path.join(project_root, 'api/data/charge_names.csv')
    charge_names_df = pd.read_csv(charge_names_csv_path, dtype={'Code': str})

    # Ensure that codes are strings and strip any whitespace
    charge_names_df['Code'] = charge_names_df['Code'].str.strip()
    code_to_description = dict(zip(charge_names_df['Code'], charge_names_df['ChargeDescription']))

    # Logging to verify codes loaded from CSV
    print("Codes loaded from CSV:")
    print(charge_names_df['Code'].tolist())

    severity_order = {'Felony': 1, 'Misdemeanor': 2, 'Infraction': 3, 'Ordinance': 4}

    transformed_charges = []

    for charge in charges_list:
        charge_type = charge.get('Type', '').strip()
        code = charge.get('Code', '').strip()
        date = charge.get('Date', '').strip()
        backup_description = charge.get('Description', '').strip()

        # Lookup the code in the CSV to get ChargeDescription
        charge_description = code_to_description.get(code)

        if not charge_description:
            charge_description = backup_description

        # If charge_type is empty, skip this charge
        if not charge_type:
            continue

        # Build the transformed description
        transformed_description = f"{charge_type} - {charge_description} ({date})"
        transformed_charges.append({
            'severity': severity_order.get(charge_type, 99),
            'description': transformed_description
        })

    # Sort the transformed charges by severity
    transformed_charges.sort(key=lambda x: x['severity'])

    # Build the final output string
    output_descriptions = [charge['description'] for charge in transformed_charges]
    return '; '.join(output_descriptions)
