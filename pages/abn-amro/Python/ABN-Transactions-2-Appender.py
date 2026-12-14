import pandas as pd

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


# ---------------- Adding new month to main transactions file -----------------------


final_month_path = rf'pages\abn-amro\ABN Monthly\ABN-{year}-{month}.xlsx' #New month data
output_path = r'pages\abn-amro\RAW - ABN Transacties.xlsx'

# Read the Excel file to be appended
df_to_append = pd.read_excel(final_month_path)

# Read the existing Excel file where the new rows will be appended
df_existing = pd.read_excel(output_path)

# Append the new rows to the existing dataframe
df_combined = pd.concat([df_existing, df_to_append], ignore_index=True)

# Save the combined dataframe back to the original file
df_combined.to_excel(output_path, index=False)