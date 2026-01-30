import pandas as pd
import json
import os
import re
import logging

logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

# -----------------------------
# File paths
# -----------------------------
majors_file = 'cleaned_edw_askoski_student_majors.txt'
reqs_file = 'cleaned_edw_askoski_apr_student_requirements.txt'
courses_file = 'edw_askoski_apr_course_lists.txt'
mapping_file = 'major_mapping_clean.csv'  # previously generated mapping

# -----------------------------
# Helper functions
# -----------------------------
def clean_cols(df):
    """Strips whitespace and '#' from column names."""
    df.columns = df.columns.str.strip().str.lstrip('#').str.strip()
    return df

def clean_string(s):
    if isinstance(s, str):
        return s.replace('\xa0', ' ').strip()
    return s

def safe_filename(s):
    return re.sub(r'[^0-9a-zA-Z]+', '_', s.strip())

# -----------------------------
# Load data
# -----------------------------
logging.info("Loading data files...")

try:
    majors_df = pd.read_csv(majors_file, sep='|', encoding='latin1')
    reqs_df = pd.read_csv(reqs_file, sep='|', encoding='latin1')
    courses_df = pd.read_csv(courses_file, sep='|', encoding='latin1')
    mapping_df = pd.read_csv(mapping_file, dtype=str)

    majors_df = clean_cols(majors_df)
    reqs_df = clean_cols(reqs_df)
    courses_df = clean_cols(courses_df)
    mapping_df = clean_cols(mapping_df)

    majors_df['MAJOR_NAME'] = majors_df['MAJOR_NAME'].astype(str).str.strip()
    reqs_df = reqs_df.applymap(clean_string)
    mapping_df = mapping_df.applymap(clean_string)

    logging.info("All files loaded and cleaned successfully.")

except Exception as e:
    logging.error(f"Error loading files: {e}")
    exit()

# -----------------------------
# Merge requirements with mapping
# -----------------------------
reqs_df = reqs_df.merge(
    mapping_df[['Requirement_Major', 'Student_Major']],
    how='left',
    left_on='SAA_DESCR80_RQ_LINE_TBL',
    right_on='Requirement_Major'
)

# -----------------------------
# Build course lookup
# -----------------------------
logging.info("Building course lookup...")

courses_df['COURSE_LIST'] = pd.to_numeric(courses_df['COURSE_LIST'], errors='coerce')
courses_df.dropna(subset=['COURSE_LIST'], inplace=True)
courses_df['COURSE_LIST'] = courses_df['COURSE_LIST'].astype(int)

courses_df['CATALOG_NBR'] = courses_df['CATALOG_NBR'].astype(str).str.replace(r'\.0$', '', regex=True).str.strip()
courses_df['SUBJECT'] = courses_df['SUBJECT'].astype(str).str.strip()
courses_df['COURSE_NAME'] = courses_df['SUBJECT'] + '_' + courses_df['CATALOG_NBR']

course_lookup = courses_df.groupby('COURSE_LIST')['COURSE_NAME'].apply(list).to_dict()
logging.info(f"Course lookup table contains {len(course_lookup)} course lists.")

# -----------------------------
# Prepare output directory
# -----------------------------
output_dir = "json_requirements"
os.makedirs(output_dir, exist_ok=True)
logging.info(f"JSON files will be saved in '{output_dir}'")

# -----------------------------
# Process each major
# -----------------------------
unique_majors = majors_df['MAJOR_NAME'].unique()
logging.info(f"Processing {len(unique_majors)} majors...")

for major in unique_majors:
    if pd.isna(major) or major == '-':
        continue

    logging.info(f"\n--- Processing Major: {major} ---")
    major_json = {}

    # Filter requirements by mapped student major
    major_reqs_df = reqs_df[reqs_df['Student_Major'] == major].copy()
    if major_reqs_df.empty:
        logging.warning(f"No requirements found for {major}. Skipping.")
        continue

    requirement_groups = major_reqs_df['SAA_DESCR80_RQ_LINE_TBL'].dropna().unique()

    for req_name in requirement_groups:
        group_df = major_reqs_df[major_reqs_df['SAA_DESCR80_RQ_LINE_TBL'] == req_name]
        all_course_names = set()

        # Expand COURSE_LIST
        course_list_ids = group_df['COURSE_LIST'].dropna().str.split(';').explode()
        if course_list_ids.empty:
            continue

        int_ids = pd.to_numeric(course_list_ids, errors='coerce').dropna().unique()
        for list_id in int_ids:
            courses = course_lookup.get(int(list_id))
            if courses:
                all_course_names.update(courses)

        final_course_list = sorted(list(all_course_names))
        if not final_course_list:
            continue

        # Determine requirement type
        req_type_codes = group_df['REQ_LINE_TYPE'].unique()
        k = 1
        lmt_rows = group_df[group_df['REQ_LINE_TYPE'] == 'LMT']
        if not lmt_rows.empty and 'UNITS_NO' in lmt_rows.columns:
            try:
                k = int(lmt_rows['UNITS_NO'].iloc[0])
            except:
                logging.warning(f"Could not parse k for {req_name}, defaulting to 1")

        if 'GLM' in req_type_codes or 'LMT' in req_type_codes:
            json_entry = {"type": "AtLeastKCourses", "courses": final_course_list, "k": k}
        else:
            json_entry = {"type": "All", "courses": final_course_list}

        json_key = safe_filename(req_name)
        major_json[json_key] = json_entry

    # Overall requirement
    if major_json:
        major_json["Overall"] = {
            "type": "RequirementAnd",
            "requirements": list(major_json.keys())
        }

        output_filename = os.path.join(output_dir, f"jsonReqs_{safe_filename(major)}.json")
        logging.info(f"Saving JSON: {output_filename}")
        with open(output_filename, 'w') as f:
            json.dump(major_json, f, indent=4)

logging.info("\n--- All majors processed successfully! ---")
