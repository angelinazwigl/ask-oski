# generate_major_mapping_clean.py
import pandas as pd
from rapidfuzz import process, fuzz

# -----------------------------
# File paths
# -----------------------------
req_file = r"C:\Users\angel\Service-AskOski\cleaned_edw_askoski_apr_student_requirements.txt"
students_file = r"C:\Users\angel\Service-AskOski\cleaned_edw_askoski_student_majors.txt"

# -----------------------------
# Load files with proper encoding
# -----------------------------
df_req = pd.read_csv(req_file, sep="|", dtype=str, encoding="latin1")
df_students = pd.read_csv(students_file, sep="|", dtype=str, encoding="latin1")

# -----------------------------
# Clean strings
# -----------------------------
def clean_string(s):
    if isinstance(s, str):
        return s.replace('\xa0', ' ').strip()
    return s

df_req = df_req.applymap(clean_string)
df_students = df_students.applymap(clean_string)
df_req.columns = df_req.columns.str.replace('\xa0', ' ').str.strip()
df_students.columns = df_students.columns.str.replace('\xa0', ' ').str.strip()

# -----------------------------
# Extract descriptive requirement majors
# -----------------------------
req_major_col = "SAA_DESCR80_RQ_LINE_TBL"  # descriptive names
unique_req_majors = df_req[req_major_col].dropna().unique()
print(f"Total descriptive requirement majors: {len(unique_req_majors)}")

# -----------------------------
# Filter out obvious non-major categories
# -----------------------------
ignore_keywords = [
    "Semester Courses", "All Upper Division", "LIMIT -", "Electives", "Summer", "Fall", "Spring"
]

def is_plausible_major(name):
    return not any(keyword.lower() in name.lower() for keyword in ignore_keywords)

filtered_req_majors = [m for m in unique_req_majors if is_plausible_major(m)]
print(f"Filtered plausible majors: {len(filtered_req_majors)}")

# -----------------------------
# Unique student majors
# -----------------------------
unique_student_majors = df_students["MAJOR_NAME"].dropna().unique()

# -----------------------------
# Fuzzy match filtered requirement majors to student majors
# -----------------------------
mapping = {}
threshold = 65  # lower threshold to catch partial matches like 'History' -> 'History BA'

for req_major in filtered_req_majors:
    match, score, _ = process.extractOne(
        req_major, unique_student_majors, scorer=fuzz.token_sort_ratio
    )
    if score >= threshold:
        mapping[req_major] = match
    else:
        mapping[req_major] = None

# -----------------------------
# Save mapping
# -----------------------------
mapping_df = pd.DataFrame(list(mapping.items()), columns=["Requirement_Major", "Student_Major"])
mapping_df.to_csv("major_mapping_clean.csv", index=False)
print(f"Clean mapping saved to major_mapping_clean.csv ({len(mapping_df)} entries)")

# -----------------------------
# Print unmatched majors for review
# -----------------------------
unmatched = mapping_df[mapping_df["Student_Major"].isna()]
if len(unmatched) > 0:
    print("\n⚠️ Unmatched requirement majors (may need manual mapping):")
    print(unmatched)
