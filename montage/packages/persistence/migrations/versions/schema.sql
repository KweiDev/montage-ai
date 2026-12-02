-- Fresh install. Connection setup must execute PRAGMA foreign_keys=ON.
-- All timestamps are UTC ISO-8601 text. IDs are application-generated UUIDs.
CREATE TABLE file_asset (
  asset_id TEXT PRIMARY KEY,
  role TEXT NOT NULL CHECK(role IN ('original','display','template','preview','result')),
  relative_path TEXT NOT NULL UNIQUE,
  sha256 TEXT NOT NULL CHECK(length(sha256)=64),
  mime_type TEXT NOT NULL,
  byte_size INTEGER NOT NULL CHECK(byte_size>0),
  width INTEGER NOT NULL CHECK(width>0),
  height INTEGER NOT NULL CHECK(height>0),
  created_at TEXT NOT NULL,
  missing_at TEXT
);

CREATE TABLE source_product (
  product_id TEXT PRIMARY KEY,
  platform_id TEXT NOT NULL,
  platform_source_key TEXT NOT NULL DEFAULT '',
  platform_item_key TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  source_url TEXT,
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  expires_at TEXT,
  ledger_state TEXT NOT NULL CHECK(ledger_state IN ('pending','complete','partial','retryable_failed','permanent_failed','identity_unverified')),
  deleted_at TEXT,
  UNIQUE(platform_id,platform_source_key,platform_item_key)
);
CREATE INDEX ix_product_ledger_expiry ON source_product(expires_at);

CREATE TABLE source_image (
  image_id TEXT PRIMARY KEY,
  product_id TEXT REFERENCES source_product(product_id) ON DELETE RESTRICT,
  origin TEXT NOT NULL CHECK(origin IN ('crawler','local_upload')),
  image_role TEXT NOT NULL CHECK(image_role IN ('main','detail','upload')),
  image_index INTEGER NOT NULL CHECK(image_index>=0),
  source_url TEXT,
  original_asset_id TEXT NOT NULL REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  display_asset_id TEXT NOT NULL REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  exif_orientation INTEGER NOT NULL DEFAULT 1 CHECK(exif_orientation BETWEEN 1 AND 8),
  display_width INTEGER NOT NULL CHECK(display_width>0),
  display_height INTEGER NOT NULL CHECK(display_height>0),
  created_at TEXT NOT NULL,
  deleted_at TEXT,
  CHECK((origin='crawler' AND product_id IS NOT NULL) OR (origin='local_upload' AND product_id IS NULL))
);
CREATE UNIQUE INDEX ux_source_image_position ON source_image(product_id,image_role,image_index) WHERE product_id IS NOT NULL;
CREATE INDEX ix_source_image_inbox ON source_image(deleted_at,created_at);

CREATE TABLE region_asset (
  region_id TEXT PRIMARY KEY,
  image_id TEXT NOT NULL REFERENCES source_image(image_id) ON DELETE RESTRICT,
  x REAL NOT NULL CHECK(x>=0 AND x<=1),
  y REAL NOT NULL CHECK(y>=0 AND y<=1),
  w REAL NOT NULL CHECK(w>0 AND w<=1),
  h REAL NOT NULL CHECK(h>0 AND h<=1),
  category TEXT NOT NULL CHECK(category IN ('garment','collar','cuff','hem','pattern','fabric','trim','pocket','other')),
  label TEXT NOT NULL DEFAULT '',
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  deleted_at TEXT,
  CHECK(x+w<=1.000001 AND y+h<=1.000001)
);
CREATE INDEX ix_region_image ON region_asset(image_id,deleted_at);
CREATE INDEX ix_region_category ON region_asset(category,deleted_at,created_at);
CREATE TRIGGER trg_region_category_guard BEFORE UPDATE OF category ON region_asset WHEN EXISTS(SELECT 1 FROM base_asset WHERE region_id=OLD.region_id) OR EXISTS(SELECT 1 FROM placement WHERE region_id=OLD.region_id) BEGIN SELECT RAISE(ABORT,'referenced_region_category_immutable'); END;

CREATE TABLE base_asset (
  base_asset_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK(kind IN ('template','garment')),
  category TEXT NOT NULL CHECK(category IN ('short_sleeve_tee','long_sleeve_base','dress','coat','pants','other')),
  hooded INTEGER CHECK(hooded IN (0,1)),
  label TEXT NOT NULL,
  template_asset_id TEXT REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  region_id TEXT UNIQUE REFERENCES region_asset(region_id) ON DELETE RESTRICT,
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
  created_at TEXT NOT NULL,
  deleted_at TEXT,
  CHECK((kind='template' AND template_asset_id IS NOT NULL AND region_id IS NULL)
     OR (kind='garment' AND region_id IS NOT NULL AND template_asset_id IS NULL))
);
CREATE INDEX ix_base_order ON base_asset(deleted_at,created_at);
CREATE TRIGGER trg_base_region_insert BEFORE INSERT ON base_asset WHEN NEW.kind='garment' AND (SELECT category FROM region_asset WHERE region_id=NEW.region_id)<>'garment' BEGIN SELECT RAISE(ABORT,'base_requires_garment_region'); END;
CREATE TRIGGER trg_base_region_update BEFORE UPDATE OF region_id,kind ON base_asset WHEN NEW.kind='garment' AND (SELECT category FROM region_asset WHERE region_id=NEW.region_id)<>'garment' BEGIN SELECT RAISE(ABORT,'base_requires_garment_region'); END;

CREATE TABLE design_task (
  task_id TEXT PRIMARY KEY,
  name TEXT NOT NULL CHECK(length(trim(name))>0),
  category TEXT NOT NULL CHECK(category IN ('short_sleeve_tee','long_sleeve_base','dress','coat','pants','other')),
  gender TEXT NOT NULL CHECK(gender IN ('girl','boy','unisex')),
  age_band TEXT NOT NULL CHECK(age_band IN ('small','medium','large')),
  launch_season TEXT NOT NULL CHECK(launch_season IN ('spring_autumn','summer','winter')),
  view_mode TEXT NOT NULL CHECK(view_mode IN ('front','front_back')),
  base_asset_id TEXT REFERENCES base_asset(base_asset_id) ON DELETE RESTRICT,
  garment_instruction TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'draft' CHECK(state IN ('draft','ready','archived')),
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  archived_at TEXT,
  CHECK(state<>'ready' OR base_asset_id IS NOT NULL),
  CHECK(category<>'other' OR state<>'ready' OR length(trim(garment_instruction))>0)
);
CREATE INDEX ix_task_recent ON design_task(archived_at,updated_at);

CREATE TABLE placement (
  placement_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES design_task(task_id) ON DELETE RESTRICT,
  region_id TEXT NOT NULL REFERENCES region_asset(region_id) ON DELETE RESTRICT,
  target_view TEXT NOT NULL CHECK(target_view IN ('front','back')),
  x REAL NOT NULL CHECK(x>=0 AND x<=1),
  y REAL NOT NULL CHECK(y>=0 AND y<=1),
  w REAL NOT NULL CHECK(w>0 AND w<=1),
  h REAL NOT NULL CHECK(h>0 AND h<=1),
  mode TEXT NOT NULL CHECK(mode IN ('detail','fabric')),
  scope TEXT NOT NULL CHECK(scope IN ('region','whole')),
  instruction TEXT NOT NULL DEFAULT '',
  z_index INTEGER NOT NULL DEFAULT 0,
  revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CHECK(x+w<=1.000001 AND y+h<=1.000001),
  CHECK(mode='fabric' OR scope='region')
);
CREATE INDEX ix_placement_task ON placement(task_id,target_view,z_index);
CREATE TRIGGER trg_placement_insert BEFORE INSERT ON placement WHEN (SELECT category FROM region_asset WHERE region_id=NEW.region_id) IN ('garment') OR (NEW.mode='fabric') <> ((SELECT category FROM region_asset WHERE region_id=NEW.region_id)='fabric') OR (NEW.target_view='back' AND (SELECT view_mode FROM design_task WHERE task_id=NEW.task_id)='front') BEGIN SELECT RAISE(ABORT,'invalid_placement_asset_or_view'); END;
CREATE TRIGGER trg_placement_update BEFORE UPDATE OF region_id,mode,target_view ON placement WHEN (SELECT category FROM region_asset WHERE region_id=NEW.region_id) IN ('garment') OR (NEW.mode='fabric') <> ((SELECT category FROM region_asset WHERE region_id=NEW.region_id)='fabric') OR (NEW.target_view='back' AND (SELECT view_mode FROM design_task WHERE task_id=NEW.task_id)='front') BEGIN SELECT RAISE(ABORT,'invalid_placement_asset_or_view'); END;

CREATE TABLE generation_preview (
  preview_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES design_task(task_id) ON DELETE RESTRICT,
  operation TEXT NOT NULL CHECK(operation IN ('generate','refine')),
  parent_version_id TEXT,
  task_revision INTEGER NOT NULL CHECK(task_revision>=1),
  input_hash TEXT NOT NULL CHECK(length(input_hash)=64),
  snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json)),
  prompt_version TEXT NOT NULL,
  prompt_text TEXT NOT NULL,
  guide_asset_id TEXT REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  source_board_asset_id TEXT REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  CHECK((operation='generate' AND parent_version_id IS NULL) OR (operation='refine' AND parent_version_id IS NOT NULL))
);

CREATE TABLE design_version (
  version_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES design_task(task_id) ON DELETE RESTRICT,
  parent_version_id TEXT REFERENCES design_version(version_id) ON DELETE RESTRICT,
  version_number INTEGER NOT NULL CHECK(version_number>=1),
  image_asset_id TEXT NOT NULL REFERENCES file_asset(asset_id) ON DELETE RESTRICT,
  generation_job_id TEXT NOT NULL UNIQUE REFERENCES generation_job(job_id) ON DELETE RESTRICT,
  created_at TEXT NOT NULL,
  UNIQUE(task_id,version_number)
);
CREATE INDEX ix_version_task ON design_version(task_id,version_number);

CREATE TABLE refine_region (
  refine_region_id TEXT PRIMARY KEY,
  preview_id TEXT NOT NULL REFERENCES generation_preview(preview_id) ON DELETE RESTRICT,
  label TEXT NOT NULL,
  x REAL NOT NULL CHECK(x>=0 AND x<=1),
  y REAL NOT NULL CHECK(y>=0 AND y<=1),
  w REAL NOT NULL CHECK(w>0 AND w<=1),
  h REAL NOT NULL CHECK(h>0 AND h<=1),
  instruction TEXT NOT NULL DEFAULT '',
  CHECK(x+w<=1.000001 AND y+h<=1.000001),
  UNIQUE(preview_id,label)
);

CREATE TABLE generation_job (
  job_id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES design_task(task_id) ON DELETE RESTRICT,
  preview_id TEXT NOT NULL REFERENCES generation_preview(preview_id) ON DELETE RESTRICT,
  operation TEXT NOT NULL CHECK(operation IN ('generate','refine')),
  provider_id TEXT NOT NULL,
  model_id TEXT NOT NULL,
  input_hash TEXT NOT NULL CHECK(length(input_hash)=64),
  status TEXT NOT NULL CHECK(status IN ('queued','running','waiting_user','paused','partial','succeeded','failed','cancelled','outcome_unknown')),
  external_request_id TEXT,
  error_code TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX ix_generation_job_status ON generation_job(status,created_at);
CREATE UNIQUE INDEX ux_generation_job_preview ON generation_job(preview_id);

CREATE TABLE job_event (
  event_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
  occurred_at TEXT NOT NULL
);
CREATE INDEX ix_job_event_job ON job_event(job_id,occurred_at);

CREATE TABLE collection_source (
  source_id TEXT PRIMARY KEY,
  platform_id TEXT NOT NULL,
  source_kind TEXT NOT NULL CHECK(source_kind IN ('shop','account','collection','url','search')),
  platform_source_key TEXT NOT NULL,
  display_name TEXT NOT NULL,
  source_url TEXT,
  enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  deleted_at TEXT,
  UNIQUE(platform_id,source_kind,platform_source_key)
);

CREATE TABLE collection_job (
  job_id TEXT PRIMARY KEY,
  platform_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('login','logout','discover','scan','pause','resume')),
  status TEXT NOT NULL CHECK(status IN ('queued','running','waiting_user','paused','partial','succeeded','failed','cancelled','outcome_unknown')),
  run_id TEXT,
  cursor_json TEXT CHECK(cursor_json IS NULL OR json_valid(cursor_json)),
  reason_code TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE crawl_schedule (
  schedule_id TEXT PRIMARY KEY,
  platform_id TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
  local_time TEXT NOT NULL,
  timezone TEXT NOT NULL DEFAULT 'Asia/Shanghai',
  last_run_at TEXT,
  next_run_at TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE provider_config (
  provider_id TEXT PRIMARY KEY,
  model_id TEXT NOT NULL,
  credential_ref TEXT,
  enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
  capability_version TEXT,
  last_checked_at TEXT,
  last_check_state TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE idempotency_record (
  scope TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
  response_json TEXT CHECK(response_json IS NULL OR json_valid(response_json)),
  status TEXT NOT NULL CHECK(status IN ('in_progress','completed','failed')),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  PRIMARY KEY(scope,idempotency_key)
);

CREATE TABLE audit_event (
  audit_id TEXT PRIMARY KEY,
  action TEXT NOT NULL,
  entity_type TEXT NOT NULL,
  entity_id TEXT,
  payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
  occurred_at TEXT NOT NULL
);
