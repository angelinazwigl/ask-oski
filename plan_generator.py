"""
builds a plan for a UC Berkeley math (pure or applied) major 
"""

import logging
import re
import os
import psycopg2
from ortools.sat.python import cp_model
from typing import Dict, List, Any, Tuple, Set

#  hard-coded constraints 
_DB_CONFIG = {
    "dbname": "STATIC_ASKOSKI",
    "user": "postgres",
    "password": os.environ.get("SQL_PASSWORD", "sqlpassword"),
    "host": "localhost",
    "port": "5432"
}

APPLIED_MATH_COURSES = set([
    'MATH 53', 'MATH 54', 'MATH 55',
    'MATH 104', 'MATH 110', 'MATH 113', 'MATH 185', 'MATH 128A'
])


def _get_course_data(course_list: List[str]) -> Dict[str, Dict]:
    """Accesses STATIC_ASKOSKI database and get course data."""
    conn = None
    if not course_list:
        logging.warning("No courses provided to _get_course_data.")
        return {}
        
    try:
        conn = psycopg2.connect(**_DB_CONFIG) # Use internal config
        cur = conn.cursor()
        # ... (rest of the function is identical to yours) ...
        course_list_str = ", ".join(f"'{course}'" for course in course_list)
        query = f"""
        SELECT c.course_display_name, c.requirement, units
        FROM "public"."class" c  
        WHERE c.course_display_name IN ({course_list_str})
        GROUP BY c.course_display_name, c.requirement, units;
        """
        cur.execute(query)
        courses = cur.fetchall()
        course_data = {}
        for row in courses:
            name, req, units = row
            course_data[name] = {"requirement": req, "units": int(units)}
        cur.close()
        
        found_courses = set(course_data.keys())
        missing_courses = set(course_list) - found_courses
        if missing_courses:
            logging.warning(f"Data not found for: {', '.join(missing_courses)}")
        return course_data

    except Exception as e:
        logging.error(f"DATABASE CONNECTION ERROR: {e}")
        return None
    finally:
        if conn:
            conn.close()

# solver here
def build_math_plan(
    courses_to_plan: List[str],
    sems_to_plan: List[Tuple[str, int]],
    max_units: int
) -> Dict[Tuple[str, int], List[str]]:
    
    course_data = _get_course_data(courses_to_plan)
    if not course_data:
        logging.error("Failed to get course data for solver.")
        return None
    # all from applied_math_constraint_model.py
    
    if not sems_to_plan:
        logging.warning("No future semesters to plan for.")
        return None

    semester_names = [f"{s} {y}" for s, y in sems_to_plan]
    num_semesters = len(sems_to_plan)
    all_semesters = range(num_semesters)
    
    model = cp_model.CpModel()
    courses = list(course_data.keys())
    if not courses:
        logging.warning("No courses left to plan.")
        return {}

    plan_vars = {}
    for course_name in courses:
        for s in all_semesters:
            plan_vars[(course_name, s)] = model.NewBoolVar(f"plan_{course_name}_s{s}")

    for course_name in courses:
        model.Add(sum(plan_vars[(course_name, s)] for s in all_semesters) == 1)

    for s in all_semesters:
        units_in_semester = []
        for course_name in courses:
            course_units = course_data[course_name].get('units', 4)
            units_in_semester.append(plan_vars[(course_name, s)] * course_units)
        model.Add(sum(units_in_semester) <= max_units)

    lower_div_courses = [c for c in courses if int(re.search(r'\d+', c).group(0)) < 100]
    upper_div_courses = [c for c in courses if int(re.search(r'\d+', c).group(0)) >= 100]

    if lower_div_courses and upper_div_courses:
        for s in all_semesters:
            for udc in upper_div_courses:
                for ldc in lower_div_courses:
                    model.Add(sum(plan_vars[(ldc, t)] for t in range(s + 1)) >= plan_vars[(udc, s)])

    for s in all_semesters:
        courses_in_semester = sum(plan_vars[(course_name, s)] for course_name in courses)
        if "Summer" not in semester_names[s]:
             model.Add(courses_in_semester >= 1)

    # solve and return
    solver = cp_model.CpSolver()
    status = solver.Solve(model)

    final_plan = {} 
    if status == cp_model.OPTIMAL or status == cp_model.FEASIBLE:
        logging.info("Constraint solver found a plan!")
        for s in all_semesters:
            semester, year = sems_to_plan[s]
            courses_this_semester = []
            
            for course_name in courses:
                if solver.Value(plan_vars[(course_name, s)]) == 1:
                    courses_this_semester.append(course_name)
            
            if courses_this_semester:
                final_plan[(semester, year)] = courses_this_semester
        return final_plan # return  dictionary
    else:
        logging.error("Constraint solver failed to find a solution.")
        return None # return nothing if fails