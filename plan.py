import logging
from src.models.db import get_dynamic_askoski_conn

def generate_plan(student_id: int) -> None:
    """
    Generates a plan for the student using the constraints-based solver and their settings.
    Updates the database with the generated plan and preserves student-saved courses.
    """
    from src.models.applied_math_constraint_model import solve_constraints_plan

    # --- 1. Get Settings and clean old plan (preserve student_saved courses) ---
    plan_settings = get_plan_settings(student_id)
    logging.info(f"Generating plan for {student_id} with settings: {plan_settings}")

    dynamic_askoski_conn = get_dynamic_askoski_conn()
    student_saved_courses = {}  # {'COURSE_NAME': {'semester': 'spring', 'year': 2025}}
    try:
        with dynamic_askoski_conn.cursor() as cursor:
            # Delete previously recommended (askoski_recommends = True) plan items, keep student_saved ones.
            cursor.execute(
                "DELETE FROM plan AS p WHERE p.student_id = %s AND p.student_saved IS NOT TRUE",
                (student_id,),
            )

            # Ensure askoski_recommends flags are reset
            cursor.execute(
                "UPDATE plan SET askoski_recommends = FALSE WHERE student_id = %s",
                (student_id,),
            )

            # Pull any student-saved courses so we don't plan over them
            cursor.execute(
                "SELECT p.course, p.semester, p.year FROM plan AS p WHERE p.student_id = %s AND p.student_saved IS TRUE",
                (student_id,),
            )
            for course, semester, year in cursor.fetchall():
                student_saved_courses[course] = {"semester": semester, "year": year}
    finally:
        dynamic_askoski_conn.close()

    logging.info(f"Student has {len(student_saved_courses)} saved courses.")

    # --- 2. Load required courses from JSON (major) and filter out saved courses ---
    major_name = plan_settings["major"]
    all_required_courses = load_courses_from_json(major_name)
    # convert to database display name format (your loader does replacement from underscore -> space)
    # load_courses_from_json already returned "SUBJECT NUM" style strings in your code.

    courses_to_plan = [c for c in all_required_courses if c not in student_saved_courses]
    if not courses_to_plan:
        logging.info("No required courses to plan for (all required courses already saved).")
        return

    # --- 3. Get course data for those courses from static DB ---
    course_data = get_course_data(courses_to_plan)
    if not course_data:
        logging.error("No course data found for required courses. Aborting.")
        raise Exception("Failed to get course data for required courses.")

    # Use only courses we have data for
    courses_to_solve = list(course_data.keys())
    if not courses_to_solve:
        logging.error("After DB lookup, zero courses to solve for. Aborting.")
        raise Exception("No solvable courses found.")

    # --- 4. Build semesters to plan (using your existing helper) ---
    sems_to_plan = _generate_semesters(
        config["current_semester"].lower(),
        config["current_year"],
        plan_settings["last_semester"],
        plan_settings["last_year"],
        plan_settings["include_summer_semester"],
    )

    if not sems_to_plan:
        logging.error("No future semesters to plan for. Check settings.")
        raise Exception("Plan generation failed: No future semesters.")

    # --- 5. Call constraints solver ---
    max_units = plan_settings.get("max_credits", 16)
    try:
        assignments = solve_constraints_plan(
            courses_to_solve=courses_to_solve,
            course_data=course_data,
            student_saved_courses=student_saved_courses,
            sems_to_plan=sems_to_plan,
            max_units_per_semester=max_units,
        )
    except ValueError as e:
        logging.error(f"Constraints solver failed: {e}")
        raise Exception("Could not find a feasible plan with the given constraints.")

    if not assignments:
        logging.info("Solver returned no assignments; nothing to insert.")
        return

    # --- 6. Insert assignments into dynamic DB as askoski_recommends = True, student_saved = False ---
    dynamic_askoski_conn = get_dynamic_askoski_conn()
    try:
        with dynamic_askoski_conn.cursor() as cursor:
            sql_query = """
                INSERT INTO plan (student_id, course, semester, year, askoski_recommends, student_saved)
                VALUES (%s, %s, %s, %s, %s, %s);
            """
            # Convert assignments to tuples for executemany
            to_insert = [
                (student_id, course_name, semester, year, True, False)
                for (course_name, semester, year) in assignments
            ]
            if to_insert:
                cursor.executemany(sql_query, to_insert)
        logging.info(f"Inserted {len(to_insert)} recommended courses into plan for student {student_id}.")
    finally:
        dynamic_askoski_conn.close()

    # done
    return None
# src/models/plan.py

from typing import Dict

# --- Plan settings stubs ---

# --- Plan settings stubs ---

def get_plan_settings(student_id: str) -> dict:
    """Return default plan settings for a student."""
    return {
        "max_units_per_semester": 14,
        "include_summer": False,
        "num_years": 4,
        "major_courses": [
            'MATH 53', 'MATH 54', 'MATH 55',
            'MATH 104', 'MATH 110', 'MATH 113', 'MATH 185', 'MATH 128A'
        ]
    }

def set_plan_settings(student_id: str, settings: dict):
    """Store plan settings for a student (stub, no persistence)."""
    pass

def get_plan(student_id: str, settings: dict = None) -> dict:
    """Return a course plan for a student (stub)."""
    return {"semesters": []}

def add_course(student_id: str, course_name: str, semester: str):
    """Add a course to a student's plan (stub)."""
    pass

def delete_course(student_id: str, course_name: str, semester: str):
    pass

def move_course(student_id: str, course_name: str, semester: str):
    pass