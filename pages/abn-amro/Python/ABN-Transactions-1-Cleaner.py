import pandas as pd
import re

# Getting the year and month from text file to be used
def read_year_month(file_path):
    with open(file_path, 'r') as file:
        content = file.read().strip().split('\n')
    year = content[0].split('=')[1].strip().strip('"')
    month = content[1].split('=')[1].strip().strip('"')
    return year, month

# Replace the file path with your specific file path
file_path = r'pages\abn-amro\Python\ABN Date - Year and Month'
year, month = read_year_month(file_path)

# Define the paths
new_month_path = rf'pages\abn-amro\ABN Monthly\RAW-ABN-{year}-{month}.xlsx' #New month data
split_month_path = r'pages\abn-amro\ABN Monthly\Split-ABN.xlsx' #Check if splitting went correct
cleaned_month_path = rf'pages\abn-amro\ABN Monthly\ABN-{year}-{month}.xlsx' #New cleaned month data, still to be offset and appended

# Read the new Excel file for further processing
df = pd.read_excel(new_month_path)

# ------------- Editing EXCEL ------------------------

# Step 1: Split the "description" column using a custom regular expression
def custom_split(description):
    return re.split(r'(?<!\.23)(?<!\.24)/', description)

split_columns_A = df['description'].apply(custom_split).apply(pd.Series)

# Rename new columns with prefix "A"
split_columns_A.columns = [f'A-{i+1}' for i in range(split_columns_A.shape[1])]

# Concatenate the new columns with the original dataframe
df = pd.concat([df, split_columns_A], axis=1)

# Step 2: Split the "description" column by delimiter of at least 3 spaces except if the following character is "/"
split_columns_B = df['description'].apply(
    lambda x: re.split(r'\s{2,}(?!/)', x) if 'SEPA Incasso algemeen doorlopend Incassant:' in x else re.split(r'\s{3,}(?!/)', x)
).apply(pd.Series)

# Rename new columns with prefix "B"
split_columns_B.columns = [f'B-{i+1}' for i in range(split_columns_B.shape[1])]

# Concatenate the new columns with the original dataframe
df = pd.concat([df, split_columns_B], axis=1)

# Step 3: Initialize new columns for the specified values
new_columns = ["NAME", "REMI", "IBAN", "BIC", "EREF", "TRTP", "CSID", "MARF", "NR"]
for col in new_columns:
    df[col] = ""

# Get the list of columns after "description"
columns_after_description = df.columns[df.columns.get_loc('description')+1:]

# Step 4: Search through all columns after "description" for specified values and cut out the value in the following column
for col_name in new_columns:
    for index, row in df.iterrows():
        for col in columns_after_description:
            if row[col] == col_name and col != columns_after_description[-1]:
                next_col = df.columns[df.columns.get_loc(col) + 1]
                df.at[index, col_name] = row[next_col]
                df.at[index, next_col] = ""
                break

# Step 5: Search through all columns after "description" again and find values that contain "Naam:", "IBAN:", "BIC:", "NR:"
for index, row in df.iterrows():
    for col in columns_after_description:
        if pd.notna(row[col]):
            if 'Naam:' in row[col]:
                name_value = re.search(r'Naam:\s*(.*)', row[col]).group(1).strip()
                df.at[index, 'NAME'] = name_value
                df.at[index, col] = ""
            elif 'IBAN:' in row[col]:
                iban_value = re.search(r'IBAN:\s*(.*)', row[col]).group(1).strip()
                df.at[index, 'IBAN'] = iban_value
                df.at[index, col] = ""
            elif 'BIC:' in row[col]:
                bic_value = re.search(r'BIC:\s*(.*)', row[col]).group(1).strip()
                df.at[index, 'BIC'] = bic_value
                df.at[index, col] = ""
            elif 'NR:' in row[col]:
                nr_value = re.search(r'NR:\s*(.*)', row[col]).group(1).strip()
                df.at[index, 'NR'] = nr_value
                df.at[index, col] = ""

# Step 6: Split the "B-2" column by delimiter "," if followed by "PAS"
def split_B2(value):
    if pd.notna(value) and re.search(r',\s*PAS', value):
        return re.split(r',\s*(?=PAS)', value)
    else:
        return [value, None]

split_columns_B2 = df['B-2'].apply(split_B2).apply(pd.Series)

# Rename new columns with names "B-2" and "PAS"
split_columns_B2.columns = ["B-2", "PAS"]

# Concatenate the new columns with the original dataframe
df = pd.concat([df.drop(columns=['B-2']), split_columns_B2], axis=1)

# Step 7: Copy values from column "B-2" to "NAME" only if they are not blank
df['NAME'] = df.apply(lambda row: row['B-2'] if pd.notna(row['B-2']) and row['B-2'].strip() else row['NAME'], axis=1)

# Step 8: Modify values in the "transactiondate" column to the format YYYY-MM-DD
df['transactiondate'] = df['transactiondate'].apply(lambda x: f"{str(x)[:4]}-{str(x)[4:6]}-{str(x)[6:]}")

# Step 9: Add a new column named "DETAILED" and set it based on conditions
df['DETAILED'] = df['NAME'].apply(
    lambda x: 'Groceries' if isinstance(x, str) and (
                re.search(r'albert heijn', x, re.IGNORECASE) or 
                re.search(r'ah to go', x, re.IGNORECASE) or
                re.search(r'Co-op', x, re.IGNORECASE) or
                re.search(r'Fribal', x, re.IGNORECASE) or
                re.search(r'CCV*Stads markt', x, re.IGNORECASE) or
                re.search(r'Supermercado', x, re.IGNORECASE)
                ) else
              'Salary' if isinstance(x, str) and 'BAGGERMIJ' in x else
            #   'Savings - Withdraw' if isinstance(x, str) and 'PH BLOM' in x else
            #   'Savings - Deposit' if isinstance(x, str) and 'Direct Sparen' in x else
              'Savings ABN' if isinstance(x, str) and ('PH BLOM' in x or 'Direct Sparen' in x) else
              'DEGIRO' if isinstance(x, str) and ('Flatex Bank AG' in x or 'PETER HANS BLOM' in x) else
              'Laaken' if isinstance(x, str) and 'Stichting Juridisch Eigenaar Laaken Fondsen' in x else
              'NuBank' if isinstance(x, str) and re.search(r'WISE', x, re.IGNORECASE) else
              'Coinbase' if isinstance(x, str) and re.search(r'Coinbase', x, re.IGNORECASE) else
              'IWMA' if isinstance(x, str) and re.search(r'LEEMANS', x, re.IGNORECASE) else
              'Vodafone' if isinstance(x, str) and re.search(r'Vodafone', x, re.IGNORECASE) else
              'Tikkie' if isinstance(x, str) and (re.search(r'Tikkie', x, re.IGNORECASE) or re.search(r'Betaalver', x, re.IGNORECASE)) else
              'Gym' if isinstance(x, str) and (re.search(r'NJOY', x, re.IGNORECASE) or re.search(r'High Life', x, re.IGNORECASE)) else
              'Fuel' if isinstance(x, str) and re.search(r'SHELL', x, re.IGNORECASE) else
              'Belastingdienst' if isinstance(x, str) and re.search(r'Belastingdienst', x, re.IGNORECASE) else
              'Work - Reimbursement' if isinstance(x, str) and 'BOSKALIS' in x and 'BAGGERMIJ BOSKALIS' not in x else
              'Work - Lunch' if isinstance(x, str) and ('Baggermaatschappij' in x or 'Baggermaatschappij Bos' in x) else
              'Parents' if isinstance(x, str) and (re.search(r'F.W. Blom', x, re.IGNORECASE) or re.search(r'A A BLOM GOMES', x, re.IGNORECASE)) else
              'Public Transport' if isinstance(x, str) and re.search(r'NS GROEP', x, re.IGNORECASE) else
              'Bars & Restaurants' if isinstance(x, str) and (
                re.search(r'Bar', x, re.IGNORECASE) or 
                re.search(r'Resta', x, re.IGNORECASE) or
                re.search(r'cafe', x, re.IGNORECASE)
                ) else
              'Bank costs' if isinstance(x, str) and re.search(r'BasisPakket', x, re.IGNORECASE) else
              'Parking' if isinstance(x, str) and (re.search(r'Parking', x, re.IGNORECASE) or re.search(r'Estaciona', x, re.IGNORECASE)) else
              'Flights' if isinstance(x, str) and re.search(r'KLM', x, re.IGNORECASE) else
              'Taxes' if isinstance(x, str) and re.search(r'Waterschap', x, re.IGNORECASE) else
              'Hotel' if isinstance(x, str) and (re.search(r'Booking', x, re.IGNORECASE) or re.search(r'airbnb', x, re.IGNORECASE)) else
              'Credit card' if isinstance(x, str) and re.search(r'Card Services', x, re.IGNORECASE) else
              'Hairdresser' if isinstance(x, str) and (re.search(r'Zuidgeest', x, re.IGNORECASE) or re.search(r'Kapper', x, re.IGNORECASE) or re.search(r'Barbe', x, re.IGNORECASE)) else
              ''
)


# # Step 10: Add a new column named "CATEGORY" and set it based on conditions
# df['CATEGORY'] = df['DETAILED'].apply(
#     lambda x: '-- Other' if isinstance(x, str) and (
#                     re.search(r'-- Other', x, re.IGNORECASE) or 
#                     re.search(r'Belastingdienst', x, re.IGNORECASE) or 
#                     re.search(r'Cash withdrawal', x, re.IGNORECASE) or 
#                     re.search(r'Credit card', x, re.IGNORECASE) or 
#                     re.search(r'Hairdresser', x, re.IGNORECASE) or 
#                     re.search(r'Taxes', x, re.IGNORECASE) or 
#                     re.search(r'Work - Reimbursement', x, re.IGNORECASE)
#                 ) else 
#               'Fixed Costs' if isinstance(x, str) and (
#                     re.search(r'Bank costs', x, re.IGNORECASE) or 
#                     re.search(r'Gym', x, re.IGNORECASE) or 
#                     re.search(r'Vodafone', x, re.IGNORECASE)
#                 ) else 
#               'Groceries' if isinstance(x, str) and (
#                     re.search(r'Groceries', x, re.IGNORECASE) or 
#                     re.search(r'Work - Lunch', x, re.IGNORECASE)
#                 ) else 
#               'Investments' if isinstance(x, str) and (
#                     re.search(r'DEGIRO', x, re.IGNORECASE) or
#                     re.search(r'Laaken', x, re.IGNORECASE) or
#                     re.search(r'Coinbase', x, re.IGNORECASE) or
#                     re.search(r'NuBank', x, re.IGNORECASE) or
#                     re.search(r'IWMA', x, re.IGNORECASE)
#                 ) else
#               'Salary' if isinstance(x, str) and 'Salary' in x else  
#               'Savings' if isinstance(x, str) and 'Savings ABN' in x else  
#               'Social' if isinstance(x, str) and (
#                     re.search(r'Bars & Restaurants', x, re.IGNORECASE) or 
#                     re.search(r'Event tickets', x, re.IGNORECASE) or 
#                     re.search(r'Hotel', x, re.IGNORECASE) or
#                     re.search(r'Parents', x, re.IGNORECASE) or
#                     re.search(r'Tikkie', x, re.IGNORECASE)
#                 ) else
#               'Transportation' if isinstance(x, str) and (
#                     re.search(r'Fuel', x, re.IGNORECASE) or 
#                     re.search(r'Public Transport', x, re.IGNORECASE) or 
#                     re.search(r'Parking', x, re.IGNORECASE) or 
#                     re.search(r'Flights', x, re.IGNORECASE)
#                 ) else
#               ''
# )

# ------------- END of editing raw EXCEL ------------------------

# Write the dataframe to a new Excel file
df.to_excel(split_month_path, index=False)


# ------------- Clean excel ABN Transactions ----------------------------

# Step 11: Drop all columns with prefix "A-" and "B-"
columns_to_drop = [
    col for col in df.columns if col.startswith('A-') or col.startswith('B-')
    ] + [
    'accountNumber', 'mutationcode', 'valuedate'
    ]
df.drop(columns=columns_to_drop, inplace=True)

# Write the dataframe to a new Excel file
df.to_excel(cleaned_month_path, index=False)






