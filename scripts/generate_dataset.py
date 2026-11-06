"""Generate a reproducible, fully fictional University dataset.

    python scripts/generate_dataset.py --size medium --seed 42
Writes:
    data/dataset/<size>/{departments,teachers,students,courses,enrollments,payments}.csv
    data/seed_<size>.sql   (Oracle INSERT script; medium is also copied to data/seed.sql)
    data/dataset/<size>/manifest.json
All people are fictional; emails use the reserved domain example.edu.
"""
import argparse
import csv
import json
import random
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

from faker import Faker

ROOT = Path(__file__).resolve().parents[1]

SIZES = {
    "small":  dict(departments=5,  teachers=15,  students=100,   courses=20,  enrollments=300,   payments=200),
    "medium": dict(departments=10, teachers=50,  students=1000,  courses=100, enrollments=3000,  payments=2000),
    "large":  dict(departments=10, teachers=150, students=10000, courses=300, enrollments=30000, payments=20000),
}

DEPARTMENTS = [
    ("CSE", "Computer Science and Engineering", 2002, 15), ("SWE", "Software Engineering", 2009, 35),
    ("EEE", "Electrical and Electronic Engineering", 2002, 33), ("CIVIL", "Civil Engineering", 2015, 37),
    ("TE", "Textile Engineering", 2004, 23), ("BBA", "Business Administration", 2002, 11),
    ("ENG", "English", 2003, 17), ("LAW", "Law", 2005, 26), ("PHARM", "Pharmacy", 2006, 29),
    ("ARCH", "Architecture", 2012, 31),
]

COURSE_TOPICS = {
    "CSE": ["Structured Programming", "Data Structures", "Algorithms", "Database Management Systems",
            "Operating Systems", "Computer Networks", "Artificial Intelligence", "Machine Learning",
            "Compiler Design", "Computer Architecture"],
    "SWE": ["Software Requirements", "Software Architecture", "Software Testing", "Web Engineering",
            "Object Oriented Design", "Software Project Management", "Mobile Application Development",
            "Cloud Computing", "DevOps Fundamentals", "Human Computer Interaction"],
    "EEE": ["Electrical Circuits", "Electronics", "Signals and Systems", "Power Systems", "Control Systems",
            "Digital Electronics", "Electromagnetic Fields", "Microprocessors", "Communication Theory",
            "Renewable Energy"],
    "CIVIL": ["Engineering Mechanics", "Structural Analysis", "Surveying", "Fluid Mechanics", "Geotechnical Engineering",
              "Transportation Engineering", "Concrete Technology", "Environmental Engineering", "Hydrology",
              "Construction Management"],
    "TE": ["Textile Fibres", "Yarn Manufacturing", "Fabric Manufacturing", "Wet Processing", "Apparel Manufacturing",
           "Textile Testing", "Knitting Technology", "Dyeing and Printing", "Garment Merchandising",
           "Technical Textiles"],
    "BBA": ["Principles of Management", "Financial Accounting", "Marketing Management", "Business Statistics",
            "Corporate Finance", "Organizational Behaviour", "Business Law", "Human Resource Management",
            "Operations Management", "Entrepreneurship"],
    "ENG": ["English Composition", "Introduction to Linguistics", "British Literature", "American Literature",
            "Phonetics and Phonology", "Creative Writing", "Literary Theory", "Translation Studies",
            "Sociolinguistics", "ELT Methodology"],
    "LAW": ["Legal Systems", "Constitutional Law", "Law of Contract", "Law of Torts", "Criminal Law",
            "Land Law", "Company Law", "International Law", "Human Rights Law", "Jurisprudence"],
    "PHARM": ["Pharmaceutical Chemistry", "Pharmacology", "Pharmaceutics", "Microbiology", "Biochemistry",
              "Pharmacognosy", "Clinical Pharmacy", "Pharmaceutical Analysis", "Drug Design", "Hospital Pharmacy"],
    "ARCH": ["Architectural Design", "History of Architecture", "Building Construction", "Architectural Drawing",
             "Climate and Architecture", "Urban Design", "Landscape Architecture", "Building Services",
             "Interior Design", "Housing"],
}

MALE = ["Tanvir", "Rakib", "Sakib", "Arif", "Mahmud", "Imran", "Fahim", "Nayeem", "Rifat", "Shuvo", "Tamim",
        "Mehedi", "Rashed", "Asif", "Habib", "Jubayer", "Kamrul", "Ashik", "Sabbir", "Tahsin", "Nafis", "Riyad",
        "Shafin", "Ehsan", "Fardin", "Arnob", "Mushfiq", "Zahid", "Rayhan", "Ovi"]
FEMALE = ["Nusrat", "Farhana", "Tasnim", "Sadia", "Sumaiya", "Mim", "Jannat", "Lamia", "Anika", "Nabila",
          "Raisa", "Tahmina", "Sharmin", "Afia", "Maliha", "Puja", "Ishrat", "Fariha", "Sabrina", "Tania",
          "Riya", "Mahi", "Nadia", "Orpita", "Rumana", "Sanjida", "Zarin", "Faiza", "Humaira", "Shirin"]
LAST = ["Hasan", "Rahman", "Islam", "Ahmed", "Hossain", "Akter", "Chowdhury", "Khan", "Sarker", "Uddin",
        "Begum", "Karim", "Mia", "Talukder", "Sheikh", "Bhuiyan", "Mollah", "Siddique", "Kabir", "Roy",
        "Das", "Saha", "Paul", "Biswas", "Majumder"]

DESIGNATIONS = [("Lecturer", 40, 45000), ("Senior Lecturer", 25, 60000), ("Assistant Professor", 20, 80000),
                ("Associate Professor", 10, 110000), ("Professor", 5, 140000)]
GRADES = [("A+", 4.00, 12), ("A", 3.75, 16), ("A-", 3.50, 16), ("B+", 3.25, 14), ("B", 3.00, 12),
          ("B-", 2.75, 9), ("C+", 2.50, 7), ("C", 2.25, 5), ("D", 2.00, 4), ("F", 0.00, 3), ("W", None, 1),
          ("I", None, 1)]
PAY_TYPES = [("TUITION", 70, 25000, 90000), ("ADMISSION", 10, 15000, 30000), ("EXAM", 10, 1500, 5000),
             ("LIBRARY", 5, 200, 1500), ("OTHER", 5, 300, 3000)]
METHODS = [("BKASH", 35), ("NAGAD", 15), ("BANK", 30), ("CASH", 10), ("CARD", 10)]
PAY_STATUS = [("PAID", 88), ("PENDING", 6), ("FAILED", 4), ("REFUNDED", 2)]

SEM_START = {"Spring": (1, 15), "Summer": (5, 15), "Fall": (9, 15)}
SEM_DIGIT = {"Spring": 1, "Summer": 2, "Fall": 3}
FIRST_YEAR, LAST_YEAR = 2019, 2025
TODAY_LIMIT = date(2025, 10, 31)


def weighted(rng, items, weight_index=1):
    return rng.choices(items, weights=[it[weight_index] for it in items], k=1)[0]


def semesters():
    out = []
    for y in range(FIRST_YEAR, LAST_YEAR + 1):
        for s in ("Spring", "Summer", "Fall"):
            m, d = SEM_START[s]
            out.append((f"{s} {y}", date(y, m, d), s, y))
    return out


def generate(size, seed):
    cfg = SIZES[size]
    rng = random.Random(seed)
    fake = Faker("en_US")
    fake.seed_instance(seed)
    sems = semesters()

    # Departments
    departments = []
    for i, (code, name, year, _num) in enumerate(DEPARTMENTS[:cfg["departments"]], start=1):
        departments.append({"DEPT_ID": i, "DEPT_CODE": code, "DEPT_NAME": name, "ESTABLISHED_YEAR": year})
    dept_ids = [d["DEPT_ID"] for d in departments]

    def person():
        female = rng.random() < 0.45
        first = rng.choice(FEMALE if female else MALE)
        return first, rng.choice(LAST), "F" if female else "M"

    # Teachers
    teachers = []
    for i in range(1, cfg["teachers"] + 1):
        first, last, _g = person()
        desig, _w, base = weighted(rng, DESIGNATIONS)
        teachers.append({
            "TEACHER_ID": i, "DEPT_ID": dept_ids[(i - 1) % len(dept_ids)],
            "FULL_NAME": f"{first} {last}", "EMAIL": f"{first}.{last}.t{i}@example.edu".lower(),
            "DESIGNATION": desig,
            "HIRE_DATE": fake.date_between_dates(date(2005, 1, 1), date(2024, 12, 31)).isoformat(),
            "SALARY": round(base * rng.uniform(0.95, 1.25), 2),
            "STATUS": rng.choices(["ACTIVE", "ON_LEAVE", "RETIRED"], weights=[92, 5, 3])[0],
        })
    teachers_by_dept = {d: [t["TEACHER_ID"] for t in teachers if t["DEPT_ID"] == d] for d in dept_ids}

    # Courses
    courses, per_dept = [], {}
    for i in range(1, cfg["courses"] + 1):
        dept = departments[(i - 1) % len(departments)]
        k = per_dept.get(dept["DEPT_ID"], 0)
        per_dept[dept["DEPT_ID"]] = k + 1
        topics = COURSE_TOPICS[dept["DEPT_CODE"]]
        suffix = ["", " II", " Lab"][(k // len(topics)) % 3]
        tlist = teachers_by_dept.get(dept["DEPT_ID"]) or []
        courses.append({
            "COURSE_ID": i, "COURSE_CODE": f"{dept['DEPT_CODE']}{101 + k}",
            "TITLE": topics[k % len(topics)] + suffix,
            "CREDITS": 1.5 if suffix == " Lab" else rng.choice([3.0, 3.0, 3.0, 2.0, 4.0]),
            "DEPT_ID": dept["DEPT_ID"], "TEACHER_ID": rng.choice(tlist) if tlist else "",
        })
    courses_by_dept = {d: [c["COURSE_ID"] for c in courses if c["DEPT_ID"] == d] for d in dept_ids}

    # Students
    students = []
    for i in range(1, cfg["students"] + 1):
        first, last, gender = person()
        dept = departments[rng.randrange(len(departments))]
        sem_name, sem_date, sem, year = rng.choice([s for s in sems if s[1] <= date(2025, 9, 15)])
        admission = sem_date - timedelta(days=rng.randint(5, 40))
        dob = date(admission.year - rng.randint(18, 22), rng.randint(1, 12), rng.randint(1, 28))
        years_in = (TODAY_LIMIT - admission).days / 365.25
        status = "GRADUATED" if years_in > 4.2 and rng.random() < 0.7 else \
            rng.choices(["ACTIVE", "SUSPENDED", "DROPPED"], weights=[94, 2, 4])[0]
        dept_num = next(d[3] for d in DEPARTMENTS if d[0] == dept["DEPT_CODE"])
        students.append({
            "STUDENT_ID": i,
            "STUDENT_CODE": f"{year % 100:02d}{SEM_DIGIT[sem]}-{dept_num}-{i:05d}",
            "DEPT_ID": dept["DEPT_ID"], "FULL_NAME": f"{first} {last}",
            "EMAIL": f"{first}.{last}.{i}@example.edu".lower(),
            "PHONE": "01" + rng.choice("3456789") + "".join(rng.choice("0123456789") for _ in range(8)),
            "GENDER": gender, "DATE_OF_BIRTH": dob.isoformat(), "ADMISSION_DATE": admission.isoformat(),
            "CGPA": round(min(4.0, max(2.0, rng.gauss(3.25, 0.42))), 2), "STATUS": status,
        })

    # Enrollments (unique student+course+semester, never before admission)
    enrollments, seen, attempts = [], set(), 0
    while len(enrollments) < cfg["enrollments"] and attempts < cfg["enrollments"] * 50:
        attempts += 1
        s = students[rng.randrange(len(students))]
        adm = date.fromisoformat(s["ADMISSION_DATE"])
        eligible = [x for x in sems if adm <= x[1] <= date(2025, 9, 15)]
        if not eligible:
            continue
        sem_name, sem_date, _s, _y = rng.choice(eligible)
        pool = courses_by_dept.get(s["DEPT_ID"]) if rng.random() < 0.85 else None
        course_id = rng.choice(pool) if pool else rng.choice(courses)["COURSE_ID"]
        key = (s["STUDENT_ID"], course_id, sem_name)
        if key in seen:
            continue
        seen.add(key)
        current = sem_name == "Fall 2025"
        grade, gp, _w = (("", None, 0) if current else weighted(rng, GRADES, 2))
        enrollments.append({
            "ENROLLMENT_ID": len(enrollments) + 1, "STUDENT_ID": s["STUDENT_ID"], "COURSE_ID": course_id,
            "SEMESTER": sem_name, "ENROLLED_ON": (sem_date + timedelta(days=rng.randint(0, 14))).isoformat(),
            "GRADE": grade, "GRADE_POINT": "" if gp is None else gp,
        })

    # Payments
    payments = []
    for i in range(1, cfg["payments"] + 1):
        s = students[rng.randrange(len(students))]
        adm = date.fromisoformat(s["ADMISSION_DATE"])
        ptype, _w, lo, hi = weighted(rng, PAY_TYPES)
        pdate = fake.date_between_dates(adm, TODAY_LIMIT)
        payments.append({
            "PAYMENT_ID": i, "STUDENT_ID": s["STUDENT_ID"], "AMOUNT": round(rng.uniform(lo, hi), 2),
            "PAYMENT_DATE": pdate.isoformat(), "PAYMENT_TYPE": ptype, "METHOD": weighted(rng, METHODS)[0],
            "STATUS": weighted(rng, PAY_STATUS)[0],
            "REFERENCE_NO": f"PAY{pdate.year}{i:07d}" + fake.bothify("??").upper(),
        })

    if len(enrollments) < cfg["enrollments"]:
        print(f"warning: only {len(enrollments)} unique enrollments could be generated", file=sys.stderr)
    return {"DEPARTMENTS": departments, "TEACHERS": teachers, "STUDENTS": students, "COURSES": courses,
            "ENROLLMENTS": enrollments, "PAYMENTS": payments}


def check_integrity(data):
    """Referential integrity checks in Python, before anything touches Oracle."""
    dept = {d["DEPT_ID"] for d in data["DEPARTMENTS"]}
    teach = {t["TEACHER_ID"] for t in data["TEACHERS"]}
    stud = {s["STUDENT_ID"]: s for s in data["STUDENTS"]}
    course = {c["COURSE_ID"] for c in data["COURSES"]}
    problems = []
    problems += [f"teacher {t['TEACHER_ID']} dept" for t in data["TEACHERS"] if t["DEPT_ID"] not in dept]
    problems += [f"student {s} dept" for s, v in stud.items() if v["DEPT_ID"] not in dept]
    problems += [f"course {c['COURSE_ID']} teacher" for c in data["COURSES"] if c["TEACHER_ID"] not in ("", *teach)]
    for e in data["ENROLLMENTS"]:
        if e["STUDENT_ID"] not in stud or e["COURSE_ID"] not in course:
            problems.append(f"enrollment {e['ENROLLMENT_ID']} fk")
        elif e["ENROLLED_ON"] < stud[e["STUDENT_ID"]]["ADMISSION_DATE"]:
            problems.append(f"enrollment {e['ENROLLMENT_ID']} before admission")
    for p in data["PAYMENTS"]:
        if p["STUDENT_ID"] not in stud:
            problems.append(f"payment {p['PAYMENT_ID']} fk")
        elif p["PAYMENT_DATE"] < stud[p["STUDENT_ID"]]["ADMISSION_DATE"]:
            problems.append(f"payment {p['PAYMENT_ID']} before admission")
    emails = [s["EMAIL"] for s in data["STUDENTS"]]
    if len(emails) != len(set(emails)):
        problems.append("duplicate student email")
    return problems


DATE_COLS = {"HIRE_DATE", "DATE_OF_BIRTH", "ADMISSION_DATE", "ENROLLED_ON", "PAYMENT_DATE"}


def sql_literal(col, v):
    if v == "" or v is None:
        return "NULL"
    if col in DATE_COLS:
        return f"DATE '{v}'"
    if isinstance(v, (int, float)):
        return repr(v)
    return "'" + str(v).replace("'", "''") + "'"


def write_outputs(data, size, seed):
    out_dir = ROOT / "data" / "dataset" / size
    out_dir.mkdir(parents=True, exist_ok=True)
    for table, rows in data.items():
        with open(out_dir / f"{table.lower()}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    sql_path = ROOT / "data" / f"seed_{size}.sql"
    with open(sql_path, "w", encoding="utf-8") as f:
        f.write(f"-- Synthetic University dataset ({size}, seed {seed}). All records are fictional.\n")
        f.write("-- Load into an EMPTY schema, then reset identity counters (see bottom).\n")
        for table, rows in data.items():
            cols = list(rows[0].keys())
            for n, r in enumerate(rows, start=1):
                vals = ", ".join(sql_literal(c, r[c]) for c in cols)
                f.write(f"INSERT INTO {table.lower()} ({', '.join(cols)}) VALUES ({vals});\n")
                if n % 500 == 0:
                    f.write("COMMIT;\n")
            f.write("COMMIT;\n")
        for table, pk in (("departments", "dept_id"), ("teachers", "teacher_id"), ("students", "student_id"),
                          ("courses", "course_id"), ("enrollments", "enrollment_id"), ("payments", "payment_id")):
            f.write(f"ALTER TABLE {table} MODIFY {pk} GENERATED BY DEFAULT ON NULL AS IDENTITY (START WITH LIMIT VALUE);\n")
    if size == "medium":
        shutil.copyfile(sql_path, ROOT / "data" / "seed.sql")
    manifest = {"size": size, "seed": seed, "counts": {t: len(r) for t, r in data.items()},
                "generator": "scripts/generate_dataset.py", "fictional": True}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out_dir, sql_path, manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", choices=list(SIZES), default="medium")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    data = generate(args.size, args.seed)
    problems = check_integrity(data)
    if problems:
        print("Integrity problems found:", problems[:20])
        sys.exit(1)
    out_dir, sql_path, manifest = write_outputs(data, args.size, args.seed)
    print(f"Generated {args.size} dataset (seed {args.seed}): {manifest['counts']}")
    print(f"CSV: {out_dir}\nSQL: {sql_path}")
    print("Referential integrity check: OK")


if __name__ == "__main__":
    main()
