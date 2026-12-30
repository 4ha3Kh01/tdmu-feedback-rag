-- EduThinks — Lược đồ SQL Server (T-SQL) tương ứng với SQLite prototype (src/database.py).
-- Dùng khi triển khai môi trường SQL Server; mặc định prototype chạy SQLite để không cần cài đặt server.

IF OBJECT_ID('dbo.feedback', 'U') IS NULL
CREATE TABLE dbo.feedback (
    id                  NVARCHAR(100)  NOT NULL PRIMARY KEY,
    text                NVARCHAR(MAX)  NOT NULL,
    topic               NVARCHAR(64)   NOT NULL,
    sentiment           NVARCHAR(32)   NOT NULL,
    source              NVARCHAR(64)   NOT NULL DEFAULT N'user',
    course_id           NVARCHAR(64)   NOT NULL DEFAULT N'',
    course_name         NVARCHAR(255)  NOT NULL DEFAULT N'',
    semester            NVARCHAR(64)   NOT NULL DEFAULT N'',
    aspect              NVARCHAR(128)  NOT NULL DEFAULT N'',
    anonymized          NVARCHAR(16)   NOT NULL DEFAULT N'yes',
    verification_status NVARCHAR(32)   NOT NULL DEFAULT N'unverified',
    data_origin         NVARCHAR(32)   NOT NULL DEFAULT N'real',
    created_at          NVARCHAR(40)   NOT NULL,
    updated_at          NVARCHAR(40)   NOT NULL
);

IF OBJECT_ID('dbo.change_history', 'U') IS NULL
CREATE TABLE dbo.change_history (
    id          INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    feedback_id NVARCHAR(100)     NOT NULL,
    action      NVARCHAR(64)      NOT NULL,
    old_value   NVARCHAR(MAX)     NULL,
    new_value   NVARCHAR(MAX)     NULL,
    actor       NVARCHAR(128)     NOT NULL DEFAULT N'anonymous',
    created_at  NVARCHAR(40)      NOT NULL
);

IF OBJECT_ID('dbo.user_survey', 'U') IS NULL
CREATE TABLE dbo.user_survey (
    id                       INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    usefulness               INT               NOT NULL CHECK (usefulness BETWEEN 1 AND 5),
    ease_of_use              INT               NOT NULL CHECK (ease_of_use BETWEEN 1 AND 5),
    trust                    INT               NOT NULL CHECK (trust BETWEEN 1 AND 5),
    evidence_clarity         INT               NULL CHECK (evidence_clarity BETWEEN 1 AND 5),
    recommendation_relevance INT               NULL CHECK (recommendation_relevance BETWEEN 1 AND 5),
    course_id                NVARCHAR(64)      NOT NULL DEFAULT N'',
    status                   NVARCHAR(32)      NOT NULL DEFAULT N'new',
    comment                  NVARCHAR(MAX)     NOT NULL DEFAULT N'',
    created_at               NVARCHAR(40)      NOT NULL
);

IF OBJECT_ID('dbo.courses', 'U') IS NULL
CREATE TABLE dbo.courses (
    id          INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
    course_id   NVARCHAR(64)      NOT NULL UNIQUE,
    course_name NVARCHAR(255)     NOT NULL,
    department  NVARCHAR(128)     NOT NULL DEFAULT N'',
    semester    NVARCHAR(64)      NOT NULL DEFAULT N'',
    description NVARCHAR(MAX)     NOT NULL DEFAULT N'',
    status      NVARCHAR(32)      NOT NULL DEFAULT N'active',
    created_at  NVARCHAR(40)      NOT NULL,
    updated_at  NVARCHAR(40)      NOT NULL
);

IF OBJECT_ID('dbo.conversations', 'U') IS NULL
CREATE TABLE dbo.conversations (
    id         NVARCHAR(100) NOT NULL PRIMARY KEY,
    title      NVARCHAR(255) NOT NULL,
    course_id  NVARCHAR(64)  NOT NULL DEFAULT N'',
    mode       NVARCHAR(32)  NOT NULL DEFAULT N'rag',
    created_at NVARCHAR(40)  NOT NULL,
    updated_at NVARCHAR(40)  NOT NULL
);

IF OBJECT_ID('dbo.conversation_messages', 'U') IS NULL
CREATE TABLE dbo.conversation_messages (
    id              NVARCHAR(100) NOT NULL PRIMARY KEY,
    conversation_id NVARCHAR(100) NOT NULL REFERENCES dbo.conversations(id) ON DELETE CASCADE,
    role            NVARCHAR(32)  NOT NULL,
    content         NVARCHAR(MAX) NOT NULL,
    citations_json  NVARCHAR(MAX) NOT NULL DEFAULT N'[]',
    refused         BIT           NOT NULL DEFAULT 0,
    rating          NVARCHAR(32)  NULL,
    created_at      NVARCHAR(40)  NOT NULL
);

IF OBJECT_ID('dbo.saved_recommendations', 'U') IS NULL
CREATE TABLE dbo.saved_recommendations (
    id             NVARCHAR(100) NOT NULL PRIMARY KEY,
    course_id      NVARCHAR(64)  NOT NULL DEFAULT N'',
    course_name    NVARCHAR(255) NOT NULL DEFAULT N'',
    topic          NVARCHAR(64)  NOT NULL DEFAULT N'',
    study_style    NVARCHAR(255) NOT NULL DEFAULT N'',
    content        NVARCHAR(MAX) NOT NULL,
    citations_json NVARCHAR(MAX) NOT NULL DEFAULT N'[]',
    status         NVARCHAR(32)  NOT NULL DEFAULT N'active',
    created_at     NVARCHAR(40)  NOT NULL
);

CREATE INDEX IX_feedback_topic_sentiment ON dbo.feedback (topic, sentiment);
CREATE INDEX IX_feedback_course_semester ON dbo.feedback (course_id, semester);
CREATE INDEX IX_change_history_feedback  ON dbo.change_history (feedback_id);
CREATE INDEX IX_conv_messages_conv_id    ON dbo.conversation_messages (conversation_id);
