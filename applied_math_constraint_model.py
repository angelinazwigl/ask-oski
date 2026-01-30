# applied_math_constraint_model.py
import logging
import re
from ortools.sat.python import cp_model
from typing import Dict, List, Tuple, Any

logger = logging.getLogger(__name__)


def solve_constraints_plan(
    courses_to_solve: List[str],
    course_data: Dict[str, Dict[str, Any]],
    student_saved_courses: Dict[str, Dict[str, Any]],
    sems_to_plan: List[Tuple[str, int]],
    max_units_per_semester: int,
) -> List[Tuple[str, str, int]]:
    """
    Solve a constraints-based plan.
    Args:
        courses_to_solve: list of course display names to plan for (strings matching course_data keys)
        course_data: dict mapping course -> {"units": int, ...}
        student_saved_courses: dict mapping course -> {"semester": "spring", "year": 2025}
        sems_to_plan: list of (semester_name, year) tuples to plan into, e.g. [("fall",2025), ("spring",2026), ...]
        max_units_per_semester: integer max units per semester (excludes units from planned courses + includes saved_units)
    Returns:
        list of tuples (course_name, semester_str, year) to insert into DB (askoski_recommends=True, student_saved=False)
    Raises:
        ValueError if unsatisfiable (no feasible solution)
    """

    # Basic checks
    if not courses_to_solve:
        logger.warning("No courses to solve for.")
        return []

    num_semesters = len(sems_to_plan)
    all_semesters_idx = range(num_semesters)
    semester_names = [f"{sem} {year}" for sem, year in sems_to_plan]

    model = cp_model.CpModel()

    # Decision variables: plan[(course, s)] boolean
    plan_vars = {}
    for course_name in courses_to_solve:
        for s in all_semesters_idx:
            safe_var = re.sub(r'\W+', '_', course_name)
            plan_vars[(course_name, s)] = model.NewBoolVar(f"plan_{safe_var}_s{s}")

    # Constraint 1: Each course taken exactly once across all semesters
    for course_name in courses_to_solve:
        model.Add(sum(plan_vars[(course_name, s)] for s in all_semesters_idx) == 1)

    # Precompute saved units per semester (map semester index -> units)
    saved_units_per_sem = [0] * num_semesters
    # student_saved_courses maps course-> {'semester': 'spring','year': 2025}
    for course, meta in student_saved_courses.items():
        sem_str = f"{meta['semester']} {meta['year']}"
        if sem_str in semester_names:
            idx = semester_names.index(sem_str)
            # Try to get unit info from course_data if present
            units = course_data.get(course, {}).get("units")
            if units is None:
                # assume default 4 units if unknown
                units = 4
            saved_units_per_sem[idx] += int(units)

    # Constraint 2: Max units per semester (planned courses units + saved_units_per_sem <= max_units)
    for s in all_semesters_idx:
        units_in_semester_terms = []
        for course_name in courses_to_solve:
            units = int(course_data.get(course_name, {}).get("units", 4))
            # OR-Tools requires multiplication by intvar: use model.NewIntVar? but we can add linear expression
            units_in_semester_terms.append(plan_vars[(course_name, s)] * units)
        # sum + saved_units_per_sem[s] <= max_units_per_semester
        model.Add(sum(units_in_semester_terms) + saved_units_per_sem[s] <= max_units_per_semester)

    # Constraint 3: Simple prereq model: lower/upper division ordering
    lower_div_courses = []
    upper_div_courses = []
    for course_name in courses_to_solve:
        match = re.search(r'\d+', course_name)
        if match:
            course_num = int(match.group(0))
            if course_num < 100:
                lower_div_courses.append(course_name)
            else:
                upper_div_courses.append(course_name)

    if lower_div_courses and upper_div_courses:
        for s in all_semesters_idx:
            for udc in upper_div_courses:
                for ldc in lower_div_courses:
                    # If upper taken in semester s then sum(ldc in 0..s) >= udc_in_s
                    model.Add(sum(plan_vars[(ldc, t)] for t in range(s + 1)) >= plan_vars[(udc, s)])

    # Constraint 4: At least one course in non-summer semesters unless user saved courses already fill that semester
    for s in all_semesters_idx:
        sem_human = semester_names[s].lower()
        if "summer" not in sem_human:
            # If user already saved one or more courses this semester, skip the >=1 constraint
            user_saved_here = any(f"{meta['semester']} {meta['year']}" == semester_names[s] for meta in student_saved_courses.values())
            if not user_saved_here:
                model.Add(sum(plan_vars[(course_name, s)] for course_name in courses_to_solve) >= 1)

    # Solve
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 30.0  # prevent extremely long solves; adjust as needed
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        logger.error(f"Constraints solver returned status {status}")
        raise ValueError("No feasible plan found with current constraints.")

    # Build assignments: list of tuples (course_name, semester, year)
    assignments: List[Tuple[str, str, int]] = []
    for s in all_semesters_idx:
        sem_tuple = sems_to_plan[s]
        for course_name in courses_to_solve:
            if solver.Value(plan_vars[(course_name, s)]) == 1:
                assignments.append((course_name, sem_tuple[0], sem_tuple[1]))

    logger.info(f"Solved plan with {len(assignments)} assignments across {len(sems_to_plan)} semesters.")
    return assignments
