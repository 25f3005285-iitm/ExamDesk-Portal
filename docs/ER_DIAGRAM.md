# ExamDesk entity-relationship diagram

```mermaid
erDiagram
    USER ||--o{ EXAMINATION_SLOT : creates
    USER ||--o{ BOOKING : makes
    USER ||--o{ EVALUATION : submits
    USER ||--o{ NOTIFICATION : receives
    COURSE ||--o{ EXAMINATION : contains
    EXAMINATION ||--o{ EXAMINATION_RUBRIC : defines
    EXAMINATION ||--o{ EXAMINATION_SLOT : schedules
    EXAMINATION }o--o{ USER : assigns_examiner
    EXAMINATION_SLOT ||--o{ BOOKING : accepts
    BOOKING ||--o| EVALUATION : results_in
    EVALUATION ||--o{ EVALUATION_DETAIL : includes
    EXAMINATION_RUBRIC ||--o{ EVALUATION_DETAIL : scores

    USER {
      int id PK
      string email UK
      string role
      string account_status
    }
    COURSE { int id PK string course_code UK string status }
    EXAMINATION { int id PK int course_id FK string status decimal maximum_marks }
    EXAMINATION_RUBRIC { int id PK int examination_id FK decimal maximum_marks }
    EXAMINATION_SLOT { int id PK int examination_id FK int examiner_id FK int maximum_capacity }
    BOOKING { int id PK int student_id FK int slot_id FK string status }
    EVALUATION { int id PK int booking_id FK int examiner_id FK decimal total_marks string evaluation_status }
    EVALUATION_DETAIL { int id PK int evaluation_id FK int rubric_id FK decimal marks_awarded }
    NOTIFICATION { int id PK int user_id FK boolean is_read }
```

`examiner_assignments` is a join table that permits an examination to have several approved examiners and lets each examiner manage only their assigned examinations.
