-- =====================================================================
-- Data validation and referential integrity checks.
-- Every "orphan"/"violation" query below should return 0.
-- Run in SQL Developer, or: python scripts/validate_db.py
-- =====================================================================

-- 1. Row counts
SELECT 'DEPARTMENTS' AS table_name, COUNT(*) AS row_count FROM departments
UNION ALL SELECT 'TEACHERS', COUNT(*) FROM teachers
UNION ALL SELECT 'STUDENTS', COUNT(*) FROM students
UNION ALL SELECT 'COURSES', COUNT(*) FROM courses
UNION ALL SELECT 'ENROLLMENTS', COUNT(*) FROM enrollments
UNION ALL SELECT 'PAYMENTS', COUNT(*) FROM payments
UNION ALL SELECT 'STUDENT_PERFORMANCE', COUNT(*) FROM student_performance;

-- 2. Orphan checks (should all be 0; FKs make them impossible, this proves it)
SELECT 'teachers_without_dept' AS check_name, COUNT(*) AS violations FROM teachers t LEFT JOIN departments d ON d.dept_id = t.dept_id WHERE d.dept_id IS NULL
UNION ALL SELECT 'students_without_dept', COUNT(*) FROM students s LEFT JOIN departments d ON d.dept_id = s.dept_id WHERE d.dept_id IS NULL
UNION ALL SELECT 'courses_without_dept', COUNT(*) FROM courses c LEFT JOIN departments d ON d.dept_id = c.dept_id WHERE d.dept_id IS NULL
UNION ALL SELECT 'courses_with_missing_teacher', COUNT(*) FROM courses c LEFT JOIN teachers t ON t.teacher_id = c.teacher_id WHERE c.teacher_id IS NOT NULL AND t.teacher_id IS NULL
UNION ALL SELECT 'enrollments_without_student', COUNT(*) FROM enrollments e LEFT JOIN students s ON s.student_id = e.student_id WHERE s.student_id IS NULL
UNION ALL SELECT 'enrollments_without_course', COUNT(*) FROM enrollments e LEFT JOIN courses c ON c.course_id = e.course_id WHERE c.course_id IS NULL
UNION ALL SELECT 'payments_without_student', COUNT(*) FROM payments p LEFT JOIN students s ON s.student_id = p.student_id WHERE s.student_id IS NULL
UNION ALL SELECT 'performance_with_missing_student', COUNT(*) FROM student_performance sp LEFT JOIN students s ON s.student_id = sp.student_id WHERE sp.student_id IS NOT NULL AND s.student_id IS NULL;

-- 3. Business rule checks (should all be 0)
SELECT 'enrollment_before_admission' AS check_name, COUNT(*) AS violations
  FROM enrollments e JOIN students s ON s.student_id = e.student_id WHERE e.enrolled_on < s.admission_date
UNION ALL SELECT 'payment_before_admission', COUNT(*)
  FROM payments p JOIN students s ON s.student_id = p.student_id WHERE p.payment_date < s.admission_date
UNION ALL SELECT 'course_teacher_other_dept', COUNT(*)
  FROM courses c JOIN teachers t ON t.teacher_id = c.teacher_id WHERE t.dept_id <> c.dept_id
UNION ALL SELECT 'duplicate_student_email', COUNT(*) FROM (SELECT email FROM students GROUP BY email HAVING COUNT(*) > 1);

-- 4. Distribution summaries
SELECT d.dept_code, COUNT(s.student_id) AS students, ROUND(AVG(s.cgpa), 2) AS avg_cgpa
  FROM departments d LEFT JOIN students s ON s.dept_id = d.dept_id GROUP BY d.dept_code ORDER BY d.dept_code;
SELECT status, COUNT(*) AS payments, SUM(amount) AS total FROM payments GROUP BY status ORDER BY status;
