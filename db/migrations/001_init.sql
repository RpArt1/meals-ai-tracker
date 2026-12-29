-- Meals AI Tracker — initial schema (Azure SQL Database / T-SQL)
-- Run as the database admin (Entra admin or server admin), once.
-- Times are stored as datetimeoffset in local Polish time (Europe/Warsaw), e.g. 2027-01-05T13:40:00+01:00.
-- Enum-like values are ASCII codes; Polish labels are shown by the bot/report.

CREATE SCHEMA meals;
GO

-- One meal being assembled from one or more Telegram messages (debounce buffer).
CREATE TABLE meals.meal_drafts (
    id               uniqueidentifier NOT NULL CONSTRAINT pk_meal_drafts PRIMARY KEY DEFAULT NEWSEQUENTIALID(),
    chat_id          bigint           NOT NULL,
    opened_at        datetimeoffset(0) NOT NULL,
    last_message_at  datetimeoffset(0) NOT NULL,
    status           varchar(12)      NOT NULL CONSTRAINT df_meal_drafts_status DEFAULT 'open',
    attempts         int              NOT NULL CONSTRAINT df_meal_drafts_attempts DEFAULT 0,
    last_error       nvarchar(1000)   NULL,
    CONSTRAINT ck_meal_drafts_status CHECK (status IN ('open', 'processing', 'done', 'failed', 'ignored'))
);
CREATE INDEX ix_meal_drafts_open ON meals.meal_drafts (status, last_message_at);
GO

-- Every incoming Telegram message. Text is kept (typed or Whisper transcript) for re-processing later.
-- Audio and photos are NOT stored; only Telegram's file_id may be kept for photos in later phases.
CREATE TABLE meals.inbox_messages (
    id                    bigint IDENTITY(1,1) NOT NULL CONSTRAINT pk_inbox_messages PRIMARY KEY,
    draft_id              uniqueidentifier NOT NULL CONSTRAINT fk_inbox_draft REFERENCES meals.meal_drafts (id),
    telegram_update_id    bigint           NOT NULL,
    telegram_message_id   bigint           NOT NULL,
    reply_to_message_id   bigint           NULL,
    chat_id               bigint           NOT NULL,
    sent_at               datetimeoffset(0) NOT NULL,   -- Telegram message date
    received_at           datetimeoffset(0) NOT NULL CONSTRAINT df_inbox_received DEFAULT SYSDATETIMEOFFSET(),
    kind                  varchar(8)       NOT NULL,
    text                  nvarchar(4000)   NULL,
    starts_new_meal       bit              NOT NULL CONSTRAINT df_inbox_starts_new DEFAULT 0,  -- time at start of message
    CONSTRAINT uq_inbox_update UNIQUE (telegram_update_id),  -- Telegram may retry a webhook: idempotency
    CONSTRAINT ck_inbox_kind CHECK (kind IN ('text', 'voice', 'photo', 'other'))
);
CREATE INDEX ix_inbox_draft ON meals.inbox_messages (draft_id);
CREATE INDEX ix_inbox_message ON meals.inbox_messages (chat_id, telegram_message_id);
GO

CREATE TABLE meals.meals (
    id                uniqueidentifier NOT NULL CONSTRAINT pk_meals PRIMARY KEY DEFAULT NEWSEQUENTIALID(),
    draft_id          uniqueidentifier NOT NULL CONSTRAINT fk_meals_draft REFERENCES meals.meal_drafts (id),
    eaten_at          datetimeoffset(0) NOT NULL,
    eaten_at_source   varchar(12)      NOT NULL,
    logged_at         datetimeoffset(0) NOT NULL CONSTRAINT df_meals_logged DEFAULT SYSDATETIMEOFFSET(),
    meal_type         varchar(16)      NOT NULL,
    meal_type_source  varchar(8)       NOT NULL,
    place             varchar(16)      NOT NULL,
    summary_pl        nvarchar(400)    NOT NULL,
    nova_meal         tinyint          NOT NULL,
    nova_reason       nvarchar(400)    NULL,
    health_class      AS (CASE WHEN nova_meal <= 2 THEN 'zdrowy' WHEN nova_meal = 3 THEN 'posredni' ELSE 'unikac' END) PERSISTED,
    veg_portions      decimal(5,2)     NOT NULL CONSTRAINT df_meals_veg DEFAULT 0,
    macros_basis      varchar(20)      NOT NULL,
    confidence        varchar(8)       NOT NULL,
    input_kinds       varchar(32)      NOT NULL,   -- e.g. 'text', 'voice', 'text,voice'
    model             varchar(64)      NOT NULL,
    prompt_version    varchar(16)      NOT NULL,
    schema_version    varchar(16)      NOT NULL,
    raw_output        nvarchar(max)    NULL,       -- model JSON, for debugging and re-computing
    CONSTRAINT uq_meals_draft UNIQUE (draft_id),
    CONSTRAINT ck_meals_eaten_src CHECK (eaten_at_source IN ('stated', 'message_time')),
    CONSTRAINT ck_meals_type CHECK (meal_type IN ('sniadanie', 'drugie_sniadanie', 'obiad', 'podwieczorek', 'kolacja', 'przekaska', 'napoj')),
    CONSTRAINT ck_meals_type_src CHECK (meal_type_source IN ('stated', 'content', 'time')),
    CONSTRAINT ck_meals_place CHECK (place IN ('dom', 'restauracja', 'na_wynos', 'gotowe_ze_sklepu', 'praca', 'inne', 'nieznane')),
    CONSTRAINT ck_meals_nova CHECK (nova_meal BETWEEN 1 AND 4),
    CONSTRAINT ck_meals_basis CHECK (macros_basis IN ('weights_given', 'mixed', 'estimated_portions')),
    CONSTRAINT ck_meals_conf CHECK (confidence IN ('low', 'medium', 'high'))
);
CREATE INDEX ix_meals_eaten ON meals.meals (eaten_at);
GO

CREATE TABLE meals.meal_items (
    id                 bigint IDENTITY(1,1) NOT NULL CONSTRAINT pk_meal_items PRIMARY KEY,
    meal_id            uniqueidentifier NOT NULL CONSTRAINT fk_items_meal REFERENCES meals.meals (id) ON DELETE CASCADE,
    name_pl            nvarchar(120)  NOT NULL,
    canonical_pl       nvarchar(80)   NOT NULL,
    category           varchar(12)    NOT NULL,
    is_vegetable       bit            NOT NULL,   -- counts in vegetable stats (incl. legumes, excl. potatoes)
    nova               tinyint        NOT NULL,
    is_minor           bit            NOT NULL,   -- spice/condiment/small amount: ignored for meal NOVA
    inferred           bit            NOT NULL,   -- not named explicitly (e.g. typical kebab ingredients)
    weight_g           decimal(7,1)   NULL,
    weight_stated      bit            NOT NULL,
    weight_state       varchar(16)    NOT NULL,
    veg_portions       decimal(5,2)   NULL,
    protein_g          decimal(6,1)   NULL,
    fat_g              decimal(6,1)   NULL,
    carbs_g            decimal(6,1)   NULL,
    is_protein_source  bit            NOT NULL,
    CONSTRAINT ck_items_cat CHECK (category IN ('warzywo', 'straczkowe', 'owoc', 'ziemniak', 'zboze', 'mieso', 'ryba', 'jajko', 'nabial', 'tluszcz', 'orzechy', 'slodycze', 'napoj', 'przyprawa', 'inne')),
    CONSTRAINT ck_items_nova CHECK (nova BETWEEN 1 AND 4),
    CONSTRAINT ck_items_wstate CHECK (weight_state IN ('cooked', 'raw', 'not_applicable'))
);
CREATE INDEX ix_items_meal ON meals.meal_items (meal_id);
CREATE INDEX ix_items_veg ON meals.meal_items (is_vegetable, canonical_pl);
GO

-- Meal totals for the confirmation message and reports. kcal is derived (4/9/4), never stored.
CREATE VIEW meals.v_meal_totals AS
SELECT m.id,
       m.eaten_at,
       m.meal_type,
       m.nova_meal,
       m.health_class,
       m.veg_portions,
       SUM(i.protein_g) AS protein_g,
       SUM(i.fat_g)     AS fat_g,
       SUM(i.carbs_g)   AS carbs_g,
       SUM(i.protein_g) * 4 + SUM(i.fat_g) * 9 + SUM(i.carbs_g) * 4 AS kcal_derived
FROM meals.meals m
LEFT JOIN meals.meal_items i ON i.meal_id = m.id
GROUP BY m.id, m.eaten_at, m.meal_type, m.nova_meal, m.health_class, m.veg_portions;
GO
